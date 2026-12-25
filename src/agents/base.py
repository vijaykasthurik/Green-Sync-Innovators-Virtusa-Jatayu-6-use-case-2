import tomllib
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from src.contracts.envelope import Usage

__all__ = [
    "Agent",
    "ChainEntry",
    "ModelConfig",
    "ProviderConfig",
    "Usage",
    "load_model_configs",
    "model_family",
]

DEFAULT_MODELS_PATH = Path(__file__).resolve().parents[2] / "config" / "models.toml"
ProviderName = Literal["bedrock", "typhoon", "nim", "nvidia", "ollama", "local"]


class ProviderConfig(BaseModel):
    base_url: str = ""
    model: str = ""
    timeout_s: float = 30.0
    keys: list[str] = Field(default_factory=list)


class ChainEntry(BaseModel):
    provider: ProviderName
    key: int = 1
    model: str = ""
    key_env: str = ""
    base_url: str = ""
    timeout_s: float = 0.0

    @property
    def key_alias(self) -> str:
        if self.provider == "bedrock":
            return f"bedrock-{self.key}"
        if self.provider == "typhoon":
            return f"typhoon-{self.key}"
        if self.provider in ("nim", "nvidia"):
            return "nim" if self.key <= 1 else f"nim-{self.key}"
        return self.provider


class ModelConfig(BaseModel):
    provider: ProviderName
    model: str
    fallback: str | None = None
    extra_fallbacks: list[str] = Field(default_factory=list)
    temperature: float = 0.0
    max_tokens: int = 4096
    timeout_seconds: float = 100.0
    key_alias: str = ""
    key_env: str = ""
    base_url: str = ""
    paired_with: str | None = None
    chain: list[ChainEntry] = Field(default_factory=list)

    def effective_chain(self) -> list[ChainEntry]:
        """Return explicit chain entries or synthesize from legacy flat ModelConfig fields."""
        if self.chain:
            return list(self.chain)
        primary_alias = self.key_alias or (
            "nim" if self.provider in ("nim", "nvidia") else self.provider
        )
        entries = [
            ChainEntry(
                provider=self.provider,
                key=1,
                model=self.model,
                key_env=self.key_env
                or ("NVIDIA_API_KEY" if self.provider in ("nim", "nvidia") else ""),
                base_url=self.base_url,
                timeout_s=self.timeout_seconds,
            )
        ]
        seen_models = {self.model}
        for fb in [self.fallback, *self.extra_fallbacks]:
            if fb and fb not in seen_models:
                seen_models.add(fb)
                entries.append(
                    ChainEntry(
                        provider=self.provider,
                        key=1,
                        model=fb,
                        key_env=self.key_env
                        or ("NVIDIA_API_KEY" if self.provider in ("nim", "nvidia") else ""),
                        base_url=self.base_url,
                        timeout_s=self.timeout_seconds,
                    )
                )
        del primary_alias
        return entries


class Agent(Protocol):
    name: str
    slot: str


def model_family(model_id: str) -> str:
    """Extract a normalised family identifier from a model id."""
    low = model_id.lower().strip()
    if "." in low and "/" not in low:
        vendor = low.split(".", 1)[0]
        if vendor == "moonshotai":
            return "moonshot"
        if vendor == "zai":
            return "glm"
        if vendor in ("openai", "nvidia", "mistral", "minimax", "qwen", "deepseek", "google"):
            return vendor
    name = low.split("/")[-1]
    for prefix in (
        "typhoon",
        "deepseek",
        "kimi",
        "moonshot",
        "glm",
        "gemma",
        "llama",
        "qwen",
        "mistral",
        "nemotron",
        "gpt-oss",
        "minimax",
    ):
        if prefix in name:
            return prefix
    return low.split("/")[0]


def _default_key_env(provider: str, key_idx: int) -> str:
    if provider == "bedrock":
        return f"BEDROCK_API_KEY_{key_idx}"
    if provider == "typhoon":
        return f"TYPHOON_API_KEY_{key_idx}"
    if provider in ("nim", "nvidia"):
        return "NVIDIA_API_KEY" if key_idx <= 1 else f"NVIDIA_API_KEY_{key_idx}"
    return ""


