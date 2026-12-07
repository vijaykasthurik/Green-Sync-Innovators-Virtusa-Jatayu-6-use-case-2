from pathlib import Path

from src.contracts.clause import ClauseRegistry
from src.contracts.context import ContextPack

FIXTURES_DIR = Path(__file__).resolve().parent


def load_registry(name: str) -> ClauseRegistry:
    path = FIXTURES_DIR / "registries" / f"{name}.registry.json"
    return ClauseRegistry.model_validate_json(path.read_text(encoding="utf-8"))


def load_pack(name: str) -> ContextPack:
    path = FIXTURES_DIR / "packs" / f"{name}.json"
    return ContextPack.model_validate_json(path.read_text(encoding="utf-8"))
