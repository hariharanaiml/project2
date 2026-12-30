"""Subphase 3G-M tests: GitHub least-privilege access, OAuth scope hardening, and read-only analysis."""

import base64
import json
import logging
from functools import lru_cache
from typing import Callable
from urllib.parse import parse_qs, urlparse
from uuid import UUID
from unittest.mock import patch

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.rate_limit import reset_rate_limits
from app.models.career import Skill
from app.models.project import GitHubConnection, ProjectAnalysis, SkillEvidenceRecord
from app.models.student_skill import StudentSkill


_REAL_HTTPX_CLIENT = httpx.Client


@pytest.fixture(autouse=True)
def _clean_github_test_state():
    reset_rate_limits()
    yield
    reset_rate_limits()
    get_settings.cache_clear()


@lru_cache(maxsize=1)
def _app_private_key_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")


def _install_mock_transport(handler: Callable[[httpx.Request], httpx.Response]):
    transport = httpx.MockTransport(handler)

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(transport=transport, **kwargs)

    return patch("app.services.github_intelligence.httpx.Client", side_effect=_factory)


def _register_and_login(
    client: TestClient,
    email: str,
    full_name: str = "GitHub Security Student",
) -> tuple[dict[str, str], UUID]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, UUID(me["id"])


def _configure_classic_oauth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_CLIENT_ID", "classic-public-client")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "classic-public-secret-DO-NOT-LEAK")
    for name in (
        "GITHUB_APP_ID",
        "GITHUB_APP_PRIVATE_KEY",
        "GITHUB_APP_CLIENT_ID",
        "GITHUB_APP_CLIENT_SECRET",
        "GITHUB_APP_SLUG",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()


def _configure_github_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_APP_ID", "424242")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", _app_private_key_pem())
    monkeypatch.setenv("GITHUB_APP_CLIENT_ID", "Iv1.app-client-id")
    monkeypatch.setenv("GITHUB_APP_CLIENT_SECRET", "app-client-secret-DO-NOT-LEAK")
    monkeypatch.setenv("GITHUB_APP_SLUG", "careeros-readonly")
    get_settings.cache_clear()


def _authorize_github_app_user(
    client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    *,
    access_token: str,
    github_id: int,
    login: str,
) -> None:
    _configure_github_app(monkeypatch)
    auth_res = client.get(
        "/api/v1/github/oauth/authorize?include_private_repos=true",
        headers=headers,
    )
    assert auth_res.status_code == 200
    auth_data = auth_res.json()
    assert auth_data["configured"] is True
    assert auth_data["requested_scopes"] == []
    state = auth_data["state"]
    assert state

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "github.com" and request.url.path == "/login/oauth/access_token":
            form = parse_qs(request.content.decode("utf-8"))
            assert form["client_id"] == ["Iv1.app-client-id"]
            assert "scope" not in form
            return httpx.Response(200, json={"access_token": access_token, "scope": ""})
        if request.url.host == "api.github.com" and request.url.path == "/user":
            assert request.headers.get("Authorization") == f"Bearer {access_token}"
            return httpx.Response(200, json={"id": github_id, "login": login})
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        cb = client.post(
            "/api/v1/github/oauth/callback",
            json={"code": "app-oauth-code-4321", "state": state},
            headers=headers,
        )
    assert cb.status_code == 200
    assert access_token not in json.dumps(cb.json())


def _public_repo_handler(requests: list[httpx.Request]) -> Callable[[httpx.Request], httpx.Response]:
    readme_b64 = base64.b64encode(b"# Service\n## Setup\nInstall dependencies.\n## Architecture\nFastAPI\n").decode(
        "ascii"
    )
    req_b64 = base64.b64encode(b"fastapi==0.115.6\npytest==8.3.4\n").decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host != "api.github.com":
            return httpx.Response(404, json={"message": "Not Found"})
        assert request.method == "GET"
        assert request.headers.get("Authorization") is None
        p = request.url.path
        if p == "/repos/public-org/open-service":
            return httpx.Response(
                200,
                json={
                    "full_name": "public-org/open-service",
                    "html_url": "https://github.com/public-org/open-service",
                    "private": False,
                    "default_branch": "main",
                    "owner": {"login": "public-org"},
                    "description": "Public FastAPI service",
                    "stargazers_count": 4,
                    "forks_count": 1,
                },
            )
        if p == "/repos/public-org/open-service/languages":
            return httpx.Response(200, json={"Python": 12000})
        if p == "/repos/public-org/open-service/git/trees/main":
            return httpx.Response(
                200,
                json={"tree": [{"path": "app/main.py"}, {"path": "tests/test_app.py"}, {"path": "requirements.txt"}]},
            )
        if p == "/repos/public-org/open-service/readme":
            return httpx.Response(200, json={"content": readme_b64})
        if p == "/repos/public-org/open-service/commits":
            return httpx.Response(200, json=[{"commit": {"author": {"date": "2026-12-12T10:00:00Z"}}}])
        if p == "/repos/public-org/open-service/contents/requirements.txt":
            return httpx.Response(200, json={"content": req_b64, "size": 40})
        return httpx.Response(404, json={"message": "Not Found"})

    return handler


