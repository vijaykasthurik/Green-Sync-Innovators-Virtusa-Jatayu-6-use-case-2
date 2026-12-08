from pathlib import Path

from src.contracts.clause import ClauseRegistry
from src.contracts.context import ContextPack

FIXTURES_DIR = Path(__file__).resolve().parent


def load_registry(name: str) -> ClauseRegistry:
    clean = name[:-14] if name.endswith(".registry.json") else name.removesuffix(".json")
    for candidate in (
        FIXTURES_DIR / "registries" / f"{clean}.registry.json",
        FIXTURES_DIR / "track_a" / "registries" / f"{clean}.registry.json",
    ):
        if candidate.is_file():
            return ClauseRegistry.model_validate_json(candidate.read_text(encoding="utf-8"))
    raise FileNotFoundError(
        f"Registry fixture not found: {FIXTURES_DIR / 'registries' / f'{clean}.registry.json'}"
    )


def load_pack(name: str, *, track: str | None = None) -> ContextPack:
    clean = name.removesuffix(".json")
    if track == "track_a":
        path = FIXTURES_DIR / "track_a" / "packs" / f"{clean}.json"
    else:
        path = FIXTURES_DIR / "packs" / f"{clean}.json"
    if not path.is_file():
        raise FileNotFoundError(f"ContextPack fixture not found: {path}")
    return ContextPack.model_validate_json(path.read_text(encoding="utf-8"))


__all__ = ["FIXTURES_DIR", "load_pack", "load_registry"]