def _resolve_chain_slot(
    slot: str,
    slot_raw: dict,
    providers: dict[str, ProviderConfig],
) -> ModelConfig:
    raw_chain = slot_raw.get("chain") or []
    if not raw_chain:
        raise ValueError(f"Slot '{slot}' must define at least one entry in chain")

    resolved_entries: list[ChainEntry] = []
    for raw_item in raw_chain:
        item = dict(raw_item)
        prov_name = str(item["provider"])
        p_cfg = providers.get(prov_name)
        key_idx = int(item.get("key", 1))
        model_id = str(item.get("model") or (p_cfg.model if p_cfg else ""))
        if not model_id:
            raise ValueError(f"Slot '{slot}' entry for provider '{prov_name}' has no model id")
        key_env = str(item.get("key_env") or "")
        if not key_env:
            if p_cfg and 1 <= key_idx <= len(p_cfg.keys):
                key_env = p_cfg.keys[key_idx - 1]
            else:
                key_env = _default_key_env(prov_name, key_idx)
        base_url = str(item.get("base_url") or (p_cfg.base_url if p_cfg else ""))
        timeout_s = float(item.get("timeout_s") or (p_cfg.timeout_s if p_cfg else 65.0))
        resolved_entries.append(
            ChainEntry(
                provider=prov_name,  # type: ignore[arg-type]
                key=key_idx,
                model=model_id,
                key_env=key_env,
                base_url=base_url,
                timeout_s=timeout_s,
            )
        )

    primary = resolved_entries[0]
    fallback = resolved_entries[1].model if len(resolved_entries) > 1 else None
    extra_fallbacks = [e.model for e in resolved_entries[2:]]
    return ModelConfig(
        provider=primary.provider,
        model=primary.model,
        fallback=fallback,
        extra_fallbacks=extra_fallbacks,
        temperature=float(slot_raw.get("temperature", 0.0)),
        max_tokens=int(slot_raw.get("max_tokens", 8192)),
        timeout_seconds=primary.timeout_s,
        key_alias=primary.key_alias,
        key_env=primary.key_env,
        base_url=primary.base_url,
        paired_with=slot_raw.get("paired_with"),
        chain=resolved_entries,
    )


def load_model_configs(path: Path | None = None) -> dict[str, ModelConfig]:
    cfg_path = path or DEFAULT_MODELS_PATH
    with cfg_path.open("rb") as f:
        raw = tomllib.load(f)

    if "slots" in raw:
        providers = {
            name: ProviderConfig.model_validate(vals)
            for name, vals in raw.get("providers", {}).items()
        }
        configs: dict[str, ModelConfig] = {
            slot: _resolve_chain_slot(slot, vals, providers) for slot, vals in raw["slots"].items()
        }
        if "embed" in raw:
            embed_raw = dict(raw["embed"])
            if str(embed_raw.get("provider", "")).lower() == "cloud_chain":
                first = (embed_raw.get("chain") or [{}])[0]
                configs["embed"] = ModelConfig(
                    provider=first.get("provider", "bedrock"),
                    model=first.get("model", "embed_primary"),
                    timeout_seconds=float(first.get("timeout_s", 15.0)),
                )
            else:
                configs["embed"] = ModelConfig.model_validate(embed_raw)
        # Guard against forbidden Typhoon-sibling nano-30b-a3b on paired verification slots
        for checked in ("a2", "a4"):
            if checked in configs:
                for entry in configs[checked].chain:
                    if "nemotron-3-nano-omni-30b-a3b-reasoning" in entry.model.lower():
                        raise ValueError(
                            f"Slot '{checked}' cannot include {entry.model!r} "
                            "(same Qwen3-30B-A3B base)"
                        )
        # Enforce family independence when slots do NOT share an explicit single-model provider
        for s1, s2 in (("a1", "a2"), ("a3", "a4")):
            if s1 in configs and s2 in configs:
                f1 = model_family(configs[s1].model)
                f2 = model_family(configs[s2].model)
                if f1 == f2 and configs[s1].provider != "typhoon":
                    raise ValueError(
                        f"{s1.upper()} ({configs[s1].model}) and {s2.upper()} "
                        f"({configs[s2].model}) must belong to different model families."
                    )
        return configs

    configs = {slot: ModelConfig.model_validate(vals) for slot, vals in raw.items()}
    if "a1" in configs and "a2" in configs:
        if model_family(configs["a1"].model) == model_family(configs["a2"].model):
            raise ValueError(
                f"A1 ({configs['a1'].model}) and A2 ({configs['a2'].model}) "
                "must belong to different model families."
            )
    if "a3" in configs and "a4" in configs:
        if model_family(configs["a3"].model) == model_family(configs["a4"].model):
            raise ValueError(
                f"A3 ({configs['a3'].model}) and A4 ({configs['a4'].model}) "
                "must belong to different model families."
            )
    return configs
