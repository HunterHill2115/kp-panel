import os
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Baza – domyślnie SQLite (lokalnie / test). Na produkcji ustaw DATABASE_URL na Postgres (Neon)
    database_url: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./szydlow_panel.sqlite3")

    # Secret do sesji / JWT
    secret_key: str = os.getenv("SECRET_KEY", "szydlow-panel-zmien-to-na-produkcji-32chars!!")

    # Token bota Discord (ten sam co bot) – do wysyłania paneli, ról, nicków itd.
    discord_token: str = os.getenv("DISCORD_TOKEN", "")
    guild_id: int = int(os.getenv("GUILD_ID", "0") or 0)

    # Kanały (opcjonalnie, można nadpisać z .env)
    application_channel_id: int = int(os.getenv("APPLICATION_CHANNEL_ID", "0") or 0)
    log_channel_id: int = int(os.getenv("LOG_CHANNEL_ID", "0") or 0)
    badges_channel_id: int = int(os.getenv("BADGES_CHANNEL_ID", "0") or 0)
    results_channel_id: int = int(os.getenv("RESULTS_CHANNEL_ID", "0") or 0)
    duty_log_channel_id: int = int(os.getenv("DUTY_LOG_CHANNEL_ID", "0") or 0)
    mandaty_channel_id: int = int(os.getenv("MANDATY_CHANNEL_ID", "0") or 0)
    kartoteka_channel_id: int = int(os.getenv("KARTOTEKA_CHANNEL_ID", "0") or 0)
    awanse_channel_id: int = int(os.getenv("AWANSE_CHANNEL_ID", "0") or 0)
    pochwaly_channel_id: int = int(os.getenv("POCHWALY_CHANNEL_ID", "0") or 0)
    score_channel_id: int = int(os.getenv("SCORE_CHANNEL_ID", "0") or 0)
    skargi_channel_id: int = int(os.getenv("SKARGI_CHANNEL_ID", "0") or 0)

    # Session
    session_max_age: int = 60 * 60 * 24 * 7  # 7 dni

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
