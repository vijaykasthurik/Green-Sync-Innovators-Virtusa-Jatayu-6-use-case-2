"""Strip model, provider, library names and secrets from anything sent to the browser.

The term list is built from ``config/models.toml`` (read-only) plus the environment, so a new
model or provider configured in the backend is hidden without changing this file.
"""

from __future__ import annotations

import os
import re
import tomllib
from functools import lru_cache
from typing import Any

from src.api.config import REPO_ROOT

# Libraries / engines / services the backend uses. Never shown to users.
_STATIC_TERMS = [
    "opentyphoon",
    "typhoon",
    "nvidia",
    "nemotron",
    "minimaxai",
    "minimax",
    "poolside",
    "laguna",
    "ollama",
    "bge-m3",
    "baai",
    "sentence-transformers",
    "sentence_transformers",
    "huggingface",
    "ocria-nano",
    "ocria_nano",
    "ocria",
    "liteparse",
    "rapidocr",
    "rapid_ocr",
    "doctr",
    "paddleocr",
    "paddle",
    "tesseract",
    "pymupdf",
    "fitz",
    "onnxruntime",
    "onnx",
    "openai",
    "anthropic",
    "llama",
    "mistral",
    "qwen",
    "gemma",
    "deepseek",
    "bedrock",
    "amazon",
    "aws",
    "kimi",
    "moonshot",
    "moonshotai",
    "gpt-oss",
    "titan",
    "nova",
    "cohere",
    "integrate.api",
    "nim",
    "torch",
]

_PROVIDER_ALIASES = {
    "bedrock": "Service C",
    "typhoon": "Service A",
    "nim": "Service B",
    "local": "Local service",
}


@lru_cache(maxsize=1)
def _models_toml_terms() -> tuple[list[str], dict[str, str]]:
    path = REPO_ROOT / "config" / "models.toml"
    terms: set[str] = set()
    aliases: dict[str, str] = {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return [], {}

    def _walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if (
                    k in {"model", "provider", "fallback_model"}
                    and isinstance(v, str)
                    and v.lower() not in {"local", "remote", "default"}
                ):
                    terms.add(v)
                    for part in re.split(r"[/:]", v):
                        if len(part) >= 4 and part.lower() not in {"https", "http", "local"}:
                            terms.add(part)
                _walk(v)
        elif isinstance(obj, list):
            for it in obj:
                _walk(it)

    _walk(data)
    providers = data.get("providers", {}) if isinstance(data, dict) else {}
    for idx, name in enumerate(sorted(providers)):
        aliases[name] = _PROVIDER_ALIASES.get(name, f"Service {chr(ord('A') + idx)}")
        terms.add(name)
    return sorted(terms, key=len, reverse=True), aliases


@lru_cache(maxsize=1)
def _secret_values() -> tuple[str, ...]:
    vals: set[str] = set()
    env_file = REPO_ROOT / ".env"
    sources: list[tuple[str, str]] = list(os.environ.items())
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                sources.append((k.strip(), v.strip().strip('"').strip("'")))
    except OSError:
        pass
    for k, v in sources:
        if any(t in k.upper() for t in ("KEY", "SECRET", "TOKEN", "PASSWORD")) and len(v) >= 8:
            vals.add(v)
    return tuple(sorted(vals, key=len, reverse=True))


@lru_cache(maxsize=1)
def _pattern() -> re.Pattern[str]:
    toml_terms, _ = _models_toml_terms()
    terms = sorted({*toml_terms, *_STATIC_TERMS}, key=len, reverse=True)
    escaped = [re.escape(t) for t in terms if t]
    # Word-ish boundaries so "nim" does not eat "minimum"; model ids are matched whole first.
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + "|".join(escaped) + r")(?:[-_.:/][A-Za-z0-9.]+)*"
        r"(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


_KEY_ALIAS_RE = re.compile(r"\b([a-z]+)-(\d+)\b")


def provider_alias(name: str | None) -> str:
    if not name:
        return "Service"
    _, aliases = _models_toml_terms()
    return aliases.get(name.lower(), _PROVIDER_ALIASES.get(name.lower(), "Service"))


def key_alias(alias: str | None) -> str:
    """'service-a-3' (or, in older runs, 'typhoon-3') -> 'Service A · key 3'."""
    if not alias:
        return "Service"
    stored = re.fullmatch(r"service-([a-z])(?:-(\d+))?", alias.strip().lower())
    if stored:
        name = f"Service {stored.group(1).upper()}"
        return f"{name} · key {stored.group(2)}" if stored.group(2) else name
    m = _KEY_ALIAS_RE.fullmatch(alias.strip().lower())
    if m:
        return f"{provider_alias(m.group(1))} · key {m.group(2)}"
    return provider_alias(alias)


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    out = str(text)
    for secret in _secret_values():
        if secret in out:
            out = out.replace(secret, "[redacted]")
    out = re.sub(r"\b(sk|nvapi|key)-[A-Za-z0-9_\-]{12,}\b", "[redacted]", out)
    return _pattern().sub("[engine]", out)


_DROP_KEYS = {
    "model",
    "model_used",
    "models_used",
    "model_id",
    "model_ids",
    "configured_model",
    "provider",
    "base_url",
    "key_alias",
    "ocr_engine",
    "ocr_backend",
    "ocr_backend_licence",
    "engine",
    "adjudicator_model",
    "advocate_model",
    "challenger_model",
    "configured",
    "fallback",
    "all_resolved",
    "all_keys",
    "all_families",
    "configured_key",
    "api_key",
    "advocate_family",
    "challenger_family",
    "adjudicator_family",
    "family",
}


_ALIASED_MODEL_RE = re.compile(
    r"^(?:local-service(?:/model-[0-9a-f]{6})?"
    r"|service-[a-z0-9-]+/model-[0-9a-f]{6}|model-[0-9a-f]{6})$"
)


def _is_safe_aliased_models_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) > 0
        and all(isinstance(item, str) and bool(_ALIASED_MODEL_RE.match(item)) for item in value)
    )


