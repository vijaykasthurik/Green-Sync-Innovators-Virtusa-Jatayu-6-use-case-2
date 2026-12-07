import tomllib
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from src.contracts.envelope import Usage

__all__ = ["Agent", "ModelConfig", "Usage", "load_model_configs", "model_family"]

DEFAULT_MODELS_PATH = Path(__file__).resolve().parents[2] / "config" / "models.toml"


class ModelConfig(BaseModel):
    provider: Literal["nvidia", "ollama", "local"]
    model: str
    fallback: str | None = None
    extra_fallbacks: list[str] = Field(default_factory=list)
    temperature: float = 0.0
    max_tokens: int = 4096
    timeout_seconds: float = 100.0


class Agent(Protocol):
    name: str
    slot: str


def model_family(model_id: str) -> str:
    """Extract a normalised family identifier from a model id like 'deepseek-ai/deepseek-v3.2'."""
    name = model_id.lower().split("/")[-1]
    for prefix in ("deepseek", "kimi", "moonshot", "glm", "gemma", "llama", "qwen", "mistral"):
        if prefix in name:
            return prefix
    return model_id.lower().split("/")[0]


def load_model_configs(path: Path | None = None) -> dict[str, ModelConfig]:
    cfg_path = path or DEFAULT_MODELS_PATH
    with cfg_path.open("rb") as f:
        raw = tomllib.load(f)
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
