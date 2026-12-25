import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import (
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
)
from pydantic import BaseModel

from src.agents.a1_extractor import ExtractedObligation
from src.agents.base import ChainEntry, ModelConfig, load_model_configs
from src.agents.client import (
    _ACCOUNT_LIMITER,
    FamilyGuard,
    LLMClient,
    build_independence_summary,
    build_maker_checker_deltas,
    get_key_limiter,
    summarize_key_telemetry,
)
from src.audit.c6 import AuditLog
from src.checks.c5_diff import DiffReport
from src.contracts.errors import AgentError
from src.contracts.obligation import Obligation, ThresholdSpec
from src.orchestrator.machine import C3_RETRY_CEILING, PipelineMachine
from src.report.findings import Finding
from tests.fixtures import load_registry


class _SchemaOut(BaseModel):
    answer: str
    count: int


def _fake_response(content: str, prompt_tokens: int = 12, completion_tokens: int = 6) -> object:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


def _req() -> httpx.Request:
    return httpx.Request("POST", "https://api.opentyphoon.ai/v1/chat/completions")


def _status_err(cls, code: int, msg: str) -> Exception:
    resp = httpx.Response(code, request=_req())
    return cls(msg, response=resp, body=None)


def test_models_toml_provider_chain_layout_and_safety_guards(tmp_path: Path) -> None:
    configs = load_model_configs()
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        cfg = configs[slot]
        assert cfg.temperature == 0.0
        assert len(cfg.chain) == 5
        assert [e.provider for e in cfg.chain] == [
            "typhoon",
            "typhoon",
            "typhoon",
            "typhoon",
            "nim",
        ]
        assert "30b-a3b-reasoning" not in cfg.chain[-1].model.lower()

    assert configs["a1"].key_alias != configs["a2"].key_alias
    assert configs["a1"].chain[1].key_alias != configs["a2"].key_alias
    assert configs["a3"].key_alias != configs["a4"].key_alias
    assert configs["a3"].chain[1].key_alias != configs["a4"].key_alias

    bad_nano = tmp_path / "nano_a2.toml"
    bad_nano.write_text(
        '[providers.typhoon]\nbase_url="https://api.opentyphoon.ai/v1"\n'
        'model="typhoon-v2.5-30b-a3b-instruct"\nkeys=["TYPHOON_API_KEY_1","TYPHOON_API_KEY_2"]\n'
        '[slots.a1]\npaired_with="a2"\nchain=[{provider="typhoon",key=1}]\n'
        '[slots.a2]\npaired_with="a1"\nchain=[{provider="typhoon",key=2},'
        '{provider="nim",model="nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"}]\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="cannot include"):
        load_model_configs(bad_nano)


def test_chain_advances_on_retryable_auth_and_missing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.delenv("TYPHOON_API_KEY_1", raising=False)
    monkeypatch.setattr("src.agents.client.settings.typhoon_api_key_1", "")
    monkeypatch.setenv("TYPHOON_API_KEY_2", "dummy-k2")
    monkeypatch.setenv("TYPHOON_API_KEY_3", "dummy-k3")
    monkeypatch.setenv("TYPHOON_API_KEY_4", "dummy-k4")
    monkeypatch.setenv("NVIDIA_API_KEY", "dummy-nim")

    calls: list[tuple[str, str]] = []

    class _FakeOpenAI:
        def __init__(self, api_key: str, base_url: str, max_retries: int = 0) -> None:
            del base_url, max_retries
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            calls.append((self.api_key, kwargs["model"]))
            if self.api_key == "dummy-k2":
                raise _status_err(RateLimitError, 429, "rate limit")
            if self.api_key == "dummy-k3":
                raise APITimeoutError(request=_req())
            if self.api_key == "dummy-k4":
                raise _status_err(AuthenticationError, 401, "revoked")
            return _fake_response("nim-ok")

    monkeypatch.setattr("src.agents.client.OpenAI", _FakeOpenAI)

    cfg = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=1,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_1",
            ),
            ChainEntry(
                provider="typhoon",
                key=2,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_2",
            ),
            ChainEntry(
                provider="typhoon",
                key=3,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_3",
            ),
            ChainEntry(
                provider="typhoon",
                key=4,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_4",
            ),
            ChainEntry(
                provider="nim",
                key=1,
                model="minimaxai/minimax-m3.1-flash",
                key_env="NVIDIA_API_KEY",
            ),
        ],
    )
    client = LLMClient("a1", cfg, cache_dir=tmp_path, use_cache=False)
    out, usage = client.complete("sys", "usr")

    assert out == "nim-ok"
    assert usage.provider == "nim"
    assert usage.key_alias == "nim"
    assert usage.attempt_number == 5
    assert usage.http_429_retries == 3  # key 2 exhausted 3 tenacity attempts
    assert client.last_used_fallback is True
    assert client.last_fallback_reason is not None
    assert "TYPHOON_API_KEY_1" in client.last_fallback_reason
    assert len(usage.attempt_history) == 5
    assert [a["key_alias"] for a in usage.attempt_history] == [
        "typhoon-1",
        "typhoon-2",
        "typhoon-3",
        "typhoon-4",
        "nim",
    ]
    assert usage.attempt_history[1]["http_429_retries"] == 3
    assert calls[-1] == ("dummy-nim", "minimaxai/minimax-m3.1-flash")


