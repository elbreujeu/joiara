from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    debug: bool = True
    app_name: str = "joiara"
    public_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:5173"
    cookie_secure: bool = False
    session_ttl_days: int = 30
    secret_key: str = "dev-secret-change-me"

    data_dir: Path = REPO_ROOT / "data"
    database_path: Path | None = None
    uploads_dir: Path | None = None
    requests_dir: Path | None = None

    dev_show_otp: bool = True
    otp_ttl_minutes: int = 10
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 60
    otp_rate_limit_per_hour: int = 10
    login_rate_limit_per_15min: int = 30

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""

    apple_client_id: str = ""
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_private_key: str = ""
    apple_private_key_path: str = ""
    apple_redirect_uri: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "joiara <no-reply@example.com>"
    smtp_starttls: bool = True
    smtp_ssl: bool = False

    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    llm_stub: bool = False
    llm_timeout_seconds: float = 120.0

    stripe_secret_key: str = ""
    stripe_publishable_key: str = ""
    stripe_webhook_secret: str = ""

    admin_token: str = "dev-admin-token-change-me"

    trust_proxy_mode: str = "none"  # none | cloudflare | any
    extra_allowed_origins: str = ""
    llm_rate_limit_per_5min: int = 120
    upload_rate_limit_per_hour: int = 60
    feedback_rate_limit_per_hour: int = 10
    report_rate_limit_per_hour: int = 30
    invite_redeem_rate_limit_per_hour: int = 20
    max_request_body_bytes: int = 16 * 1024 * 1024
    new_user_red_gems: int = 100
    new_user_blue_gems: int = 0
    free_inspiration_per_day: int = 3
    free_inner_thought_per_day: int = 3
    free_memory_reel_per_day: int = 0
    free_regenerate_per_day: int = 3
    session_cookie_name: str = "session"
    session_hint_cookie_name: str = "joiara_session_hint"

    # Derived helpers -----------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() in {"production", "prod"}

    @property
    def cors_origin_regex(self) -> str | None:
        if self.is_production:
            return None
        # Developer convenience: Vite dev/preview on any localhost port and
        # temporary cloudflared quick tunnels.
        return (
            r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"
            r"|^https://[a-z0-9-]+\.trycloudflare\.com$"
        )

    @property
    def llm_use_stub(self) -> bool:
        return self.llm_stub or not bool(self.llm_api_key)

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir

    @property
    def resolved_database_path(self) -> Path:
        if self.database_path is not None:
            return self.database_path
        return self.resolved_data_dir / "joiara.db"

    @property
    def resolved_uploads_dir(self) -> Path:
        if self.uploads_dir is not None:
            return self.uploads_dir
        return self.resolved_data_dir / "uploads"

    @property
    def resolved_requests_dir(self) -> Path:
        if self.requests_dir is not None:
            return self.requests_dir
        return self.resolved_data_dir / "requests"

    @property
    def database_url(self) -> str:
        path = self.resolved_database_path
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{path}"

    @property
    def public_base_url_clean(self) -> str:
        return self.public_base_url.rstrip("/")

    @property
    def frontend_url_clean(self) -> str:
        return self.frontend_url.rstrip("/")

    @property
    def google_redirect_uri_effective(self) -> str:
        return self.google_redirect_uri or (
            f"{self.public_base_url_clean}/api/v1/auth/oauth/google/callback"
        )

    @property
    def apple_redirect_uri_effective(self) -> str:
        return self.apple_redirect_uri or (
            f"{self.public_base_url_clean}/api/v1/auth/oauth/apple/callback"
        )

    @property
    def google_oauth_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def apple_oauth_configured(self) -> bool:
        key = self.apple_private_key or self.apple_private_key_path
        return bool(
            self.apple_client_id
            and self.apple_team_id
            and self.apple_key_id
            and key
        )

    def oauth_configured(self, provider: str) -> bool:
        if provider == "google":
            return self.google_oauth_configured
        if provider == "apple":
            return self.apple_oauth_configured
        return False

    @property
    def oauth_providers(self) -> list[str]:
        providers: list[str] = []
        if self.google_oauth_configured:
            providers.append("google")
        if self.apple_oauth_configured:
            providers.append("apple")
        return providers

    @property
    def allowed_origins(self) -> list[str]:
        origins = {
            self.frontend_url_clean,
            self.public_base_url_clean,
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        }
        for extra in self.extra_allowed_origins.split(","):
            extra = extra.strip().rstrip("/")
            if extra:
                origins.add(extra)
        return sorted(o for o in origins if o)


@lru_cache
def get_settings() -> Settings:
    return Settings()