def test_public_repository_analysis_works_without_github_authorization(
    client: TestClient,
    db_session: Session,
) -> None:
    headers, user_id = _register_and_login(client, "gh_public_noauth@careeros.ai")
    requests: list[httpx.Request] = []

    with _install_mock_transport(_public_repo_handler(requests)):
        res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "public-org/open-service"},
            headers=headers,
        )

    assert res.status_code == 201, res.text
    body = res.json()
    assert body["is_private"] is False
    assert body["has_tests"] is True
    assert "FastAPI" in body["detected_technologies"]
    assert all(c["verification_status"] == "candidate" for c in body["detected_skill_candidates"])
    assert requests
    assert all(req.method == "GET" for req in requests)
    assert all(req.headers.get("Authorization") is None for req in requests)
    assert db_session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id)) is None
    assert len(db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all()) == 1
    assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) > 0
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0


def test_public_repository_rate_limit_is_handled_safely(
    client: TestClient,
    db_session: Session,
) -> None:
    headers, user_id = _register_and_login(client, "gh_public_ratelimit@careeros.ai")
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            403,
            headers={"X-RateLimit-Remaining": "0", "Retry-After": "60"},
            json={"message": "API rate limit exceeded"},
        )

    with _install_mock_transport(handler):
        res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "public-org/open-service"},
            headers=headers,
        )

    assert res.status_code == 429
    assert res.headers.get("Retry-After") == "60"
    assert requests and requests[0].headers.get("Authorization") is None
    assert len(db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all()) == 0
    assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) == 0