def test_chain_stops_immediately_on_http_400(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setenv("TYPHOON_API_KEY_1", "k1")
    monkeypatch.setenv("TYPHOON_API_KEY_2", "k2")
    called: list[str] = []

    class _BadReqOpenAI:
        def __init__(self, api_key: str, base_url: str, max_retries: int = 0) -> None:
            del base_url, max_retries
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            del kwargs
            called.append(self.api_key)
            raise _status_err(BadRequestError, 400, "bad prompt")

    monkeypatch.setattr("src.agents.client.OpenAI", _BadReqOpenAI)
    cfg = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=1,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_1",
            ),
            ChainEntry(
                provider="typhoon",
                key=2,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_2",
            ),
        ],
    )
    client = LLMClient("a1", cfg, cache_dir=tmp_path, use_cache=False)
    with pytest.raises(AgentError) as exc_info:
        client.complete("sys", "usr")
    assert called == ["k1"]
    assert "HTTP 400" in str(exc_info.value)


def test_schema_retry_targets_only_resolved_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setenv("TYPHOON_API_KEY_1", "k1")
    monkeypatch.setenv("TYPHOON_API_KEY_3", "k3")
    calls: list[tuple[str, str]] = []

    class _FakeOpenAI:
        def __init__(self, api_key: str, base_url: str, max_retries: int = 0) -> None:
            del base_url, max_retries
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            user_msg = kwargs["messages"][1]["content"]
            calls.append((self.api_key, "repair" if "failed JSON/schema" in user_msg else "first"))
            if self.api_key == "k1":
                raise _status_err(APIStatusError, 503, "upstream down")
            if "failed JSON/schema" not in user_msg:
                return _fake_response('{"answer": "only-half"}')
            return _fake_response('{"answer": "ok", "count": 2}')

    monkeypatch.setattr("src.agents.client.OpenAI", _FakeOpenAI)
    cfg = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=1,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_1",
            ),
            ChainEntry(
                provider="typhoon",
                key=3,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_3",
            ),
        ],
    )
    client = LLMClient("a1", cfg, cache_dir=tmp_path, use_cache=False)
    out, usage = client.complete("sys", "usr", schema=_SchemaOut)
    assert isinstance(out, _SchemaOut)
    assert out.count == 2
    assert usage.key_alias == "typhoon-3"
    assert usage.fallback_reason is not None
    # k1 called 3 times (tenacity 5xx retries), then k3 first attempt, then k3 schema repair ONLY
    assert calls == [
        ("k1", "first"),
        ("k1", "first"),
        ("k1", "first"),
        ("k3", "first"),
        ("k3", "repair"),
    ]


