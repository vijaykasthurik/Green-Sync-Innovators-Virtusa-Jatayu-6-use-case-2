from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError

from scripts.maadu_demo_offline import run_offline_demo
from src.agents.base import load_model_configs
from src.agents.client import LLMClient


class _FallbackStub:
    def __init__(self, primary_model: str, fallback_model: str) -> None:
        self.primary_model = primary_model
        self.fallback_model = fallback_model
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls += 1
        # Fail primary calls so Typhoon slots walk all 4 rotated keys into NIM fallback,
        # or test attempt-1 fallback when primary_model != fallback_model.
        if kwargs["model"] != self.fallback_model and (
            self.calls <= 3 or self.fallback_model != self.primary_model
        ):
            raise APITimeoutError(request=httpx.Request("POST", "https://example.com"))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok-fallback"))],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=2, total_tokens=7),
        )


def test_every_slot_fallback_works_when_primary_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    configs = load_model_configs()
    for slot in ("a1", "a2", "a5", "mid"):
        cfg = configs[slot]
        assert cfg.fallback is not None
        stub = _FallbackStub(cfg.model, cfg.chain[-1].model)
        client = LLMClient(slot, cfg, client=stub, cache_dir=tmp_path, use_cache=False)
        out, usage = client.complete("sys", "Reply ok")
        assert out == "ok-fallback"
        assert usage.model == cfg.chain[-1].model


def test_offline_demo_runs_zero_network_and_verifies_audit() -> None:
    res = run_offline_demo()
    assert res["findings"] == 1
    assert res["has_drift"] is True
    assert res["audit_verified"] is True
