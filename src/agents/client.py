import hashlib
import json
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, TypeVar

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from config.settings import settings
from src.agents.base import ModelConfig, Usage
from src.contracts.errors import AgentError

T = TypeVar("T", bound=BaseModel)


class AccountRateLimiter:
    """Thread-safe account-wide sliding-window limiter (default 35 RPM, below NVIDIA's 40 RPM)."""

    def __init__(self, rpm: float = 35.0, burst: float = 5.0) -> None:
        self.rpm = int(rpm)
        self.rate = rpm / 60.0
        self.capacity = burst
        self.tokens = burst
        self._window: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                cutoff = now - 60.0
                while self._window and self._window[0] <= cutoff:
                    self._window.popleft()
                if len(self._window) < self.rpm:
                    self._window.append(now)
                    self.tokens = max(0.0, self.capacity - len(self._window))
                    return
                wait_s = max(0.01, (self._window[0] + 60.0) - now)
            time.sleep(wait_s)


# One shared limiter across every slot and client instance.
_ACCOUNT_LIMITER = AccountRateLimiter(rpm=35.0, burst=5.0)


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(
        exc,
        (RateLimitError, APITimeoutError, APIConnectionError, httpx.TimeoutException),
    ):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or (exc.status_code >= 500 and exc.status_code != 503)
    return False


def _strip_json_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


class LLMClient:
    """OpenAI-compatible client with rate limiting, disk cache, retries, and fallback."""

    def __init__(
        self,
        slot: str,
        config: ModelConfig,
        *,
        client: Any | None = None,
        limiter: AccountRateLimiter | None = None,
        cache_dir: Path | None = None,
        use_cache: bool | None = None,
        replay_only: bool = False,
    ) -> None:
        self.slot = slot
        self.config = config
        self._limiter = limiter or _ACCOUNT_LIMITER
        self._cache_dir = cache_dir or settings.llm_cache_dir
        self._replay_only = replay_only
        self._use_cache = (
            True if replay_only else (settings.llm_cache if use_cache is None else use_cache)
        )
        self.last_used_fallback: bool = False
        self.last_fallback_reason: str | None = None

        if client is not None:
            self._client = client
        elif config.provider == "ollama":
            self._client = OpenAI(
                api_key="ollama", base_url=settings.ollama_base_url, max_retries=0
            )
        else:
            self._client = OpenAI(
                api_key=settings.nvidia_api_key,
                base_url=settings.nvidia_base_url,
                max_retries=0,
            )

    def _cache_key(self, model: str, system: str, user: str, schema: type[BaseModel] | None) -> str:
        schema_tag = schema.__name__ if schema is not None else "text"
        raw = f"{self.slot}|{model}|{schema_tag}|{system}|{user}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _read_cache(self, key: str) -> dict[str, Any] | None:
        if not self._use_cache:
            return None
        path = self._cache_dir / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def _write_cache(self, key: str, content: str, usage: Usage) -> None:
        if not self._use_cache:
            return
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._cache_dir / f"{key}.json"
        tmp_path = self._cache_dir / f"{key}.{threading.get_ident()}.tmp"
        tmp_path.write_text(
            json.dumps({"content": content, "usage": usage.model_dump()}),
            encoding="utf-8",
        )
        tmp_path.replace(path)

    def _call_model(self, model: str, system: str, user: str) -> tuple[str, Usage]:
        @retry(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            reraise=True,
        )
        def _do_call() -> tuple[str, Usage]:
            self._limiter.acquire()
            t0 = time.perf_counter()
            resp = self._client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
                timeout=100.0,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            content = resp.choices[0].message.content or ""
            if not content.strip():
                raise ValueError(f"Model {model} returned empty content")
            raw_usage = getattr(resp, "usage", None)
            usage = Usage(
                prompt_tokens=getattr(raw_usage, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(raw_usage, "completion_tokens", 0) or 0,
                total_tokens=getattr(raw_usage, "total_tokens", 0) or 0,
                latency_ms=round(latency_ms, 2),
                cached=False,
                model=model,
            )
            return content, usage

        return _do_call()

    def _fallback_chain(self) -> list[str]:
        seen = {self.config.model}
        chain: list[str] = []
        for candidate in [self.config.fallback, *getattr(self.config, "extra_fallbacks", [])]:
            if candidate and candidate not in seen:
                seen.add(candidate)
                chain.append(candidate)
        return chain

    def _call_with_fallback(self, system: str, user: str) -> tuple[str, Usage]:
        self.last_used_fallback = False
        self.last_fallback_reason = None
        try:
            return self._call_model(self.config.model, system, user)
        except Exception as primary_exc:
            fallbacks = self._fallback_chain()
            if not fallbacks:
                raise AgentError(self.slot, 0, str(primary_exc)) from primary_exc
            self.last_used_fallback = True
            self.last_fallback_reason = str(primary_exc)
            failures = [f"Primary ({self.config.model}) failed: {primary_exc}"]
            last_exc: Exception = primary_exc
            for idx, fb_model in enumerate(fallbacks, start=1):
                try:
                    return self._call_model(fb_model, system, user)
                except Exception as fb_exc:
                    last_exc = fb_exc
                    label = "Fallback" if idx == 1 else f"Fallback#{idx}"
                    failures.append(f"{label} ({fb_model}) failed: {fb_exc}")
            raise AgentError(self.slot, 1, "; ".join(failures)) from last_exc

    def complete(
        self,
        system: str,
        user: str,
        *,
        schema: type[T] | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[T | str, Usage]:
        """Call the slot's model, returning a validated schema or text plus Usage."""
        del idempotency_key  # reserved for orchestrator-level idempotency tracking
        self.last_used_fallback = False
        self.last_fallback_reason = None
        cache_key = self._cache_key(self.config.model, system, user, schema)
        cached = self._read_cache(cache_key)
        if cached is not None:
            usage = Usage.model_validate(cached["usage"]).model_copy(
                update={"cached": True, "latency_ms": 0.0}
            )
            self.last_used_fallback = bool(usage.model and usage.model in self._fallback_chain())
            raw_text = cached["content"]
            if schema is None:
                return raw_text, usage
            return schema.model_validate_json(_strip_json_fences(raw_text)), usage
        if self._replay_only:
            raise RuntimeError(f"CACHE MISS in replay mode: slot={self.slot} key={cache_key}")

        raw_text, usage = self._call_with_fallback(system, user)
        if schema is None:
            self._write_cache(cache_key, raw_text, usage)
            return raw_text, usage

        try:
            parsed = schema.model_validate_json(_strip_json_fences(raw_text))
            self._write_cache(cache_key, raw_text, usage)
            return parsed, usage
        except (ValidationError, ValueError) as first_err:
            # One retry with the validation error appended
            repair_user = (
                f"{user}\n\nYour previous response failed JSON/schema validation:\n{first_err}\n"
                "Return valid JSON matching the required schema only."
            )
            raw_text2, usage2 = self._call_with_fallback(system, repair_user)
            try:
                parsed2 = schema.model_validate_json(_strip_json_fences(raw_text2))
                self._write_cache(cache_key, raw_text2, usage2)
                return parsed2, usage2
            except (ValidationError, ValueError) as second_err:
                raise AgentError(
                    self.slot,
                    1,
                    f"Schema validation failed after retry: {second_err}",
                ) from second_err