def test_cache_key_excludes_api_key_and_preserves_fallback_and_429_telemetry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setenv("TYPHOON_API_KEY_1", "secret-key-one")
    monkeypatch.setenv("TYPHOON_API_KEY_3", "secret-key-three")
    network_calls: list[str] = []

    class _FakeOpenAI:
        def __init__(self, api_key: str, base_url: str, max_retries: int = 0) -> None:
            del base_url, max_retries
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            del kwargs
            network_calls.append(self.api_key)
            if self.api_key == "secret-key-one":
                raise _status_err(RateLimitError, 429, "limit")
            return _fake_response("cached-val")

    monkeypatch.setattr("src.agents.client.OpenAI", _FakeOpenAI)
    cfg_a = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=1,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_1",
            ),
            ChainEntry(
                provider="typhoon",
                key=3,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_3",
            ),
        ],
    )
    # Rotating primary key index (key=3) for the same slot/provider/model must hit cache.
    cfg_b = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=3,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_3",
            ),
        ],
    )
    c1 = LLMClient("a1", cfg_a, cache_dir=tmp_path, use_cache=True)
    _, u1 = c1.complete("sys", "same-user")
    assert c1.last_used_fallback is True
    assert u1.fallback_reason is not None

    cache_files = list(tmp_path.glob("*.json"))
    assert len(cache_files) == 1
    raw_cache = cache_files[0].read_text(encoding="utf-8")
    assert "secret-key-one" not in raw_cache
    assert "secret-key-three" not in raw_cache

    c2 = LLMClient("a1", cfg_b, cache_dir=tmp_path, use_cache=True)
    out2, u2 = c2.complete("sys", "same-user")
    assert out2 == "cached-val"
    assert u2.cached is True
    assert u2.fallback_reason == u1.fallback_reason
    assert len(network_calls) == 4  # 3 retries on k1 + 1 success on k3, 0 on c2

    telemetry, by_429, total_429 = summarize_key_telemetry(
        [
            {
                "key_alias": u1.key_alias,
                "provider": u1.provider,
                "cached": u1.cached,
                "latency_ms": u1.latency_ms,
                "http_429_retries": u1.http_429_retries,
                "used_fallback": True,
                "fallback_reason": u1.fallback_reason,
                "attempt_history": u1.attempt_history,
            },
            {
                "key_alias": u2.key_alias,
                "provider": u2.provider,
                "cached": u2.cached,
                "latency_ms": u2.latency_ms,
                "http_429_retries": u2.http_429_retries,
                "used_fallback": c2.last_used_fallback,
                "fallback_reason": u2.fallback_reason,
                "attempt_history": u2.attempt_history,
            },
        ]
    )
    assert by_429["typhoon-1"] == 3
    assert by_429["typhoon-3"] == 0
    assert total_429 == 3
    assert telemetry["typhoon-3"]["cache_hits"] == 1


def test_per_key_rate_limiter_isolation() -> None:
    l1 = get_key_limiter("typhoon-1")
    l2 = get_key_limiter("typhoon-2")
    l3 = get_key_limiter("typhoon-3")
    l4 = get_key_limiter("typhoon-4")
    l_nim = get_key_limiter("nim")
    assert len({id(l1), id(l2), id(l3), id(l4), id(l_nim)}) == 5
    assert l_nim is _ACCOUNT_LIMITER
    assert l1.rpm == 35


def test_family_guard_blocks_paired_fallback_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    guard = FamilyGuard()

    a1_cfg = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        paired_with="a2",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=1,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_1",
            ),
            ChainEntry(
                provider="nim",
                key=1,
                model="minimaxai/minimax-m3.1-flash",
                key_env="NVIDIA_API_KEY",
            ),
        ],
    )
    a2_cfg = ModelConfig(
        provider="typhoon",
        model="typhoon-v2.5-30b-a3b-instruct",
        paired_with="a1",
        chain=[
            ChainEntry(
                provider="typhoon",
                key=2,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_2",
            ),
            ChainEntry(
                provider="typhoon",
                key=4,
                model="typhoon-v2.5-30b-a3b-instruct",
                key_env="TYPHOON_API_KEY_4",
            ),
            ChainEntry(
                provider="nim",
                key=1,
                model="minimaxai/minimax-m3.1-flash",
                key_env="NVIDIA_API_KEY",
            ),
            ChainEntry(
                provider="nim",
                key=1,
                model="nvidia/nemotron-3.5-super-vl-120b-a12b",
                key_env="NVIDIA_API_KEY",
            ),
        ],
    )

    monkeypatch.setenv("TYPHOON_API_KEY_1", "k1")
    monkeypatch.setenv("TYPHOON_API_KEY_2", "k2")
    monkeypatch.setenv("TYPHOON_API_KEY_4", "k4")
    monkeypatch.setenv("NVIDIA_API_KEY", "knim")

    class _GuardFakeOpenAI:
        def __init__(self, api_key: str, base_url: str, max_retries: int = 0) -> None:
            del base_url, max_retries
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            model = kwargs["model"]
            if self.api_key in ("k1", "k2", "k4"):
                raise APITimeoutError(request=_req())
            return _fake_response(f"ok-{model}")

    monkeypatch.setattr("src.agents.client.OpenAI", _GuardFakeOpenAI)

    c1 = LLMClient(
        "a1", a1_cfg, cache_dir=tmp_path, use_cache=False, family_guard=guard, paired_config=a2_cfg
    )
    out1, u1 = c1.complete("s", "u")
    assert out1 == "ok-minimaxai/minimax-m3.1-flash"
    assert u1.model == "minimaxai/minimax-m3.1-flash"

    # a2 tries typhoon key 2 -> typhoon key 4 (allowed by shared_primary_family),
    # then minimax is BLOCKED because a1 fell back to minimaxai, and proceeds to nvidia/nemotron.
    c2 = LLMClient(
        "a2", a2_cfg, cache_dir=tmp_path, use_cache=False, family_guard=guard, paired_config=a1_cfg
    )
    out2, u2 = c2.complete("s", "u")
    assert out2 == "ok-nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert u2.model == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert len(guard.blocked_events) == 1
    assert "minimaxai/minimax-m3.1-flash" in guard.blocked_events[0]["candidate_model"]
    assert any(a.get("blocked_by_family_guard") for a in u2.attempt_history)