def test_authorization_requests_no_broad_repository_scopes(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, _ = _register_and_login(client, "gh_scopes@careeros.ai")

    # Unconfigured GitHub App: private flow is unavailable and requests no broad fallback.
    for name in (
        "GITHUB_APP_ID",
        "GITHUB_APP_PRIVATE_KEY",
        "GITHUB_APP_CLIENT_ID",
        "GITHUB_APP_CLIENT_SECRET",
        "GITHUB_APP_SLUG",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    private_unconfigured = client.get(
        "/api/v1/github/oauth/authorize?include_private_repos=true",
        headers=headers,
    )
    assert private_unconfigured.status_code == 200
    private_data = private_unconfigured.json()
    assert private_data["configured"] is False
    assert private_data["requested_scopes"] == []
    assert private_data["authorization_url"] is None
    assert "GitHub App" in private_data["setup_instructions"]
    assert "Metadata=Read-only" in private_data["setup_instructions"]
    assert "Contents=Read-only" in private_data["setup_instructions"]

    # Optional classic public account connection requests only read:user.
    _configure_classic_oauth(monkeypatch)
    public_res = client.get("/api/v1/github/oauth/authorize?include_private_repos=false", headers=headers)
    assert public_res.status_code == 200
    public_data = public_res.json()
    assert public_data["configured"] is True
    assert public_data["requested_scopes"] == ["read:user"]
    query = parse_qs(urlparse(public_data["authorization_url"]).query)
    assert query["scope"] == ["read:user"]
    assert "public_repo" not in public_data["authorization_url"]
    assert "repo" not in public_data["requested_scopes"]

    # Configured GitHub App uses user authorization without OAuth scope parameters.
    _configure_github_app(monkeypatch)
    app_res = client.get("/api/v1/github/oauth/authorize?include_private_repos=true", headers=headers)
    assert app_res.status_code == 200
    app_data = app_res.json()
    assert app_data["configured"] is True
    assert app_data["requested_scopes"] == []
    app_query = parse_qs(urlparse(app_data["authorization_url"]).query)
    assert app_query["client_id"] == ["Iv1.app-client-id"]
    assert "scope" not in app_query
    assert app_data["installation_url"] == "https://github.com/apps/careeros-readonly/installations/new"


def test_private_repository_requires_read_only_github_app_installation(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    headers, user_id = _register_and_login(client, "gh_private_app@careeros.ai")
    user_token = "ghu_private_user_secret_ABC123"
    installation_token = "ghs_short_lived_installation_secret_999"
    _authorize_github_app_user(
        client,
        headers,
        monkeypatch,
        access_token=user_token,
        github_id=8801,
        login="private-dev",
    )

    readme_b64 = base64.b64encode(
        b"# Private Service\n## Setup\nInstall dependencies.\n## Architecture\nFastAPI and PostgreSQL.\n"
    ).decode("ascii")
    req_b64 = base64.b64encode(b"fastapi==0.115.6\npytest==8.3.4\n").decode("ascii")
    requests: list[httpx.Request] = []
    token_post_calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        p = request.url.path
        auth = request.headers.get("Authorization", "")
        if request.method == "POST":
            assert p == "/app/installations/777/access_tokens"
            assert auth.startswith("Bearer ")
            assert user_token not in auth
            token_post_calls.append(request)
            return httpx.Response(
                200,
                json={
                    "token": installation_token,
                    "expires_at": "2026-12-25T13:00:00Z",
                    "permissions": {"metadata": "read", "contents": "read"},
                    "repository_selection": "selected",
                },
            )
        assert request.method == "GET"
        if p == "/repos/private-org/secret-app" and auth == "":
            return httpx.Response(404, json={"message": "Not Found"})
        if p == "/user/installations":
            assert auth == f"Bearer {user_token}"
            return httpx.Response(200, json={"installations": [{"id": 777, "account": {"login": "private-org"}}]})
        if p == "/user/installations/777/repositories":
            assert auth == f"Bearer {user_token}"
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "repositories": [
                        {
                            "full_name": "private-org/secret-app",
                            "name": "secret-app",
                            "html_url": "https://github.com/private-org/secret-app",
                            "private": True,
                            "default_branch": "main",
                            "owner": {"login": "private-org"},
                            "description": "Private FastAPI service",
                        }
                    ],
                },
            )
        if p == "/repos/private-org/secret-app":
            assert auth == f"Bearer {installation_token}"
            return httpx.Response(
                200,
                json={
                    "full_name": "private-org/secret-app",
                    "html_url": "https://github.com/private-org/secret-app",
                    "private": True,
                    "default_branch": "main",
                    "owner": {"login": "private-org"},
                    "description": "Private FastAPI service",
                },
            )
        if p == "/repos/private-org/secret-app/languages":
            assert auth == f"Bearer {installation_token}"
            return httpx.Response(200, json={"Python": 9000})
        if p == "/repos/private-org/secret-app/git/trees/main":
            assert auth == f"Bearer {installation_token}"
            return httpx.Response(
                200,
                json={"tree": [{"path": "app/main.py"}, {"path": "tests/test_app.py"}, {"path": "requirements.txt"}]},
            )
        if p == "/repos/private-org/secret-app/readme":
            assert auth == f"Bearer {installation_token}"
            return httpx.Response(200, json={"content": readme_b64})
        if p == "/repos/private-org/secret-app/commits":
            assert auth == f"Bearer {installation_token}"
            return httpx.Response(200, json=[{"commit": {"author": {"date": "2026-12-20T10:00:00Z"}}}])
        if p == "/repos/private-org/secret-app/contents/requirements.txt":
            assert auth == f"Bearer {installation_token}"
            return httpx.Response(200, json={"content": req_b64, "size": 40})
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        repos_res = client.get("/api/v1/github/repositories", headers=headers)
        analyze_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "private-org/secret-app"},
            headers=headers,
        )

    assert repos_res.status_code == 200, repos_res.text
    assert [r["full_name"] for r in repos_res.json()["repositories"]] == ["private-org/secret-app"]
    assert repos_res.json()["repositories"][0]["private"] is True
    assert analyze_res.status_code == 201, analyze_res.text
    body = analyze_res.json()
    assert body["is_private"] is True
    assert body["has_tests"] is True
    assert "FastAPI" in body["detected_technologies"]
    assert all(c["verification_status"] == "candidate" for c in body["detected_skill_candidates"])

    assert len(token_post_calls) >= 1
    api_methods = [(req.method, req.url.path) for req in requests if req.url.host == "api.github.com"]
    assert all(
        method == "GET" or (method == "POST" and path.endswith("/access_tokens"))
        for method, path in api_methods
    )
    assert not any(method in ("PUT", "PATCH", "DELETE") for method, _ in api_methods)

    db_session.expire_all()
    conn = db_session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
    assert conn is not None
    assert conn.is_active is True
    assert conn.include_private_repos is True
    assert conn.scopes == []
    assert conn.encrypted_access_token != user_token
    assert decrypt_secret(conn.encrypted_access_token) == user_token
    assert installation_token not in conn.encrypted_access_token

    all_output = json.dumps([repos_res.json(), body]) + "\n" + caplog.text
    for secret in (
        user_token,
        installation_token,
        "app-client-secret-DO-NOT-LEAK",
        "app-oauth-code-4321",
        "PRIVATE KEY",
    ):
        assert secret not in all_output


