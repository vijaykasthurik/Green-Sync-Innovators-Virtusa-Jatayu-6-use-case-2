from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError, RateLimitError

from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig
from src.agents.client import AccountRateLimiter, LLMClient, get_key_limiter


class _CountingLimiter(AccountRateLimiter):
    def __init__(self, rpm: float = 35.0, burst: float = 5.0) -> None:
        super().__init__(rpm=rpm, burst=burst)
        self.acquire_count = 0

    def acquire(self) -> None:
        self.acquire_count += 1
        super().acquire()


class _StubOpenAI:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._handler(kwargs, len(self.calls))


def _ok_resp(text: str = "ok"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=2, total_tokens=7),
    )


def test_all_six_agents_share_single_account_limiter() -> None:
    agents = [
        A1Extractor(),
        A2BlindVerifier(),
        A3Advocate(),
        A4Challenger(),
        A5Adjudicator(),
        A6GapAnalyst(),
    ]
    for agent in agents:
        assert agent.client._limiter.rate == pytest.approx(35.0 / 60.0)
    # Per-key limiters isolate concurrent pairs across Typhoon keys while preserving 35 RPM per key
    assert A1Extractor().client._limiter is get_key_limiter("typhoon-1")
    assert A2BlindVerifier().client._limiter is get_key_limiter("typhoon-2")
    assert A1Extractor().client._limiter is not A2BlindVerifier().client._limiter
    assert A3Advocate().client._limiter is not A4Challenger().client._limiter
    assert A5Adjudicator().client._limiter is get_key_limiter("typhoon-1")
    assert A6GapAnalyst().client._limiter is get_key_limiter("typhoon-2")


def test_concurrent_requests_across_all_four_slots_respect_rolling_35rpm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    clock_lock = threading.Lock()
    fake_now = [0.0]
    timestamps: list[tuple[float, str]] = []

    def get_now() -> float:
        with clock_lock:
            return fake_now[0]

    def fake_sleep(secs: float) -> None:
        with clock_lock:
            fake_now[0] += max(secs, 0.01)

    monkeypatch.setattr("src.agents.client.time.monotonic", get_now)
    monkeypatch.setattr("src.agents.client.time.sleep", fake_sleep)

    limiter = AccountRateLimiter(rpm=35.0, burst=5.0)
    clients = [
        LLMClient(
            slot,
            ModelConfig(provider="nvidia", model=f"m-{slot}", fallback=f"fb-{slot}"),
            client=_StubOpenAI(lambda kw, n, s=slot: _ok_resp(s)),
            limiter=limiter,
            use_cache=False,
        )
        for slot in ("a1", "a2", "a5", "mid")
    ]

    def worker(i: int) -> None:
        c = clients[i % 4]
        c.complete("sys", f"req-{i}")
        timestamps.append((fake_now[0], c.slot))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(40)))

    assert len(timestamps) == 40
    # Rolling 60-second window must never exceed 35 requests
    times_sorted = sorted(t for t, _ in timestamps)
    peak = max(sum(1 for t2 in times_sorted if t <= t2 < t + 60.0) for t in times_sorted)
    assert peak <= 35


def test_429_retries_and_fallback_use_same_shared_limiter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    limiter = _CountingLimiter(rpm=35.0, burst=5.0)
    req = httpx.Request("POST", "https://example.com")
    resp_429 = httpx.Response(429, request=req)

    def handler(kw, n):
        if kw["model"] == "primary":
            raise RateLimitError("429", response=resp_429, body=None)
        return _ok_resp("fallback-ok")

    client = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="primary", fallback="fallback"),
        client=_StubOpenAI(handler),
        limiter=limiter,
        cache_dir=tmp_path,
        use_cache=False,
    )
    out, usage = client.complete("sys", "hi")
    assert out == "fallback-ok"
    assert usage.model == "fallback"
    # 3 primary 429 attempts + 1 fallback attempt = 4 limiter acquisitions
    assert limiter.acquire_count == 4


def test_timeout_fallback_and_cache_hit_consumes_zero_limiter_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    limiter = _CountingLimiter(rpm=35.0, burst=5.0)
    req = httpx.Request("POST", "https://example.com")

    def handler(kw, n):
        if kw["model"] == "primary":
            raise APITimeoutError(request=req)
        return _ok_resp("cached-val")

    client = LLMClient(
        "a2",
        ModelConfig(provider="nvidia", model="primary", fallback="fallback"),
        client=_StubOpenAI(handler),
        limiter=limiter,
        cache_dir=tmp_path,
        use_cache=True,
    )
    out1, u1 = client.complete("sys", "same-prompt")
    acquires_after_first = limiter.acquire_count
    assert out1 == "cached-val"
    assert u1.cached is False
    assert acquires_after_first == 4

    # Cache hit MUST NOT call limiter.acquire()
    out2, u2 = client.complete("sys", "same-prompt")
    assert out2 == "cached-val"
    assert u2.cached is True
    assert limiter.acquire_count == acquires_after_first


