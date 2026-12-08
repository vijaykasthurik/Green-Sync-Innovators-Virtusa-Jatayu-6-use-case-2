from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class IngestionSettings(BaseSettings):
    """Typed configuration for Layer 1 RSS intake, fetching, storage, and DB."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    feed_url: str = "https://rbi.org.in/notifications_rss.xml"
    listing_url: str = "https://rbi.org.in/Scripts/NotificationUser.aspx"
    user_agent: str = "GreenSyncComplianceWatcher/0.1 (regulatory-intake)"
    request_delay_seconds: float = 2.0
    request_timeout_seconds: float = 20.0
    max_retries: int = 3
    min_pdf_bytes: int = 2048

    database_url: str = "sqlite:///storage/track_a/pipeline.db"
    storage_dir: Path = Path("./storage/track_a")
    log_level: str = "INFO"


Settings = IngestionSettings
