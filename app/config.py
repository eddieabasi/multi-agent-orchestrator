from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    event_bus: str = "inprocess"
    state_store: str = "sqlite"
    sqlite_path: str = "./data/orchestrator.db"
    database_url: str = ""
    gemini_mode: str = "mock"
    gemini_model: str = "gemini-2.0-flash"
    google_cloud_project: str = ""
    google_cloud_location: str = "us-central1"
    use_secret_manager: bool = False
    pubsub_topic_prefix: str = "orchestrator"
    log_level: str = "INFO"
    max_context_chars: int = 4000

    @property
    def gcp_credentials_required(self) -> bool:
        return (
            self.event_bus == "pubsub"
            or self.state_store == "cloudsql"
            or self.gemini_mode == "vertex"
            or self.use_secret_manager
        )
