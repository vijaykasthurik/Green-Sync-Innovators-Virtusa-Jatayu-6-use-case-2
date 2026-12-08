from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings shared across Track A and Track B."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    typhoon_base_url: str = "https://api.opentyphoon.ai/v1"
    typhoon_api_key_1: str = ""
    typhoon_api_key_2: str = ""
    typhoon_api_key_3: str = ""
    typhoon_api_key_4: str = ""

    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    ollama_base_url: str = "http://localhost:11434/v1"

    database_url: str = "sqlite:///storage/pipeline.db"
    storage_dir: Path = Path("./storage")

    llm_cache: bool = True
    llm_cache_dir: Path = Path("./storage/llm_cache")
    ocr_cache_dir: Path = Path("./storage/ocr_cache")

    log_level: str = "INFO"


settings = Settings()