def _expose_telemetry_model_names() -> bool:
    return os.environ.get("A2A_EXPOSE_MODEL_NAMES", "0").strip().lower() in ("1", "true", "yes")


def _is_nonempty_str_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) > 0
        and all(isinstance(item, str) and bool(item.strip()) for item in value)
    )


def clean_obj(obj: Any, *, _parent_key: str = "", _in_telemetry: bool = False) -> Any:
    """Recursively drop model/provider fields and scrub strings.

    Exception: inside ``metadata.telemetry`` (and its ``agents[]`` entries),
    ``models_used`` is preserved when every element is an already-aliased label,
    OR when ``A2A_EXPOSE_MODEL_NAMES=1`` (in which case raw model identifiers
    are allowed inside ``metadata.telemetry`` only, and nowhere else).
    """
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            kl = ks.lower()
            next_in_tel = _in_telemetry or (kl == "telemetry" and _parent_key == "metadata")
            if kl == "models_used":
                if _in_telemetry and (
                    _is_safe_aliased_models_list(v)
                    or (_expose_telemetry_model_names() and _is_nonempty_str_list(v))
                ):
                    out[ks] = list(v)
                continue
            if kl in _DROP_KEYS or kl.endswith("_model"):
                continue
            out[ks] = clean_obj(v, _parent_key=kl, _in_telemetry=next_in_tel)
        return out
    if isinstance(obj, list | tuple):
        return [clean_obj(v, _parent_key=_parent_key, _in_telemetry=_in_telemetry) for v in obj]
    if isinstance(obj, str):
        return clean_text(obj)
    return obj


def forbidden_terms() -> list[str]:
    """Terms that must never appear in a browser-facing response (used by tests)."""
    toml_terms, _ = _models_toml_terms()
    return sorted({t.lower() for t in [*toml_terms, *_STATIC_TERMS] if len(t) >= 4})