def test_c3_retry_ceiling_zero_and_honesty_telemetry(tmp_path: Path) -> None:
    assert C3_RETRY_CEILING == 0

    reg = load_registry("rbi_prepayment_charges_synthetic")
    c0 = reg.clauses[0]
    calls = {"a1": 0, "a2": 0}

    class _ExtractAgent:
        def run(self, clauses, *, disagreement_hint: str | None = None):
            del clauses, disagreement_hint
            calls["a1"] += 1
            return [
                ExtractedObligation(
                    quote=c0.text,
                    clause_id=c0.clause_id,
                    subject="MSE floating rate term loans",
                    action="prohibit",
                    threshold=ThresholdSpec(value=100, unit="INR", comparator="<="),
                )
            ]

    class _VerifyAgent:
        def run(self, pack):
            del pack
            calls["a2"] += 1
            return [
                ExtractedObligation(
                    quote=c0.text,
                    clause_id=c0.clause_id,
                    subject="MSE floating rate term loans",
                    action="prohibit",
                    threshold=ThresholdSpec(value=200, unit="INR", comparator="<="),
                )
            ]

    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(_ExtractAgent(), _VerifyAgent(), audit_log=audit)  # type: ignore[arg-type]
    assert machine.retry_ceiling == 0
    res = machine.run_layer3(reg, trace_id="tr-c3-ceiling")
    audit.close()
    assert res.retries_used == 0
    assert len(res.escalations) >= 1
    assert calls == {"a1": 1, "a2": 1}  # 1x each instead of 3x each when ceiling=2

    configs = load_model_configs()
    indep = build_independence_summary(
        [
            {"slot": "a1", "model": configs["a1"].model, "key_alias": "typhoon-1"},
            {"slot": "a2", "model": configs["a2"].model, "key_alias": "typhoon-2"},
            {"slot": "a3", "model": configs["a3"].model, "key_alias": "typhoon-3"},
            {"slot": "a4", "model": configs["a4"].model, "key_alias": "typhoon-4"},
        ],
        configs,
    )
    assert indep["a1_a2_same_family"] is True
    assert indep["a3_a4_same_family"] is True
    assert "prompt-level separation only" in (indep["independence_note"] or "")

    deltas = build_maker_checker_deltas(verified_count=5, disputed_count=1, a1_a2_same_family=True)
    assert deltas["agreement_implies_independent_confirmation"] is False
    assert "NO LONGER evidence of independent confirmation" in deltas["caveat"]

    ob = Obligation(
        obligation_id="OB-1",
        document_id="DOC-1",
        clause_id="CL-1",
        quote="Banks shall comply.",
        subject="MSE borrowers",
        action="require",
    )
    f = Finding(
        finding_id="F-001",
        obligation=ob,
        diff=DiffReport(),
        risk_score=80,
        is_drift=False,
        source_kind="NATIVE",
        min_confidence=1.0,
        verified_by="maker_checker",
        conflicts=["Layer 3 A1 vs A2 disagreement exceeded retry ceiling"],
        l3_disagreements=["Layer 3 A1 vs A2 disagreement exceeded retry ceiling"],
        regulatory_conflicts=[],
    )
    assert len(f.regulatory_conflicts) == 0
    assert len(f.l3_disagreements) == 1


def test_family_guard_lets_only_one_of_two_paired_slots_claim_a_family_at_once() -> None:
    from concurrent.futures import ThreadPoolExecutor

    for _ in range(50):
        guard = FamilyGuard()
        ready = threading.Barrier(2)

        def claim(slot: str, paired: str, guard=guard, ready=ready) -> str | None:
            ready.wait(5)
            return guard.claim(
                slot=slot, paired_with=paired, candidate_model="minimaxai/m", is_fallback=True
            )

        with ThreadPoolExecutor(2) as pool:
            reasons = [
                f.result() for f in (pool.submit(claim, "a1", "a2"), pool.submit(claim, "a2", "a1"))
            ]
        assert reasons.count(None) == 1
        assert len(guard.blocked_events) == 1
