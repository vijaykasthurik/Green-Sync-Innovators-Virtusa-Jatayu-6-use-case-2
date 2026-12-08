from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError
from pydantic import BaseModel

from src.agents.base import ModelConfig, load_model_configs
from src.agents.client import AccountRateLimiter, LLMClient
from src.contracts.errors import AgentError


class _SampleOut(BaseModel):
    answer: str
    count: int


def _fake_response(content: str, prompt_tokens: int = 10, completion_tokens: int = 5) -> object:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


class _StubOpenAI:
    def __init__(self, handler) -> None:
        self.calls: list[dict] = []
        self._handler = handler
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._handler(kwargs, len(self.calls))


def test_models_toml_loads_and_enforces_different_families(tmp_path: Path) -> None:
    configs = load_model_configs()
    assert set(("a1", "a2", "a3", "a4", "a5", "mid", "embed")).issubset(configs.keys())
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        assert configs[slot].temperature == 0.0
        assert configs[slot].fallback
        assert len(configs[slot].chain) == 5
        assert configs[slot].chain[0].provider == "typhoon"
        assert configs[slot].chain[-1].provider == "nim"
        assert "30b-a3b-reasoning" not in configs[slot].chain[-1].model.lower()

    # Concurrent pairs must never share a primary key alias or first fallback key alias
    assert configs["a1"].key_alias != configs["a2"].key_alias
    assert configs["a1"].chain[1].key_alias != configs["a2"].key_alias
    assert configs["a3"].key_alias != configs["a4"].key_alias
    assert configs["a3"].chain[1].key_alias != configs["a4"].key_alias

    bad_toml = tmp_path / "bad_models.toml"
    bad_toml.write_text(
        '[a1]\nprovider = "nvidia"\nmodel = "deepseek-ai/deepseek-v3.2"\n'
        '[a2]\nprovider = "nvidia"\nmodel = "deepseek-ai/deepseek-r1"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="different model families"):
        load_model_configs(bad_toml)


def test_cache_returns_second_call_with_zero_network(tmp_path: Path) -> None:
    stub = _StubOpenAI(lambda kw, n: _fake_response("ok"))
    cfg = ModelConfig(provider="nvidia", model="m1", fallback="m2")
    client = LLMClient("a1", cfg, client=stub, cache_dir=tmp_path, use_cache=True)

    out1, u1 = client.complete("sys", "hello")
    out2, u2 = client.complete("sys", "hello")

    assert out1 == "ok"
    assert u1.cached is False
    assert out2 == "ok"
    assert u2.cached is True
    assert len(stub.calls) == 1


def test_schema_validation_retries_once_with_error(tmp_path: Path) -> None:
    def handler(kw, n):
        if n == 1:
            return _fake_response('{"answer": "yes"}')  # missing count
        assert "failed JSON/schema validation" in kw["messages"][1]["content"]
        return _fake_response('{"answer": "yes", "count": 3}')

    stub = _StubOpenAI(handler)
    cfg = ModelConfig(provider="nvidia", model="m1", fallback="m2")
    client = LLMClient("a1", cfg, client=stub, cache_dir=tmp_path, use_cache=True)

    out, _ = client.complete("sys", "extract", schema=_SampleOut)
    assert isinstance(out, _SampleOut)
    assert out.count == 3
    assert len(stub.calls) == 2


def test_fallback_used_when_primary_exhausts_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    req = httpx.Request("POST", "https://example.com")

    def handler(kw, n):
        if kw["model"] == "primary-m":
            raise APITimeoutError(request=req)
        return _fake_response("from-fallback")

    stub = _StubOpenAI(handler)
    cfg = ModelConfig(provider="nvidia", model="primary-m", fallback="fallback-m")
    client = LLMClient("a1", cfg, client=stub, cache_dir=tmp_path, use_cache=False)

    out, usage = client.complete("sys", "hi")
    assert out == "from-fallback"
    assert usage.model == "fallback-m"
    assert [c["model"] for c in stub.calls] == [
        "primary-m",
        "primary-m",
        "primary-m",
        "fallback-m",
    ]


def test_both_primary_and_fallback_fail_raises_agent_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    req = httpx.Request("POST", "https://example.com")
    stub = _StubOpenAI(lambda kw, n: (_ for _ in ()).throw(APITimeoutError(request=req)))
    cfg = ModelConfig(provider="nvidia", model="primary-m", fallback="fallback-m")
    client = LLMClient("a2", cfg, client=stub, cache_dir=tmp_path, use_cache=False)

    with pytest.raises(AgentError) as exc_info:
        client.complete("sys", "hi")
    assert exc_info.value.agent == "a2"


def test_shared_account_rate_limiter() -> None:
    limiter = AccountRateLimiter(rpm=35.0, burst=2.0)
    limiter.acquire()
    limiter.acquire()
    assert limiter.tokens < 1.0
