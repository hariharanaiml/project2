from app.core.config import Settings


def test_trusted_proxy_ips_invalid_rejected() -> None:
    try:
        Settings(trusted_proxy_ips="not-an-ip").validate_startup_configuration()
    except RuntimeError as exc:
        assert "TRUSTED_PROXY_IPS" in str(exc)
    else:
        raise AssertionError("invalid trusted proxy was accepted")


def test_production_requires_https_cors_and_redirect() -> None:
    strong_secret = "V9pQ!2zR#7tLm4Xq8Wb3Nc6Yh1Kj5Ds0"
    valid_db = "postgresql+psycopg://app_user:strong_db_pass@db.example.com:5432/careeros"

    try:
        Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="http://app.example.com",
            github_redirect_uri="https://app.example.com/github/callback",
            database_url=valid_db,
        ).validate_production_readiness()
    except RuntimeError as exc:
        assert "HTTPS" in str(exc)
    else:
        raise AssertionError("HTTP CORS origin was accepted in production")

    try:
        Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="https://app.example.com",
            github_redirect_uri="http://app.example.com/github/callback",
            database_url=valid_db,
        ).validate_production_readiness()
    except RuntimeError as exc:
        assert "GITHUB_REDIRECT_URI" in str(exc)
    else:
        raise AssertionError("HTTP redirect URI was accepted in production")


def test_production_rejects_empty_cors() -> None:
    strong_secret = "V9pQ!2zR#7tLm4Xq8Wb3Nc6Yh1Kj5Ds0"
    valid_db = "postgresql+psycopg://app_user:strong_db_pass@db.example.com:5432/careeros"
    try:
        Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="",
            github_redirect_uri="https://app.example.com/github/callback",
            database_url=valid_db,
        ).validate_production_readiness()
    except RuntimeError as exc:
        assert "CORS_ORIGINS" in str(exc)
    else:
        raise AssertionError("empty CORS origins were accepted in production")
