from functools import lru_cache
import ipaddress
import math
import re
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


DEFAULT_INSECURE_SECRET = "change-me-to-a-long-random-secret"
_WEAK_SECRET_MARKERS = (
    "change-me",
    "changeme",
    "secret",
    "password",
    "careeros",
    "example",
    "default",
    "123456",
    "qwerty",
)


def _is_weak_secret(value: str) -> bool:
    """Return True when a secret looks weak, default, or trivially guessable."""
    if not isinstance(value, str) or len(value) < 32:
        return True
    if value.strip() != value or any(char.isspace() for char in value):
        return True
    lowered = value.lower()
    if any(marker in lowered for marker in _WEAK_SECRET_MARKERS):
        return True
    # Reject low-diversity secrets such as repeated characters or short alphabets.
    if len(set(value)) < 10:
        return True
    return False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CareerOS AI"
    environment: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"

    secret_key: str = DEFAULT_INSECURE_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # Symmetric credential encryption (supports secret rotation via previous key)
    encryption_key: str | None = None
    encryption_previous_key: str | None = None

    database_url: str = "postgresql+psycopg://careeros:careeros@localhost:5433/careeros"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30
    db_connect_timeout_seconds: int = 5

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"

    # Optional configurable LLM provider for natural-language explanations (never for scoring)
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 10.0
    llm_max_retries: int = 2
    llm_max_tokens: int = 900
    # Hard cap on provider HTTP attempts for one project recommendation request.
    project_recommendation_max_provider_calls: int = 5

    # AI response cache and duplicate-request protection controls
    ai_cache_enabled: bool = True
    ai_cache_ttl_seconds: int = 900
    ai_cache_max_entries: int = 2000
    ai_singleflight_wait_seconds: float = 3.0

    # GitHub OAuth / App integration (read-only least-privilege defaults)
    # Optional classic OAuth App for public account connection only (scope: read:user).
    github_client_id: str | None = None
    github_client_secret: str | None = None
    # Optional GitHub App for read-only private repository analysis.
    # Configure repository permissions: Metadata=Read-only, Contents=Read-only.
    github_app_id: str | None = None
    github_app_private_key: str | None = None
    github_app_client_id: str | None = None
    github_app_client_secret: str | None = None
    github_app_slug: str | None = None
    github_redirect_uri: str = "http://localhost:5173/github/callback"
    github_oauth_authorize_url: str = "https://github.com/login/oauth/authorize"
    github_oauth_token_url: str = "https://github.com/login/oauth/access_token"
    github_api_base_url: str = "https://api.github.com"
    github_request_timeout_seconds: float = 10.0

    # API rate limiting and payload protection
    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 60
    rate_limit_auth_requests: int = 20
    rate_limit_ai_requests: int = 15
    rate_limit_ai_window_seconds: int = 60
    rate_limit_default_requests: int = 120
    rate_limit_unauthenticated_requests: int = 60
    rate_limit_expensive_requests: int = 30
    rate_limit_local_max_keys: int = 10_000
    rate_limit_cleanup_interval_seconds: int = 60
    rate_limit_retention_seconds: int = 3600
    # Comma-separated proxy IPs/CIDRs. Forwarded headers are trusted only from these peers.
    trusted_proxy_ips: str = ""
    max_request_body_bytes: int = 1_048_576  # 1 MiB
    max_request_json_depth: int = 32
    # Bounded readiness probe timeout so a stalled database cannot hang health checks.
    health_check_timeout_seconds: float = 3.0
    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    def _validate_database_url(self) -> None:
        """Validate DATABASE_URL safely without echoing credentials or host details."""
        raw = (self.database_url or "").strip()
        if not raw:
            raise RuntimeError("DATABASE_URL is required and must be a valid database URL.")
        try:
            parsed = make_url(raw)
            drivername = parsed.drivername or ""
        except Exception:
            raise RuntimeError("DATABASE_URL is invalid or unsupported.") from None
        if not drivername.startswith(("postgresql", "sqlite")):
            raise RuntimeError("DATABASE_URL must use a supported PostgreSQL or SQLite driver.")
        if self.is_production:
            if not drivername.startswith("postgresql"):
                raise RuntimeError("DATABASE_URL must use PostgreSQL in production.")
            username = parsed.username or ""
            password = parsed.password or ""
            host = (parsed.host or "").lower()
            if username == "careeros" and password == "careeros":
                raise RuntimeError(
                    "DATABASE_URL must not use the default development credentials in production."
                )
            if host in {"localhost", "127.0.0.1", "::1"}:
                raise RuntimeError("DATABASE_URL must not point to localhost in production.")

    def _validate_trusted_proxy_ips(self) -> None:
        """Validate trusted proxy entries without echoing raw configuration."""
        for item in (self.trusted_proxy_ips or "").split(","):
            token = item.strip()
            if not token:
                continue
            try:
                ipaddress.ip_network(token, strict=False)
            except ValueError as exc:
                raise RuntimeError(
                    "TRUSTED_PROXY_IPS must contain valid IP addresses or CIDR ranges."
                ) from exc

    def validate_startup_configuration(self) -> None:
        """Fail clearly before serving traffic when configuration is unsafe or invalid."""
        self.validate_production_readiness()
        self._validate_database_url()
        self._validate_trusted_proxy_ips()
        numeric_checks = (
            ("DB_POOL_SIZE", self.db_pool_size, 1),
            ("DB_MAX_OVERFLOW", self.db_max_overflow, 0),
            ("DB_POOL_TIMEOUT", self.db_pool_timeout, 1),
            ("DB_CONNECT_TIMEOUT_SECONDS", self.db_connect_timeout_seconds, 1),
        )
        for name, value, minimum in numeric_checks:
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise RuntimeError(f"{name} must be an integer >= {minimum}.")
        if (
            isinstance(self.health_check_timeout_seconds, bool)
            or not isinstance(self.health_check_timeout_seconds, (int, float))
            or not math.isfinite(self.health_check_timeout_seconds)
            or self.health_check_timeout_seconds <= 0
        ):
            raise RuntimeError("HEALTH_CHECK_TIMEOUT_SECONDS must be a positive number.")
        if self.max_request_body_bytes < 1:
            raise RuntimeError("MAX_REQUEST_BODY_BYTES must be at least 1.")
        if self.max_request_json_depth < 1:
            raise RuntimeError("MAX_REQUEST_JSON_DEPTH must be at least 1.")
        if self.log_level and not re.match(r"^[A-Za-z]+$", self.log_level):
            raise RuntimeError("LOG_LEVEL must be a valid logging level name.")

    def validate_production_readiness(self) -> None:
        """Fail fast when unsafe defaults are used in production environments."""
        if not self.is_production:
            return
        if self.secret_key == DEFAULT_INSECURE_SECRET or _is_weak_secret(self.secret_key):
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value (>= 32 chars) in production."
            )
        if self.debug:
            raise RuntimeError("DEBUG must be false in production environments.")
        if not self.cors_origin_list:
            raise RuntimeError("CORS_ORIGINS must not be empty in production.")
        if "*" in self.cors_origin_list:
            raise RuntimeError("Wildcard CORS origins are disallowed in production.")
        for origin in self.cors_origin_list:
            parsed_origin = urlsplit(origin)
            if parsed_origin.scheme != "https" or not parsed_origin.netloc:
                raise RuntimeError("CORS_ORIGINS must use HTTPS in production.")
        self._validate_trusted_proxy_ips()
        self._validate_database_url()
        parsed_redirect = urlsplit(self.github_redirect_uri or "")
        if parsed_redirect.scheme != "https" or not parsed_redirect.netloc:
            raise RuntimeError("GITHUB_REDIRECT_URI must use HTTPS in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
