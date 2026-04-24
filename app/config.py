from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Server
    port: int = 8000
    app_base_url: str = "http://localhost:8000"
    candidate_portal_url: str = "http://localhost:3000"

    # Database
    database_url: str = "sqlite:///./hr_backend.db"

    # Auth
    jwt_secret: str = "dev-insecure-secret"
    jwt_algorithm: str = "HS256"
    invite_token_ttl_days: int = 7

    # Admin API
    admin_api_key: str = "dev-admin-key"

    # Mail backend: "smtp" to actually send via SMTP, "file" to write .html
    # files to ./outbox/ so you can see what the system would send without
    # configuring a real SMTP provider.
    mail_backend: str = "smtp"

    # SMTP
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_user: str = ""
    smtp_pass: str = ""
    mail_from: str = "HR Assessments <no-reply@example.com>"

    # Reminders
    reminder_windows_hours: str = "24,1"

    @property
    def reminder_windows(self) -> List[int]:
        return sorted(
            {int(x.strip()) for x in self.reminder_windows_hours.split(",") if x.strip().isdigit()},
            reverse=True,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