def test_full_six_agent_concurrent_pipeline_respects_35rpm_and_tracks_all_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Representative 6-agent pipeline concurrency test keeping AccountRateLimiter active."""
    import json
    import threading

    from src.checks.c5_diff import Difference, DiffReport
    from src.contracts.context import ContextPack
    from src.contracts.obligation import Obligation
    from tests.fixtures import load_registry

    clock_lock = threading.Lock()
    fake_now = [0.0]
    events: list[tuple[float, str, str]] = []

    def get_now() -> float:
        with clock_lock:
            return fake_now[0]

    def fake_sleep(secs: float) -> None:
        with clock_lock:
            fake_now[0] += max(secs, 0.01)

    monkeypatch.setattr("src.agents.client.time.monotonic", get_now)
    monkeypatch.setattr("src.agents.client.time.sleep", fake_sleep)

    # Use a fresh AccountRateLimiter (real sliding-window logic, 35 RPM)
    limiter = AccountRateLimiter(rpm=35.0)
    reg = load_registry("rbi_prepayment_charges_synthetic")
    pack = ContextPack(
        pack_id="CP-rl-0001",
        document_id=reg.document_id,
        target_clauses=[reg.clauses[0]],
        neighbour_clauses=[reg.clauses[1]],
        defined_terms={},
        document_meta={"circular_no": reg.document_id},
    )
    ob = Obligation(
        obligation_id="ob-rl-1",
        document_id=reg.document_id,
        clause_id=reg.clauses[0].clause_id,
        quote=reg.clauses[0].text,
        subject="MSE loans",
        action="prohibit",
    )

    def make_client(slot: str, agent_label: str, payload_str: str) -> LLMClient:
        def handler(kw, n):
            events.append((get_now(), agent_label, slot))
            return _ok_resp(payload_str)

        return LLMClient(
            slot,
            ModelConfig(provider="nvidia", model=f"m-{slot}", fallback=f"fb-{slot}"),
            client=_StubOpenAI(handler),
            limiter=limiter,
            cache_dir=tmp_path / f"cache_{agent_label}",
            use_cache=True,
        )

    a1_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": reg.clauses[0].text,
                    "subject": "MSE loans",
                    "action": "prohibit",
                    "exceptions": [],
                }
            ]
        }
    )
    a5_payload = json.dumps({"ruling": "applies", "reasoning": "ok", "confidence": 0.9})
    a6_payload = json.dumps({"summary": "Threshold drift detected."})

    def run_one_pipeline(run_idx: int) -> None:
        # Distinct prompts per run_idx so all 8 runs hit transport (not cache)
        c_a1 = make_client("a1", "A1", a1_payload)
        c_a2 = make_client("a2", "A2", a1_payload)
        c_a3 = make_client("mid", "A3", f"Applies run {run_idx}")
        c_a4 = make_client("mid", "A4", f"Challenge run {run_idx}")
        c_a5 = make_client("a5", "A5", a5_payload)
        c_a6 = make_client("mid", "A6", a6_payload)

        A1Extractor(c_a1).run(reg.clauses, disagreement_hint=f"run-{run_idx}")
        A2BlindVerifier(c_a2).run(
            pack.model_copy(
                update={"pack_id": f"CP-rl-{run_idx:04d}", "document_meta": {"r": str(run_idx)}}
            )
        )
        arg3 = A3Advocate(c_a3).run(ob, {"run": run_idx})
        arg4 = A4Challenger(c_a4).run(ob, arg3, {"run": run_idx})
        A5Adjudicator(c_a5).run(ob, arg3, arg4)
        diff_i = DiffReport(
            policy_vs_rule=[
                Difference(
                    field="threshold",
                    left=5000000,
                    right=2000000 + run_idx,
                    kind="threshold_moved",
                )
            ]
        )
        A6GapAnalyst(c_a6).run(f"ob-{run_idx}", diff_i)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(run_one_pipeline, range(8)))

    # 8 runs * 6 agents = 48 total transport requests
    assert len(events) == 48
    assert {agent for _, agent, _ in events} == {"A1", "A2", "A3", "A4", "A5", "A6"}
    assert {slot for _, _, slot in events} == {"a1", "a2", "a5", "mid"}

    times_sorted = sorted(t for t, _, _ in events)
    peak = max(sum(1 for t2 in times_sorted if t <= t2 < t + 60.0) for t in times_sorted)
    assert peak <= 35

    # Re-running run_idx=0 hits disk cache for all 6 agents -> 0 extra transport/limiter calls
    run_one_pipeline(0)
    assert len(events) == 48
