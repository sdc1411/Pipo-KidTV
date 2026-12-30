from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PIPO_KIDTV_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_path: Path = Path("./data/pipo_kidtv.db")
    media_dir: Path = Path("./data/question-media")
    static_dir: Path = Path("./static/parent")
    apk_dir: Path = Path("./releases")
    secret_key: str = ""
    initial_admin_password: str = "pipokidtv123"
    initial_parent_pin: str = "1234"
    tv_token: str = ""
    lan_host: str = "192.168.1.22"
    http_port: int = 8091
    https_port: int = 8444
    timezone: str = "Asia/Ho_Chi_Minh"
    enable_background_workers: bool = True
    session_max_age_sec: int = 30 * 24 * 3600
    tv_apk_version_code: int = 17
    tv_apk_version_name: str = "1.5.1"
    tv_device_ip: str = "192.168.1.65"
    public_base_url: str = ""
    max_active_bots: int = 50
    super_admin_email: str = "diepmai.tech@gmail.com"
    google_client_id: str = ""
    google_client_secret: str = ""
    password_login_enabled: bool | None = None
