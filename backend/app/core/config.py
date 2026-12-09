import secrets
from pathlib import Path
from typing import Literal, Self

from pydantic import AnyHttpUrl, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated application configuration. Environment overrides backend/.env."""

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    app_name: str = Field(default="BugDNA AI", min_length=1)
    app_version: str = Field(default="0.1.0", min_length=1)
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = Field(default="/api/v1", pattern=r"^(/[A-Za-z0-9_-]+)+$")
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: list[AnyHttpUrl] = [
        AnyHttpUrl("http://localhost:3000"),
        AnyHttpUrl("http://127.0.0.1:3000"),
    ]

    scanner_authorized_roots: list[Path] = []
    scanner_max_file_size_bytes: int = Field(default=1048576, gt=0, le=4194304)
    scanner_max_files: int = Field(default=5000, gt=0, le=20000)
    scanner_timeout_seconds: float = Field(default=120, gt=0, le=600)
    scanner_max_concurrent_scans: int = Field(default=1, ge=1, le=4)
    scanner_report_ttl_seconds: int = Field(default=3600, gt=0)
    scanner_max_stored_reports: int = Field(default=20, ge=1, le=100)
    scanner_max_report_bytes: int = Field(default=2097152, ge=4096, le=8388608)
    scanner_follow_symlinks: Literal[False] = False
    ai_enabled: bool = False
    ai_provider: Literal["ollama", "disabled"] = "ollama"
    ai_model: str = Field(default="qwen2.5-coder:1.5b", min_length=1, max_length=128)
    ollama_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434")
    ai_timeout_seconds: float = Field(default=25, gt=0, le=120)
    ai_max_context: int = Field(default=2048, ge=1024, le=4096)
    ai_max_output_tokens: int = Field(default=384, ge=32, le=1024)
    disabled_rules: list[str] = []
    scanner_extra_exclusions: list[str] = []
    test_runner_mode: Literal["disabled", "docker"] = "disabled"
    test_runner_image: str = Field(default="bugdna-test-runner:local", min_length=1, max_length=128)
    test_runner_timeout_seconds: int = Field(default=30, ge=5, le=120)
    database_url: str = Field(default="sqlite:///./bugdna.db", min_length=1)
    auth_secret_key: str = Field(
        default_factory=lambda: secrets.token_urlsafe(48), min_length=32
    )
    auth_token_ttl_minutes: int = Field(default=1440, ge=5, le=43200)
    github_webhook_secret: str = Field(default="")
    github_app_slug: str = Field(default="bugdna-ai-by-prans", max_length=128)
    github_app_client_id: str = Field(default="", max_length=128)
    github_app_client_secret: str = Field(default="", max_length=256)
    github_app_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/api/v1/github/oauth/callback",
        max_length=512,
    )
    google_client_id: str = Field(default="", max_length=256)
    github_api_base_url: AnyHttpUrl = AnyHttpUrl("https://api.github.com")
    github_oauth_base_url: AnyHttpUrl = AnyHttpUrl("https://github.com")
    backend_origin: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8000")
    frontend_origin: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:3000")
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=120)
    password_reset_cooldown_seconds: int = Field(default=60, ge=0, le=3600)
    password_reset_rate_limit_max: int = Field(default=5, ge=1, le=50)
    password_reset_rate_limit_window_seconds: int = Field(default=900, ge=60, le=86400)
    mail_mode: Literal["disabled", "capture", "smtp"] = "disabled"
    smtp_host: str = Field(default="", max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="", max_length=255)
    smtp_password: str = Field(default="", max_length=255)
    smtp_from_email: str = Field(default="noreply@bugdna.local", max_length=255)
    smtp_use_tls: bool = True

    @model_validator(mode="after")
    def safe_configuration(self) -> Self:
        url = self.ollama_base_url
        if (
            url.host not in {"127.0.0.1", "[::1]"}
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path != "/"
        ):
            raise ValueError("Ollama requires a numeric loopback origin")
        for root in self.scanner_authorized_roots:
            if not root.is_absolute() or root.resolve() in (
                Path("/"),
                Path.home().resolve(),
            ):
                raise ValueError("Configure explicit absolute project directories")
        self.scanner_authorized_roots = [
            root.resolve() for root in self.scanner_authorized_roots
        ]
        for origin in self.cors_origins:
            if (
                origin.username
                or origin.password
                or origin.query
                or origin.fragment
                or origin.path != "/"
                or "*" in str(origin)
            ):
                raise ValueError("CORS entries must be explicit HTTP origins")
        if self.app_env == "production" and ("auth_secret_key" not in self.model_fields_set or self.auth_secret_key == "dev-only-insecure-secret-change-in-production-32b"):
            raise ValueError("Production requires an explicit authentication signing key")
        if (
            self.app_env == "production"
            and self.mail_mode == "smtp"
            and self.frontend_origin.scheme != "https"
        ):
            raise ValueError("FRONTEND_ORIGIN must use HTTPS in production")
        if self.debug and self.app_env == "production":
            raise ValueError("Debug must be disabled in production")
        if self.app_env == "production" and self.auth_secret_key.startswith(
            "dev-only-insecure"
        ):
            raise ValueError("Configure a unique AUTH_SECRET_KEY in production")
        if (
            "github_app_redirect_uri" not in self.model_fields_set
            and "backend_origin" in self.model_fields_set
        ):
            self.github_app_redirect_uri = (
                f"{str(self.backend_origin).rstrip('/')}"
                f"{self.api_v1_prefix}/github/oauth/callback"
            )
        if "frontend_origin" in self.model_fields_set:
            normalized_fe = str(self.frontend_origin).rstrip("/")
            if all(str(o).rstrip("/") != normalized_fe for o in self.cors_origins):
                self.cors_origins = [*self.cors_origins, self.frontend_origin]
        return self
