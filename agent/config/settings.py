from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from pydantic_settings import BaseSettings


class CheckpointerBackend(str, Enum):
    """Backend lưu trữ checkpoint cho LangGraph.

    - MEMORY: In-memory, mất khi restart (dev/test)
    - SQLITE: File-based, persistent, phù hợp agent cá nhân
    - POSTGRES: Server-based, scalable, cho multi-user production
    """

    MEMORY = "memory"
    SQLITE = "sqlite"
    POSTGRES = "postgres"


# ── Sub-configs (single source of truth cho defaults) ────────


class TrimConfig(BaseModel):
    """Cấu hình cắt ngắn tin nhắn để kiểm soát context window.

    Chỉ áp dụng cho messenger bots (Telegram, Discord, ...),
    không ảnh hưởng đến CLI/API.
    """

    enabled: bool = True
    max_tokens: int = 48000
    strategy: str = "last"  # "last" = giữ tin nhắn gần nhất


class TelegramConfig(BaseModel):
    """Cấu hình Telegram bot."""

    enabled: bool = False
    token: str = ""
    trim: TrimConfig = TrimConfig()


class DiscordConfig(BaseModel):
    """Cấu hình Discord bot."""

    enabled: bool = False
    token: str = ""
    trim: TrimConfig = TrimConfig()


class BotsConfig(BaseModel):
    """Cấu hình tất cả messenger bots."""

    telegram: TelegramConfig = TelegramConfig()
    discord: DiscordConfig = DiscordConfig()


class SchedulerConfig(BaseModel):
    """Cấu hình scheduler service."""

    enabled: bool = True
    sqlite_path: str = str(
        Path.home() / ".kaka-agent" / "data" / "scheduler.db"
    )
    max_jobs_per_user: int = 20
    timezone: str = "Asia/Ho_Chi_Minh"


class DashboardConfig(BaseModel):
    """Cấu hình dashboard web UI (UI Web).
    Host và Port hiện tại cũng dùng chung cho API Server (cả ACP và Dashboard).
    """

    enabled: bool = True
    host: str = "localhost"
    port: int = 8000


class ACPConfig(BaseModel):
    """Cấu hình cho Agent Client Protocol (kết nối IDE/Editor)."""

    enabled: bool = True



class GmailConfig(BaseModel):
    """Cấu hình Gmail."""

    enabled: bool = False
    credentials_path: str = str(
        Path.home() / ".kaka-agent" / "credentials.json"
    )
    token_path: str = str(Path.home() / ".kaka-agent" / "token.pickle")
    scopes: list[str] = ["https://www.googleapis.com/auth/gmail.modify"]


class PairingConfig(BaseModel):
    """Cấu hình Pairing Service."""

    code_length: int = 6
    code_ttl_seconds: int = 300  # 5 phút


# ── Main settings ────────────────────────────────────────────



class AuthConfig(BaseModel):
    """Cấu hình xác thực và bảo mật."""

    session_expiry: int = 86400  # 24 giờ
    max_login_attempts: int = 5
    lockout_duration: int = 300  # 5 phút
    password_min_length: int = 4


class Settings(BaseSettings):
    """Cấu hình ứng dụng — single source of truth cho mọi default values.

    Ưu tiên: env vars > .env file > defaults ở đây.
    YAML config (~/.kaka-agent/config.yaml) override ở runtime qua ConfigStore.
    """

    # Default settings — intentionally empty, must be configured via setup wizard or dashboard.
    default_model: str = ""
    recursion_limit: int = 100
    working_dir: str = str(Path.home() / "kaka-agent")

    # Persistence / Checkpointer
    checkpointer_backend: CheckpointerBackend = CheckpointerBackend.SQLITE
    checkpoint_sqlite_path: str = str(
        Path.home() / ".kaka-agent" / "data" / "checkpoints.db"
    )
    checkpoint_postgres_uri: str = ""

    # Scheduler Persistence
    scheduler_backend: CheckpointerBackend = CheckpointerBackend.SQLITE
    scheduler_postgres_uri: str = ""

    # Secret Store (Sensitive Data) — legacy, kept for UserStore DB path
    secret_store_sqlite_path: str = str(
        Path.home() / ".kaka-agent" / "data" / "secrets.db"
    )

    # Unified Config Store (SQLite)
    config_db_path: str = str(
        Path.home() / ".kaka-agent" / "data" / "config.db"
    )

    # Bots & Dashboard
    bots: BotsConfig = BotsConfig()
    dashboard: DashboardConfig = DashboardConfig()
    acp: ACPConfig = ACPConfig()
    scheduler: SchedulerConfig = SchedulerConfig()
    auth: AuthConfig = AuthConfig()
    gmail: GmailConfig = GmailConfig()
    pairing: PairingConfig = PairingConfig()

    model_config = ConfigDict(extra="ignore")


settings = Settings()
