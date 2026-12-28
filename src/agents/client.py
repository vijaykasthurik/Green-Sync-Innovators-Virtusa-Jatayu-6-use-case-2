import hashlib
import json
import logging
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, TypeVar

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt

from config.settings import settings
from src.agents.base import ChainEntry, ModelConfig, Usage, model_family
from src.contracts.errors import AgentError

log = logging.getLogger(__name__)
_REAL_OPENAI_CLS = OpenAI
T = TypeVar("T", bound=BaseModel)


class AccountRateLimiter:
    """Thread-safe per-key sliding-window rate limiter (default 35 RPM)."""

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


# Default NIM / legacy fallback limiter plus per-key registry for rotated Typhoon/provider keys.
_ACCOUNT_LIMITER = AccountRateLimiter(rpm=35.0, burst=5.0)
_KEY_LIMITERS: dict[str, AccountRateLimiter] = {}
_KEY_LIMITERS_LOCK = threading.Lock()


def get_key_limiter(key_alias: str, rpm: float = 35.0, burst: float = 5.0) -> AccountRateLimiter:
    """Return the dedicated rate limiter for a key alias (never pooled across distinct accounts)."""
    alias = key_alias or "nim"
    if alias in ("nvidia", "nim", "nim-1"):
        return _ACCOUNT_LIMITER
    with _KEY_LIMITERS_LOCK:
        lim = _KEY_LIMITERS.get(alias)
        if lim is None:
            lim = AccountRateLimiter(rpm=rpm, burst=burst)
            _KEY_LIMITERS[alias] = lim
        return lim


class FamilyGuard:
    """Tracks resolved model families per run so paired fallback slots never collapse families."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._families: dict[str, set[str]] = {}
        self.blocked_events: list[dict[str, str]] = []

    def record(self, slot: str, model_id: str) -> None:
        fam = model_family(model_id)
        with self._lock:
            self._families.setdefault(slot, set()).add(fam)

    def claim(
        self,
        *,
        slot: str,
        paired_with: str | None,
        candidate_model: str,
        is_fallback: bool,
        shared_primary_family: str | None = None,
    ) -> str | None:
        """Check and record in one step; return the block reason, or None once claimed.

        Paired slots may call at the same time. Checking and recording separately would let
        both pass the check before either is recorded, and so share a family.
        """
        with self._lock:
            reason = self.is_blocked(
                slot=slot,
                paired_with=paired_with,
                candidate_model=candidate_model,
                is_fallback=is_fallback,
                shared_primary_family=shared_primary_family,
            )
            if reason is None:
                self.record(slot, candidate_model)
            return reason

    def families_for(self, slot: str) -> set[str]:
        with self._lock:
            return set(self._families.get(slot, ()))

    def is_blocked(
        self,
        *,
        slot: str,
        paired_with: str | None,
        candidate_model: str,
        is_fallback: bool,
        shared_primary_family: str | None = None,
    ) -> str | None:
        """Return a block reason string if candidate collides with paired_with's active family."""
        if not paired_with:
            return None
        cand_fam = model_family(candidate_model)
        with self._lock:
            paired_fams = set(self._families.get(paired_with, ()))
        if not paired_fams:
            return None
        # When both paired slots intentionally configure the same primary provider/model
        # (e.g. Typhoon single chat model), rotating keys within that shared primary family
        # stays allowed while any other-provider fallback collision remains strictly blocked.
        if shared_primary_family and cand_fam == shared_primary_family:
            return None
        if cand_fam in paired_fams and (is_fallback or shared_primary_family is None):
            reason = (
                f"Family guard blocked {slot} -> {candidate_model} (family={cand_fam}): "
                f"paired slot '{paired_with}' already used family '{cand_fam}'"
            )
            with self._lock:
                self.blocked_events.append(
                    {
                        "slot": slot,
                        "paired_with": paired_with,
                        "candidate_model": candidate_model,
                        "family": cand_fam,
                        "reason": reason,
                    }
                )
            return reason
        return None


