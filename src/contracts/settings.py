from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings shared across Track A and Track B."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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
