"""Replace provider and model names with aliases before a run artefact is written.

Run artefacts are evidence. They record which service and model did what, under stable aliases.
Only identifiers are replaced (model ids, key aliases, provider values, system notes), never
free text: a circular may say "NIM" and mean net interest margin.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

_MODELS_TOML = Path(__file__).resolve().parents[2] / "config" / "models.toml"

PROVIDERS = {
    "bedrock": "service-c",
    "typhoon": "service-a",
    "nim": "service-b",
    "nvidia": "service-b",
    "ollama": "local-service",
}
_HOSTS = {
    "api.opentyphoon.ai": "service-a.invalid",
    "integrate.api.nvidia.com": "service-b.invalid",
}
_HOST_PATTERNS = [
    (re.compile(r"bedrock-mantle\.[a-z0-9-]+\.api\.aws"), "service-c.invalid"),
    (re.compile(r"bedrock-runtime\.[a-z0-9-]+\.amazonaws\.com"), "service-c.invalid"),
]
# Keys whose values are sentences written by this system about its own services.
_NOTE_KEYS = {"independence_note", "caveat", "fallback_reason", "fallback_reasons", "error"}

_B, _E = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"
_KEY_ALIAS = re.compile(_B + r"(bedrock|typhoon|nim|nvidia)-(\d+)(?![A-Za-z0-9.])")
_PREFIX = re.compile(_B + r"(bedrock|typhoon|nim|ollama)(?=[/:])")
_ENV = re.compile(_B + r"(BEDROCK|TYPHOON|NVIDIA|OLLAMA)(?=_)")
# Ids not listed in models.toml (an environment override, say) still name their vendor.
_VENDOR_ID = re.compile(
    _B
    + r"(?:(?:minimaxai|moonshotai|mistralai|nvidia|poolside|BAAI)/[A-Za-z0-9._:-]*[A-Za-z0-9]"
    r"|(?:openai|nvidia|mistral|minimax|moonshotai|qwen|deepseek|zai|google)\.[A-Za-z0-9._:-]*[A-Za-z0-9]"
    r"|typhoon-v[A-Za-z0-9._-]*[A-Za-z0-9])"
)
_WORD = re.compile(
    _B
    + r"(opentyphoon|typhoon|bedrock|amazon|aws|nvidia|nim|ollama|kimi|moonshot|moonshotai"
    + r"|gpt-oss|titan|nova|qwen|openai|mistral|minimax|nemotron|deepseek|glm|ocria-nano|ocria_nano|ocria)"
    + _E,
    re.IGNORECASE,
)
_OCR_ENGINE_RE = re.compile(_B + r"(ocria-nano|ocria_nano|ocria)" + _E, re.IGNORECASE)
_FAMILY_KEYS = {"all_families", "primary_family"}


@lru_cache(maxsize=1)
def _models() -> tuple[re.Pattern[str] | None, dict[str, str]]:
    """Every model id in config/models.toml, with and without its vendor prefix."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("model", "fallback_model") and isinstance(value, str):
                    found.add(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(tomllib.loads(_MODELS_TOML.read_text(encoding="utf-8")))
    names: dict[str, str] = {}
    for model in found:
        alias = _model_alias(model)
        names[model] = alias
        names[model.split("/")[-1]] = alias
    if not names:
        return None, names
    longest_first = sorted(names, key=len, reverse=True)
    return re.compile(_B + "(?:" + "|".join(map(re.escape, longest_first)) + ")" + _E), names


def _model_alias(model: str) -> str:
    return "model-" + hashlib.sha256(model.encode()).hexdigest()[:6]


def _text(value: str, *, note: bool) -> str:
    if value in PROVIDERS:
        return PROVIDERS[value]
    value = _OCR_ENGINE_RE.sub("ocr_engine", value)
    pattern, names = _models()
    if pattern is not None:
        value = pattern.sub(lambda m: names[m.group(0)], value)
    value = _VENDOR_ID.sub(lambda m: _model_alias(m.group(0)), value)
    value = _KEY_ALIAS.sub(lambda m: f"{PROVIDERS[m.group(1)]}-{m.group(2)}", value)
    value = _PREFIX.sub(lambda m: PROVIDERS[m.group(1)], value)
    value = _ENV.sub(lambda m: PROVIDERS[m.group(1).lower()].replace("-", "_").upper(), value)
    for host, alias in _HOSTS.items():
        value = value.replace(host, alias)
    for host_pat, alias in _HOST_PATTERNS:
        value = host_pat.sub(alias, value)
    value = value.replace("OpenTyphoon", "Service A")
    if note:
        value = _WORD.sub(lambda m: PROVIDERS.get(m.group(1).lower(), "service-c"), value)
    return value


def alias_names(obj: Any, *, _note: bool = False, _family: bool = False) -> Any:
    """A copy of ``obj`` (JSON-like) with provider and model names replaced by aliases."""
    if isinstance(obj, dict):
        return {
            (_text(k, note=False) if isinstance(k, str) else k): alias_names(
                v, _note=_note or k in _NOTE_KEYS, _family=_family or k in _FAMILY_KEYS
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list | tuple):
        return [alias_names(v, _note=_note, _family=_family) for v in obj]
    if isinstance(obj, str):
        if _family:
            return "family-" + hashlib.sha256(obj.lower().encode()).hexdigest()[:6]
        return _text(obj, note=_note)
    return obj