_DEFAULT_FAMILY_GUARD = FamilyGuard()


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(
        exc,
        (RateLimitError, APITimeoutError, APIConnectionError, httpx.TimeoutException),
    ):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or exc.status_code >= 500
    return False


def _is_non_advancing_error(exc: BaseException) -> bool:
    """Return True on malformed request / schema errors that must never walk the chain."""
    if isinstance(exc, (BadRequestError, ValidationError)):
        return True
    if isinstance(exc, APIStatusError):
        return 400 <= exc.status_code < 500 and exc.status_code not in (401, 403, 429)
    return False


class _MissingEnvKeyError(RuntimeError):
    """Raised without exposing key material when a configured env var is empty."""


def _is_auth_error(exc: BaseException) -> bool:
    if isinstance(exc, (AuthenticationError, PermissionDeniedError, _MissingEnvKeyError)):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code in (401, 403):
        return True
    return False


def _should_advance_chain(exc: BaseException) -> bool:
    """Advance chain ONLY on timeout, connection error, 429, 5xx, or auth failure on that key."""
    if _is_non_advancing_error(exc):
        return False
    return _is_retryable(exc) or _is_auth_error(exc)


def _extract_http_status(exc: BaseException) -> int | None:
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status
    resp = getattr(exc, "response", None)
    code = getattr(resp, "status_code", None)
    return int(code) if isinstance(code, int) else None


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


def _resolve_api_key(entry: ChainEntry) -> str:
    env_name = entry.key_env
    if env_name:
        if env_name in os.environ:
            return os.environ[env_name]
        return str(getattr(settings, env_name.lower(), "") or "")
    if entry.provider == "ollama":
        return "ollama"
    if entry.provider == "bedrock":
        b_env = f"BEDROCK_API_KEY_{entry.key}"
        return os.environ.get(b_env, "")
    if entry.provider in ("nim", "nvidia"):
        if "NVIDIA_API_KEY" in os.environ:
            return os.environ["NVIDIA_API_KEY"]
        return settings.nvidia_api_key
    if entry.provider == "typhoon":
        t_env = f"TYPHOON_API_KEY_{entry.key}"
        if t_env in os.environ:
            return os.environ[t_env]
        return str(getattr(settings, f"typhoon_api_key_{entry.key}", "") or "")
    return ""


def _resolve_base_url(entry: ChainEntry) -> str:
    if entry.base_url:
        return entry.base_url
    if entry.provider == "bedrock":
        per_key = os.environ.get(f"BEDROCK_REGION_{entry.key}", "").strip() if entry.key else ""
        region = per_key or os.environ.get("BEDROCK_REGION", "ap-south-1").strip() or "ap-south-1"
        return f"https://bedrock-mantle.{region}.api.aws/v1"
    if entry.provider == "typhoon":
        return os.environ.get("TYPHOON_BASE_URL") or settings.typhoon_base_url
    if entry.provider == "ollama":
        return os.environ.get("OLLAMA_BASE_URL") or settings.ollama_base_url
    return os.environ.get("NVIDIA_BASE_URL") or settings.nvidia_base_url


class CapReachedError(AgentError):
    """Raised when a per-run call or cost cap stops further model invocations."""

    status_code = "stopped_cap_reached"


def _enabled_bedrock_keys() -> set[int] | None:
    """Parse BEDROCK_KEYS_ENABLED (e.g. '1,2,3,4,5' or '1'). None means all enabled."""
    raw = os.environ.get("BEDROCK_KEYS_ENABLED", "").strip()
    if not raw:
        return None
    out: set[int] = set()
    for part in raw.split(","):
        p = part.strip()
        if p.isdigit():
            out.add(int(p))
    return out or None


_RUN_CAP_LOCK = threading.Lock()
_RUN_CALL_COUNT = 0
_RUN_EST_COST_USD = 0.0
_DISABLED_KEY_ALIASES: set[str] = set()


def reset_run_controls() -> None:
    """Reset per-run counters and disabled-key set (for new runs and tests)."""
    global _RUN_CALL_COUNT, _RUN_EST_COST_USD
    with _RUN_CAP_LOCK:
        _RUN_CALL_COUNT = 0
        _RUN_EST_COST_USD = 0.0
        _DISABLED_KEY_ALIASES.clear()


