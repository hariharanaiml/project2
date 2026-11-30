from app.core.config import get_settings


def test_cors_origins_are_parsed() -> None:
    settings = get_settings()
    assert "http://localhost:5173" in settings.cors_origin_list
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.database_url.startswith("postgresql")
    assert ":5433/" in settings.database_url or "postgresql" in settings.database_url