def test_user_cannot_access_another_users_private_repository_or_installation(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers_a, user_a = _register_and_login(client, "gh_iso_a@careeros.ai", "User A")
    headers_b, user_b = _register_and_login(client, "gh_iso_b@careeros.ai", "User B")
    _configure_github_app(monkeypatch)
    _authorize_github_app_user(
        client, headers_a, monkeypatch, access_token="ghu_user_a_secret", github_id=1001, login="user-a"
    )
    _authorize_github_app_user(
        client, headers_b, monkeypatch, access_token="ghu_user_b_secret", github_id=1002, login="user-b"
    )

    seen_auth: list[str] = []
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        auth = request.headers.get("Authorization", "")
        seen_auth.append(auth)
        seen_requests.append(request)
        if p == "/repos/b-org/b-private" and auth == "":
            return httpx.Response(404, json={"message": "Not Found"})
        if p == "/user/installations":
            if auth == "Bearer ghu_user_a_secret":
                return httpx.Response(200, json={"installations": [{"id": 111}]})
            if auth == "Bearer ghu_user_b_secret":
                return httpx.Response(200, json={"installations": [{"id": 222}]})
            return httpx.Response(401, json={"message": "Bad credentials"})
        if p == "/user/installations/111/repositories" and auth == "Bearer ghu_user_a_secret":
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "repositories": [
                        {
                            "full_name": "a-org/a-private",
                            "name": "a-private",
                            "html_url": "https://github.com/a-org/a-private",
                            "private": True,
                        }
                    ],
                },
            )
        if p == "/user/installations/222/repositories" and auth == "Bearer ghu_user_b_secret":
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "repositories": [
                        {
                            "full_name": "b-org/b-private",
                            "name": "b-private",
                            "html_url": "https://github.com/b-org/b-private",
                            "private": True,
                        }
                    ],
                },
            )
        return httpx.Response(403, json={"message": "Forbidden"})

    with _install_mock_transport(handler):
        # Frontend-supplied metadata and installation IDs cannot bypass backend authorization.
        res = client.post(
            "/api/v1/github/analyze",
            json={
                "repo_full_name": "b-org/b-private",
                "private": False,
                "installation_id": 222,
                "owner": {"login": "b-org"},
                "permissions": {"pull": True},
            },
            headers=headers_a,
        )
    assert res.status_code == 403
    assert res.json()["detail"] == "Connected GitHub App installation does not grant access to this repository."
    assert "Bearer ghu_user_b_secret" not in seen_auth
    assert not any("/app/installations/222/access_tokens" in r.url.path for r in seen_requests)
    assert db_session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_a)) is None
    assert db_session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_b)) is None
    assert db_session.scalar(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_a)) is None

    # Connection endpoint never exposes stored credentials to the owner or another user.
    conn_a = client.get("/api/v1/github/connection", headers=headers_a)
    conn_b = client.get("/api/v1/github/connection", headers=headers_b)
    assert conn_a.status_code == 200 and conn_b.status_code == 200
    combined = conn_a.text + conn_b.text
    assert "ghu_user_a_secret" not in combined
    assert "ghu_user_b_secret" not in combined


def test_github_app_with_write_permissions_is_rejected_safely(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, user_id = _register_and_login(client, "gh_app_write@careeros.ai")
    _authorize_github_app_user(
        client, headers, monkeypatch, access_token="ghu_write_check_user", github_id=2001, login="write-check"
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        p = request.url.path
        auth = request.headers.get("Authorization", "")
        if p == "/repos/org/repo-write" and auth == "":
            return httpx.Response(404, json={"message": "Not Found"})
        if p == "/user/installations":
            return httpx.Response(200, json={"installations": [{"id": 303}]})
        if p == "/user/installations/303/repositories":
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "repositories": [{"full_name": "org/repo-write", "private": True}],
                },
            )
        if p == "/app/installations/303/access_tokens" and request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "token": "ghs_should_not_be_used",
                    "permissions": {"metadata": "read", "contents": "write"},
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "org/repo-write"},
            headers=headers,
        )

    assert res.status_code == 403
    assert "read-only" in res.json()["detail"]
    assert not any(req.headers.get("Authorization") == "Bearer ghs_should_not_be_used" for req in requests)
    assert db_session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)) is None
    assert db_session.scalar(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)) is None