def _check_and_increment_cap(slot: str) -> None:
    global _RUN_CALL_COUNT
    max_calls = int(os.environ.get("MAX_CALLS_PER_RUN", "0") or "0")
    max_cost = float(os.environ.get("MAX_COST_PER_RUN_USD", "0") or "0")
    with _RUN_CAP_LOCK:
        if max_calls > 0 and _RUN_CALL_COUNT >= max_calls:
            raise CapReachedError(
                slot,
                0,
                f"stopped_cap_reached: call cap ({max_calls}) reached",
            )
        if max_cost > 0.0 and _RUN_EST_COST_USD >= max_cost:
            raise CapReachedError(
                slot,
                0,
                f"stopped_cap_reached: cost cap (${max_cost:.2f}) reached",
            )
        _RUN_CALL_COUNT += 1


def load_slot_pricing(config_path: Path | None = None) -> dict[str, float]:
    """Load estimated blended USD per 1M tokens by slot alias from config/models.toml."""
    import tomllib

    path = config_path or (Path(__file__).resolve().parents[2] / "config" / "models.toml")
    if not path.is_file():
        return {}
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    raw = data.get("pricing") or {}
    return {str(k): float(v) for k, v in raw.items() if isinstance(v, (int, float))}


def estimate_call_cost_usd(
    slot: str,
    tokens: int | None,
    *,
    cached: bool = False,
    pricing: dict[str, float] | None = None,
) -> float | None:
    """Compute estimated USD cost for a single call from tokens × alias rate in config."""
    if cached:
        return 0.0
    if tokens is None or int(tokens) <= 0:
        return None
    rates = pricing if pricing is not None else load_slot_pricing()
    rate = rates.get(str(slot))
    if rate is None:
        return None
    return round((int(tokens) / 1_000_000.0) * float(rate), 8)


def _record_est_cost(total_tokens: int, slot: str = "a1") -> None:
    global _RUN_EST_COST_USD
    cost = estimate_call_cost_usd(slot, total_tokens, cached=False)
    if cost is None:
        return
    with _RUN_CAP_LOCK:
        _RUN_EST_COST_USD += cost


def _mask_key_label(entry: ChainEntry) -> str:
    return f"key#{entry.key}" if entry.provider == "bedrock" else entry.key_alias


def get_disabled_key_aliases() -> set[str]:
    with _RUN_CAP_LOCK:
        return set(_DISABLED_KEY_ALIASES)