def test_legacy_broad_scope_connection_is_rejected_and_not_used(
    client: TestClient,
    db_session: Session,
) -> None:
    headers, user_id = _register_and_login(client, "gh_legacy_scope@careeros.ai")
    db_session.add(
        GitHubConnection(
            user_id=user_id,
            github_user_id="9999",
            github_username="legacy-dev",
            encrypted_access_token=encrypt_secret("gho_legacy_broad_token"),
            scopes=["read:user", "repo"],
            include_private_repos=True,
            is_active=True,
        )
    )
    db_session.commit()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/repos/legacy-org/legacy-private":
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        analyze_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "legacy-org/legacy-private"},
            headers=headers,
        )
        repos_res = client.get("/api/v1/github/repositories", headers=headers)

    assert analyze_res.status_code == 403
    assert "Disconnect and reconnect" in analyze_res.json()["detail"]
    assert repos_res.status_code == 403
    assert all(req.headers.get("Authorization") is None for req in requests)
    assert all("gho_legacy_broad_token" not in str(req.headers) for req in requests)


def test_expired_or_revoked_github_authorization_is_cleared_safely(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, user_id = _register_and_login(client, "gh_revoked@careeros.ai")
    _authorize_github_app_user(
        client, headers, monkeypatch, access_token="ghu_revoked_user_token", github_id=3001, login="revoked-dev"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user/installations":
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        repos_res = client.get("/api/v1/github/repositories", headers=headers)
    assert repos_res.status_code == 401
    assert "expired or revoked" in repos_res.json()["detail"]

    db_session.expire_all()
    conn = db_session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
    assert conn is not None
    assert conn.is_active is False
    assert conn.encrypted_access_token == "[REVOKED]"
    assert conn.scopes == []
    assert conn.include_private_repos is False
    assert conn.revoked_at is not None

    # After revocation, private access fails safely without any stored credential use.
    with _install_mock_transport(handler):
        analyze_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "private-org/secret-app"},
            headers=headers,
        )
    assert analyze_res.status_code == 404
    assert "ghu_revoked_user_token" not in analyze_res.text


def test_github_api_failure_does_not_create_invalid_or_duplicate_passport_evidence(
    client: TestClient,
    db_session: Session,
) -> None:
    headers, user_id = _register_and_login(client, "gh_failure_passport@careeros.ai")
    good_requests: list[httpx.Request] = []

    with _install_mock_transport(_public_repo_handler(good_requests)):
        first = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "public-org/open-service"},
            headers=headers,
        )
    assert first.status_code == 201

    analyses_after_first = len(
        db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all()
    )
    evidence_after_first = list(
        db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()
    )
    assert analyses_after_first == 1
    assert len(evidence_after_first) >= 1
    evidence_keys_after_first = {r.evidence_idempotency_key for r in evidence_after_first}

    def fail_handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == "/repos/public-org/flaky-service":
            return httpx.Response(
                200,
                json={
                    "full_name": "public-org/flaky-service",
                    "html_url": "https://github.com/public-org/flaky-service",
                    "private": False,
                    "default_branch": "main",
                    "owner": {"login": "public-org"},
                },
            )
        return httpx.Response(503, json={"message": "Service Unavailable"})

    with _install_mock_transport(fail_handler):
        failed = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "public-org/flaky-service"},
            headers=headers,
        )
    assert failed.status_code == 502
    assert len(db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all()) == 1
    assert {
        r.evidence_idempotency_key
        for r in db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()
    } == evidence_keys_after_first

    # Repeating the same successful analysis must not duplicate candidate evidence.
    with _install_mock_transport(_public_repo_handler(good_requests)):
        repeated = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "public-org/open-service"},
            headers=headers,
        )
    assert repeated.status_code == 201
    evidence_after_repeat = list(
        db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()
    )
    assert {r.evidence_idempotency_key for r in evidence_after_repeat} == evidence_keys_after_first
    assert len(evidence_after_repeat) == len(evidence_after_first)
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0
    # Sanity: seeded skills exist but remain unverified/unmodified.
    assert db_session.scalar(select(Skill).where(Skill.slug == "python")) is not None