class LLMClient:
    """OpenAI-compatible client with multi-key rotation, per-key limiting, cache, and guard."""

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
        family_guard: FamilyGuard | None = None,
        paired_config: ModelConfig | None = None,
        seed: int | None = None,
    ) -> None:
        self.slot = slot
        self.config = config
        self._client_override = client
        self._limiter_override = limiter
        self._cache_dir = cache_dir or settings.llm_cache_dir
        self._replay_only = replay_only
        self._use_cache = (
            True if replay_only else (settings.llm_cache if use_cache is None else use_cache)
        )
        self._family_guard = family_guard or _DEFAULT_FAMILY_GUARD
        self._paired_config = paired_config
        self._seed = seed
        self._transports: dict[tuple[str, str], Any] = {}
        self._transport_lock = threading.Lock()
        self.last_used_fallback: bool = False
        self.last_fallback_reason: str | None = None

        chain = self.config.effective_chain()
        primary_alias = chain[0].key_alias if chain else config.provider
        self._limiter = limiter or get_key_limiter(primary_alias)
        # Resolve OpenAI transports lazily in _transport_for so missing key 1 env vars
        # or replay-only runs never abort initialization before chain fallback runs.
        self._client = client
        self._disabled_keys: set[str] = set()

    def _transport_for(self, entry: ChainEntry) -> Any:
        if self._client_override is not None:
            return self._client_override
        cache_k = (entry.provider, entry.key_alias)
        with self._transport_lock:
            existing = self._transports.get(cache_k)
            if existing is not None:
                return existing
            api_key = _resolve_api_key(entry)
            base_url = _resolve_base_url(entry)
            if not api_key and entry.provider != "ollama":
                raise _MissingEnvKeyError(
                    f"Missing API key in environment variable {entry.key_env or entry.key_alias}"
                )
            client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0)
            self._transports[cache_k] = client
            return client

    def _cache_key(
        self,
        model: str,
        system: str,
        user: str,
        schema: type[BaseModel] | None,
        *,
        provider: str | None = None,
    ) -> str:
        """Hash slot, provider, model, schema, system, and user — NEVER include API key."""
        schema_tag = schema.__name__ if schema is not None else "text"
        prov = provider or self.config.provider
        seed_tag = f"|seed={self._seed}" if self._seed is not None else ""
        raw = f"{self.slot}|{prov}|{model}|{schema_tag}{seed_tag}|{system}|{user}"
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

    def _call_entry(
        self,
        entry: ChainEntry,
        attempt_number: int,
        system: str,
        user: str,
    ) -> tuple[str, Usage]:
        retries_429 = 0
        transport = self._transport_for(entry)
        limiter = self._limiter_override or get_key_limiter(entry.key_alias)
        timeout_s = entry.timeout_s or self.config.timeout_seconds

        import random

        def _wait_with_jitter(retry_state: Any) -> float:
            base = min(8.0, float(2 ** max(0, retry_state.attempt_number - 1)))
            return base + random.uniform(0.0, 0.5)

        max_attempts = 2 if entry.provider == "bedrock" else 3

        @retry(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(max_attempts),
            wait=_wait_with_jitter,
            reraise=True,
        )
        def _do_call() -> tuple[str, Usage]:
            nonlocal retries_429
            _check_and_increment_cap(self.slot)
            limiter.acquire()
            t0 = time.perf_counter()
            req_kwargs: dict[str, Any] = {
                "model": entry.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": self.config.temperature,
                "max_tokens": self.config.max_tokens,
                "timeout": timeout_s,
            }
            if self._seed is not None:
                req_kwargs["seed"] = self._seed
            if type(transport) is _REAL_OPENAI_CLS:
                # Stream live HTTP completions so active generations >30s don't false-timeout.
                req_kwargs["stream"] = True
                req_kwargs["stream_options"] = {"include_usage": True}
            try:
                resp = transport.chat.completions.create(**req_kwargs)
                if hasattr(resp, "choices"):
                    content = resp.choices[0].message.content or ""
                    raw_usage = getattr(resp, "usage", None)
                else:
                    parts: list[str] = []
                    raw_usage = None
                    for chunk in resp:
                        if getattr(chunk, "choices", None):
                            piece = getattr(chunk.choices[0].delta, "content", None) or ""
                            if piece:
                                parts.append(piece)
                        if getattr(chunk, "usage", None) is not None:
                            raw_usage = chunk.usage
                    content = "".join(parts)
            except Exception as exc:
                if isinstance(exc, RateLimitError) or (
                    isinstance(exc, APIStatusError) and exc.status_code == 429
                ):
                    retries_429 += 1
                raise
            latency_ms = (time.perf_counter() - t0) * 1000.0
            if not content.strip():
                raise ValueError(f"Model {entry.model} returned empty content")
            usage = Usage(
                prompt_tokens=getattr(raw_usage, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(raw_usage, "completion_tokens", 0) or 0,
                total_tokens=getattr(raw_usage, "total_tokens", 0) or 0,
                latency_ms=round(latency_ms, 2),
                cached=False,
                provider=entry.provider,
                key_alias=entry.key_alias,
                model=entry.model,
                attempt_number=attempt_number,
                http_status=200,
                http_429_retries=retries_429,
            )
            _record_est_cost(usage.total_tokens, slot=self.slot)
            return content, usage

        try:
            return _do_call()
        except Exception as exc:
            exc._http_429_retries = retries_429  # type: ignore[attr-defined]
            exc._http_status = _extract_http_status(exc)  # type: ignore[attr-defined]
            raise

    def _call_model(self, model: str, system: str, user: str) -> tuple[str, Usage]:
        """Compatibility wrapper for direct single-model call tests."""
        entry = ChainEntry(
            provider=self.config.provider,
            key=1,
            model=model,
            key_env=self.config.key_env,
            base_url=self.config.base_url,
            timeout_s=self.config.timeout_seconds,
        )
        return self._call_entry(entry, 1, system, user)

    def _shared_primary_family(self) -> str | None:
        if not self.config.paired_with:
            return None
        own_fam = model_family(self.config.model)
        if self._paired_config is not None:
            paired_fam = model_family(self._paired_config.model)
            return own_fam if own_fam == paired_fam else None
        if self.config.provider == "typhoon":
            return own_fam
        return None

    def _call_with_fallback(self, system: str, user: str) -> tuple[str, Usage]:
        self.last_used_fallback = False
        self.last_fallback_reason = None
        chain = self.config.effective_chain()
        shared_fam = self._shared_primary_family()

        accum_429 = 0
        failures: list[str] = []
        attempt_history: list[dict[str, Any]] = []
        last_exc: Exception | None = None
        first_failure_reason: str | None = None

        enabled_br = _enabled_bedrock_keys()
        for idx, entry in enumerate(chain):
            if (
                entry.provider == "bedrock"
                and enabled_br is not None
                and entry.key not in enabled_br
            ):
                continue
            with _RUN_CAP_LOCK:
                is_disabled = entry.key_alias in self._disabled_keys
            if is_disabled:
                failures.append(f"{_mask_key_label(entry)} skipped (disabled)")
                continue
            is_fb = idx > 0
            guard_reason = self._family_guard.claim(
                slot=self.slot,
                paired_with=self.config.paired_with,
                candidate_model=entry.model,
                is_fallback=is_fb,
                shared_primary_family=shared_fam,
            )
            if guard_reason is not None:
                failures.append(guard_reason)
                attempt_history.append(
                    {
                        "provider": entry.provider,
                        "key_alias": entry.key_alias,
                        "model": entry.model,
                        "attempt_number": idx + 1,
                        "http_status": None,
                        "latency_ms": 0.0,
                        "http_429_retries": 0,
                        "blocked_by_family_guard": True,
                        "error": guard_reason,
                    }
                )
                if first_failure_reason is None:
                    first_failure_reason = guard_reason
                continue

            try:
                content, usage = self._call_entry(entry, idx + 1, system, user)
                attempt_history.append(
                    {
                        "provider": entry.provider,
                        "key_alias": entry.key_alias,
                        "model": entry.model,
                        "attempt_number": idx + 1,
                        "http_status": usage.http_status,
                        "latency_ms": usage.latency_ms,
                        "http_429_retries": usage.http_429_retries,
                        "blocked_by_family_guard": False,
                        "error": None,
                    }
                )
                if is_fb:
                    self.last_used_fallback = True
                    self.last_fallback_reason = first_failure_reason
                return content, usage.model_copy(
                    update={
                        "fallback_reason": first_failure_reason if is_fb else None,
                        "http_429_retries": usage.http_429_retries + accum_429,
                        "attempt_history": attempt_history,
                    }
                )
            except CapReachedError:
                raise
            except Exception as exc:
                last_exc = exc
                if _is_auth_error(exc):
                    with _RUN_CAP_LOCK:
                        self._disabled_keys.add(entry.key_alias)
                        _DISABLED_KEY_ALIASES.add(entry.key_alias)
                    log.warning("%s disabled: %s", _mask_key_label(entry), type(exc).__name__)
                entry_429 = int(getattr(exc, "_http_429_retries", 0))
                accum_429 += entry_429
                status = getattr(exc, "_http_status", _extract_http_status(exc))
                status_tag = f"HTTP {status}" if status is not None else type(exc).__name__
                prefix = (
                    f"{entry.key_alias}/{entry.model} failed"
                    if idx == 0
                    else f"Fallback#{idx} ({entry.model}) failed [{entry.key_alias}]"
                )
                err_desc = f"{prefix} ({status_tag}): {exc}"
                failures.append(err_desc)
                attempt_history.append(
                    {
                        "provider": entry.provider,
                        "key_alias": entry.key_alias,
                        "model": entry.model,
                        "attempt_number": idx + 1,
                        "http_status": status,
                        "latency_ms": 0.0,
                        "http_429_retries": entry_429,
                        "blocked_by_family_guard": False,
                        "error": err_desc,
                    }
                )
                if first_failure_reason is None:
                    first_failure_reason = err_desc
                if _is_non_advancing_error(exc):
                    raise AgentError(self.slot, 0, err_desc) from exc
                if not _should_advance_chain(exc) and not isinstance(
                    exc, (ValueError, RuntimeError)
                ):
                    raise AgentError(self.slot, 0, err_desc) from exc

        raise AgentError(self.slot, 1 if len(chain) > 1 else 0, "; ".join(failures)) from last_exc

    def complete(
        self,
        system: str,
        user: str,
        *,
        schema: type[T] | None = None,
        idempotency_key: str | None = None,
        use_cache: bool | None = None,
        retry_on_invalid_json: bool = True,
    ) -> tuple[T | str, Usage]:
        """Call the slot's model chain, returning a validated schema or text plus Usage."""
        del idempotency_key
        effective_cache = self._use_cache if use_cache is None else bool(use_cache)
        self.last_used_fallback = False
        self.last_fallback_reason = None
        chain = self.config.effective_chain()
        primary = chain[0]
        cache_key = self._cache_key(primary.model, system, user, schema, provider=primary.provider)
        cached = self._read_cache(cache_key) if effective_cache else None
        if cached is not None:
            usage = Usage.model_validate(cached["usage"]).model_copy(
                update={"cached": True, "latency_ms": 0.0}
            )
            if usage.model:
                self._family_guard.record(self.slot, usage.model)
            self.last_fallback_reason = usage.fallback_reason
            self.last_used_fallback = bool(
                usage.fallback_reason
                or (usage.key_alias and usage.key_alias != primary.key_alias)
                or (usage.model and usage.model != primary.model)
            )
            raw_text = cached["content"]
            if schema is None:
                return raw_text, usage
            return schema.model_validate_json(_strip_json_fences(raw_text)), usage
        if self._replay_only and effective_cache:
            raise RuntimeError(f"CACHE MISS in replay mode: slot={self.slot} key={cache_key}")

        raw_text, usage = self._call_with_fallback(system, user)
        if schema is None:
            if effective_cache:
                self._write_cache(cache_key, raw_text, usage)
            return raw_text, usage

        try:
            parsed = schema.model_validate_json(_strip_json_fences(raw_text))
            if effective_cache:
                self._write_cache(cache_key, raw_text, usage)
            return parsed, usage
        except (ValidationError, ValueError) as first_err:
            if not retry_on_invalid_json:
                raise AgentError(
                    self.slot,
                    0,
                    f"Schema validation failed (invalid/truncated JSON): {first_err}",
                ) from first_err
            repair_user = (
                f"{user}\n\nYour previous response failed JSON/schema validation:\n{first_err}\n"
                "Return valid JSON matching the required schema only."
            )
            # Schema retry goes directly to the same resolved entry (never walks the whole chain).
            resolved_entry = next(
                (e for e in chain if e.key_alias == usage.key_alias and e.model == usage.model),
                primary,
            )
            try:
                raw_text2, usage2 = self._call_entry(
                    resolved_entry, usage.attempt_number, system, repair_user
                )
            except Exception as exc:
                raise AgentError(
                    self.slot,
                    1,
                    f"Schema repair call failed: {exc}",
                ) from exc
            merged_usage = usage2.model_copy(
                update={
                    "fallback_reason": usage.fallback_reason,
                    "http_429_retries": usage.http_429_retries + usage2.http_429_retries,
                    "attempt_history": [
                        *usage.attempt_history,
                        {
                            "provider": resolved_entry.provider,
                            "key_alias": resolved_entry.key_alias,
                            "model": resolved_entry.model,
                            "attempt_number": usage2.attempt_number,
                            "http_status": usage2.http_status,
                            "latency_ms": usage2.latency_ms,
                            "http_429_retries": usage2.http_429_retries,
                            "blocked_by_family_guard": False,
                            "error": None,
                        },
                    ],
                }
            )
            try:
                parsed2 = schema.model_validate_json(_strip_json_fences(raw_text2))
                if effective_cache:
                    self._write_cache(cache_key, raw_text2, merged_usage)
                return parsed2, merged_usage
            except (ValidationError, ValueError) as second_err:
                raise AgentError(
                    self.slot,
                    1,
                    f"Schema validation failed after retry: {second_err}",
                ) from second_err


INDEPENDENCE_NOTE_SINGLE_MODEL = (
    "Extractor/Verifier maker-checker and Advocate/Challenger debate resolved to the same "
    "underlying family. Independent verification is reduced to prompt-level separation only."
)
MAKER_CHECKER_DELTA_CAVEAT = (
    "Extractor and Verifier share the same underlying model family; agreement between them "
    "is prompt-level consistency only and is not independent confirmation."
)


def build_independence_note(*, a1_a2_same_family: bool, a3_a4_same_family: bool) -> str:
    """Compute a neutral independence note from the resolved pair flags."""
    if not a1_a2_same_family and not a3_a4_same_family:
        return (
            "Extractor/Verifier and Advocate/Challenger resolved to distinct families. "
            "Cross-family separation is active for this run."
        )
    if a1_a2_same_family and a3_a4_same_family:
        return INDEPENDENCE_NOTE_SINGLE_MODEL
    if a1_a2_same_family:
        return (
            "Extractor/Verifier resolved to the same family (prompt-level separation only). "
            "Advocate/Challenger resolved to distinct families."
        )
    return (
        "Extractor/Verifier resolved to distinct families. "
        "Advocate/Challenger resolved to the same family (prompt-level separation only)."
    )


def summarize_key_telemetry(
    llm_records: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, int], int]:
    """Aggregate per-key telemetry and 429 retry counts accurately per key alias."""
    import statistics

    buckets: dict[str, dict[str, Any]] = {}

    def _bucket(alias: str) -> dict[str, Any]:
        key = alias or "nim"
        if key not in buckets:
            buckets[key] = {
                "calls": 0,
                "live_calls": 0,
                "cache_hits": 0,
                "http_429_retries": 0,
                "fallbacks": 0,
                "fallback_reasons": [],
                "latencies_ms": [],
                "median_latency_ms": None,
                "max_latency_ms": None,
            }
        return buckets[key]

    for rec in llm_records:
        is_cached = bool(rec.get("cached"))
        alias = str(rec.get("key_alias") or rec.get("provider") or "nim")
        if is_cached:
            b = _bucket(alias)
            b["calls"] += 1
            b["cache_hits"] += 1
            if rec.get("used_fallback"):
                b["fallbacks"] += 1
                reason = rec.get("fallback_reason")
                if reason and reason not in b["fallback_reasons"]:
                    b["fallback_reasons"].append(reason)
            continue

        history = rec.get("attempt_history") or []
        if not history:
            b = _bucket(alias)
            b["calls"] += 1
            b["live_calls"] += 1
            b["http_429_retries"] += int(rec.get("http_429_retries") or 0)
            lat = rec.get("latency_ms")
            if isinstance(lat, (int, float)) and lat > 0:
                b["latencies_ms"].append(float(lat))
            if rec.get("used_fallback"):
                b["fallbacks"] += 1
                reason = rec.get("fallback_reason")
                if reason and reason not in b["fallback_reasons"]:
                    b["fallback_reasons"].append(reason)
            continue

        for attempt in history:
            a_alias = str(attempt.get("key_alias") or alias)
            b = _bucket(a_alias)
            b["calls"] += 1
            if not attempt.get("blocked_by_family_guard"):
                b["live_calls"] += 1
            b["http_429_retries"] += int(attempt.get("http_429_retries") or 0)
            if attempt.get("http_status") == 200:
                lat = attempt.get("latency_ms")
                if isinstance(lat, (int, float)) and lat > 0:
                    b["latencies_ms"].append(float(lat))
                if rec.get("used_fallback"):
                    b["fallbacks"] += 1
                    reason = rec.get("fallback_reason")
                    if reason and reason not in b["fallback_reasons"]:
                        b["fallback_reasons"].append(reason)

    http_429_by_key: dict[str, int] = {}
    for alias, b in buckets.items():
        lats = sorted(b.pop("latencies_ms"))
        if lats:
            b["median_latency_ms"] = round(float(statistics.median(lats)), 2)
            b["max_latency_ms"] = round(float(max(lats)), 2)
        http_429_by_key[alias] = int(b["http_429_retries"])

    ordered = {k: buckets[k] for k in sorted(buckets)}
    ordered_429 = {k: http_429_by_key[k] for k in sorted(http_429_by_key)}
    return ordered, ordered_429, sum(ordered_429.values())


def build_independence_summary(
    llm_records: list[dict[str, Any]],
    configs: dict[str, ModelConfig],
    *,
    family_guard: FamilyGuard | None = None,
) -> dict[str, Any]:
    """Compute per-slot resolved models and cross-slot family checks over ALL resolved models."""
    by_slot: dict[str, list[dict[str, Any]]] = {}
    for rec in llm_records:
        by_slot.setdefault(str(rec.get("slot", "")), []).append(rec)

    summary: dict[str, Any] = {}
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        if slot not in configs:
            continue
        cfg = configs[slot]
        calls = by_slot.get(slot, [])
        all_resolved = list(dict.fromkeys(c["model"] for c in calls if c.get("model"))) or [
            cfg.model
        ]
        all_keys = list(
            dict.fromkeys(
                str(c.get("key_alias") or cfg.key_alias or cfg.provider)
                for c in calls
                if c.get("key_alias") or c.get("provider")
            )
        )
        all_families = sorted({model_family(m) for m in all_resolved})
        summary[slot] = {
            "provider": cfg.provider,
            "configured": cfg.model,
            "configured_key": cfg.key_alias or cfg.provider,
            "fallback": cfg.fallback,
            "all_resolved": all_resolved,
            "all_keys": all_keys or [cfg.key_alias or cfg.provider],
            "all_families": all_families,
            "used_fallback": any(bool(c.get("used_fallback")) for c in calls),
        }

    a1_fams = set(summary.get("a1", {}).get("all_families", ()))
    a2_fams = set(summary.get("a2", {}).get("all_families", ()))
    a3_fams = set(summary.get("a3", {}).get("all_families", ()))
    a4_fams = set(summary.get("a4", {}).get("all_families", ()))

    a1_a2_same = bool(a1_fams & a2_fams)
    a3_a4_same = bool(a3_fams & a4_fams)
    summary["a1_a2_same_family"] = a1_a2_same
    summary["a3_a4_same_family"] = a3_a4_same
    summary["independence_note"] = (
        INDEPENDENCE_NOTE_SINGLE_MODEL if (a1_a2_same or a3_a4_same) else None
    )
    summary["family_guard_blocked_count"] = len(family_guard.blocked_events) if family_guard else 0
    summary["family_guard_events"] = list(family_guard.blocked_events) if family_guard else []
    return summary


def build_maker_checker_deltas(
    *,
    verified_count: int,
    disputed_count: int,
    a1_a2_same_family: bool,
) -> dict[str, Any]:
    """Compute Layer 3 agreement delta metrics with explicit same-family caveat."""
    total = verified_count + disputed_count
    rate = round(verified_count / total, 4) if total > 0 else None
    out: dict[str, Any] = {
        "verified_count": verified_count,
        "disputed_count": disputed_count,
        "total_obligations_compared": total,
        "obligation_agreement_rate": rate,
        "a1_a2_same_family": a1_a2_same_family,
        "agreement_implies_independent_confirmation": not a1_a2_same_family,
    }
    if a1_a2_same_family:
        out["caveat"] = MAKER_CHECKER_DELTA_CAVEAT
    return out
