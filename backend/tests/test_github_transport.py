"""Transport-level tests for GitHub OAuth and Repository Intelligence using real httpx.MockTransport."""

import base64
import json
import logging
from typing import Callable
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.project import GitHubConnection, ProjectAnalysis, SkillEvidenceRecord
from app.models.student_skill import StudentSkill


_REAL_HTTPX_CLIENT = httpx.Client


def _install_mock_transport(
    handler: Callable[[httpx.Request], httpx.Response],
):
    """Wrap httpx.Client so real httpx request/response/status/json pipelines execute against MockTransport."""
    transport = httpx.MockTransport(handler)

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(transport=transport, **kwargs)

    return patch("app.services.github_intelligence.httpx.Client", side_effect=_factory)


def _register_and_login(
    client: TestClient,
    email: str,
    full_name: str = "GitHub Transport Student",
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


def _configure_oauth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_CLIENT_ID", "gh-client-transport-test")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "gh-secret-transport-DO-NOT-LEAK")
    get_settings.cache_clear()


def _connect_via_mock_transport(
    client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    *,
    access_token: str = "gho_transport_secret_token_ABC123",
    include_private_repos: bool = False,
) -> tuple[str, list[httpx.Request]]:
    _configure_oauth_env(monkeypatch)
    auth_res = client.get(
        f"/api/v1/github/oauth/authorize?include_private_repos={'true' if include_private_repos else 'false'}",
        headers=headers,
    )
    assert auth_res.status_code == 200
    state = auth_res.json()["state"]
    recorded_requests: list[httpx.Request] = []
    granted_scope = "read:user"

    def handler(request: httpx.Request) -> httpx.Response:
        recorded_requests.append(request)
        if request.url.host == "github.com" and request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": access_token, "scope": granted_scope})
        if request.url.host == "api.github.com" and request.url.path == "/user":
            assert request.headers.get("Authorization") == f"Bearer {access_token}"
            return httpx.Response(200, json={"id": 445566, "login": "transport-dev"})
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        cb = client.post(
            "/api/v1/github/oauth/callback",
            json={"code": "oauth-code-9876", "state": state},
            headers=headers,
        )
    assert cb.status_code == 200
    assert access_token not in json.dumps(cb.json())
    assert "gh-secret-transport-DO-NOT-LEAK" not in json.dumps(cb.json())
    return state, recorded_requests


def test_github_http_transport_success_deduplication_and_token_redaction(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify full OAuth + /repositories + /analyze path via real httpx.MockTransport without token leaks."""
    caplog.set_level(logging.INFO)
    secret_token = "gho_super_secret_transport_token_777"
    headers, user_id = _register_and_login(client, "gh_tp_success@careeros.ai")
    other_headers, _ = _register_and_login(client, "gh_tp_other@careeros.ai", "Other Student")
    _connect_via_mock_transport(client, headers, monkeypatch, access_token=secret_token)

    readme_b64 = base64.b64encode(
        b"# Service\n## Setup\nInstall dependencies.\n## Architecture\nFastAPI + PostgreSQL.\n"
    ).decode("ascii")
    req_b64 = base64.b64encode(b"fastapi==0.115.6\npytest==8.3.4\n").decode("ascii")
    seen_auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth_headers.append(request.headers.get("Authorization", ""))
        path = request.url.path
        if path == "/users/transport-dev/repos":
            return httpx.Response(
                200,
                json=[
                    {
                        "full_name": "transport-dev/api-core",
                        "name": "api-core",
                        "html_url": "https://github.com/transport-dev/api-core",
                        "description": "Production FastAPI service",
                        "private": False,
                        "default_branch": "main",
                        "language": "Python",
                        "stargazers_count": 5,
                        "forks_count": 2,
                    },
                    {
                        "full_name": "transport-dev/hidden-private",
                        "name": "hidden-private",
                        "html_url": "https://github.com/transport-dev/hidden-private",
                        "private": True,
                    },
                ],
            )
        if path == "/repos/transport-dev/api-core":
            return httpx.Response(
                200,
                json={
                    "full_name": "transport-dev/api-core",
                    "html_url": "https://github.com/transport-dev/api-core",
                    "private": False,
                    "default_branch": "main",
                    "owner": {"login": "transport-dev"},
                    "description": "FastAPI service",
                    "stargazers_count": 5,
                    "forks_count": 2,
                },
            )
        if path == "/repos/transport-dev/api-core/languages":
            return httpx.Response(200, json={"Python": 10000})
        if path == "/repos/transport-dev/api-core/git/trees/main":
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"path": "app/main.py"},
                        {"path": "tests/test_app.py"},
                        {"path": "requirements.txt"},
                    ]
                },
            )
        if path == "/repos/transport-dev/api-core/readme":
            return httpx.Response(200, json={"content": readme_b64})
        if path == "/repos/transport-dev/api-core/commits":
            return httpx.Response(200, json=[{"commit": {"author": {"date": "2026-12-10T10:00:00Z"}}}])
        if path == "/repos/transport-dev/api-core/contents/requirements.txt":
            return httpx.Response(200, json={"content": req_b64, "size": 30})
        return httpx.Response(404, json={"message": "Not Found"})

    with _install_mock_transport(handler):
        repos_res = client.get("/api/v1/github/repositories", headers=headers)
        assert repos_res.status_code == 200
        assert [r["full_name"] for r in repos_res.json()["repositories"]] == ["transport-dev/api-core"]

        ana_1 = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "transport-dev/api-core"},
            headers=headers,
        )
        ana_2 = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "https://github.com/transport-dev/api-core"},
            headers=headers,
        )

    assert ana_1.status_code == 201 and ana_2.status_code == 201
    # Public repository listing and analysis use unauthenticated GET requests.
    assert all(h == "" for h in seen_auth_headers)
    body = ana_1.json()
    assert body["has_tests"] is True
    assert body["has_docs"] is True
    assert "FastAPI" in body["detected_technologies"]
    assert all(c["verification_status"] == "candidate" for c in body["detected_skill_candidates"])

    # Repeated analysis must NOT create duplicate active candidate evidence or verify any StudentSkill
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0
    cand_rows = list(
        db_session.scalars(
            select(SkillEvidenceRecord).where(
                SkillEvidenceRecord.user_id == user_id,
                SkillEvidenceRecord.verification_status == "candidate",
            )
        ).all()
    )
    assert len(cand_rows) == len({r.skill_id for r in cand_rows})

    # Paginated analyses list and cross-user isolation
    list_res = client.get("/api/v1/github/analyses?limit=1&offset=0", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert client.get(f"/api/v1/github/analyses/{body['id']}", headers=other_headers).status_code == 403

    # Token and client secret must never appear in responses or logs
    all_output = json.dumps([repos_res.json(), body, list_res.json()]) + "\n" + caplog.text
    assert secret_token not in all_output
    assert "gh-secret-transport-DO-NOT-LEAK" not in all_output


def test_github_oauth_exchange_error_responses(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify OAuth token exchange errors (HTTP 429, 500, bad JSON, non-dict JSON, OAuth error, timeout, connect error)."""
    headers, user_id = _register_and_login(client, "gh_tp_oauth_err@careeros.ai")
    _configure_oauth_env(monkeypatch)
    state = client.get("/api/v1/github/oauth/authorize", headers=headers).json()["state"]

    cases = [
        (lambda req: httpx.Response(429, headers={"Retry-After": "45"}, json={"error": "rate_limited"}), 429, "45"),
        (lambda req: httpx.Response(500, text="upstream down"), 502, None),
        (lambda req: httpx.Response(200, content=b"{not-valid-json"), 502, None),
        (lambda req: httpx.Response(200, json=["unexpected", "list"]), 502, None),
        (lambda req: httpx.Response(200, json={"error": "bad_verification_code", "error_description": "Code expired"}), 400, None),
    ]
    for handler_fn, expected_status, expected_retry in cases:
        with _install_mock_transport(handler_fn):
            res = client.post(
                "/api/v1/github/oauth/callback",
                json={"code": "oauth-code-9999", "state": state},
                headers=headers,
            )
        assert res.status_code == expected_status
        if expected_retry:
            assert res.headers.get("Retry-After") == expected_retry
        assert "gh-secret-transport-DO-NOT-LEAK" not in res.text

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("OAuth timed out", request=req)

    with _install_mock_transport(timeout_handler):
        res_to = client.post(
            "/api/v1/github/oauth/callback",
            json={"code": "oauth-code-9999", "state": state},
            headers=headers,
        )
    assert res_to.status_code == 504

    def conn_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("DNS failure", request=req)

    with _install_mock_transport(conn_handler):
        res_conn = client.post(
            "/api/v1/github/oauth/callback",
            json={"code": "oauth-code-9999", "state": state},
            headers=headers,
        )
    assert res_conn.status_code == 502
    assert "gh-secret-transport-DO-NOT-LEAK" not in caplog.text
    assert db_session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id)) is None


@pytest.mark.parametrize(
    ("status_code", "resp_headers", "expected_status", "expected_retry"),
    [
        (401, {}, 401, None),
        (403, {}, 403, None),
        (404, {}, 404, None),
        (429, {"Retry-After": "60"}, 429, "60"),
        (403, {"X-RateLimit-Remaining": "0", "Retry-After": "120"}, 429, "120"),
    ],
)
def test_github_api_http_status_handling_401_403_404_429(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    resp_headers: dict[str, str],
    expected_status: int,
    expected_retry: str | None,
) -> None:
    """Verify HTTP 401, 403, 404, 429, and 403 X-RateLimit-Remaining=0 are handled safely."""
    secret_token = "gho_status_probe_secret_991"
    headers, user_id = _register_and_login(
        client, f"gh_tp_status_{status_code}_{expected_status}@careeros.ai"
    )
    _connect_via_mock_transport(client, headers, monkeypatch, access_token=secret_token)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers=resp_headers, json={"message": "GitHub error detail"})

    with _install_mock_transport(handler):
        repos_res = client.get("/api/v1/github/repositories", headers=headers)
        ana_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "transport-dev/missing-or-blocked"},
            headers=headers,
        )

    assert repos_res.status_code == expected_status
    assert ana_res.status_code == expected_status
    if expected_retry:
        assert repos_res.headers.get("Retry-After") == expected_retry
        assert ana_res.headers.get("Retry-After") == expected_retry
    assert secret_token not in repos_res.text
    assert secret_token not in ana_res.text

    # Failed analysis creates NO ProjectAnalysis or verified/candidate evidence rows
    assert len(db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all()) == 0
    assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) == 0
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0


def test_github_transport_timeout_connect_error_malformed_json_and_unexpected_fields(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify network timeout, connection errors, malformed JSON, and unexpected API field types."""
    secret_token = "gho_resilience_secret_888"
    headers, user_id = _register_and_login(client, "gh_tp_resilience@careeros.ai")
    _connect_via_mock_transport(client, headers, monkeypatch, access_token=secret_token)

    # 1. Timeout -> 504
    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    with _install_mock_transport(timeout_handler):
        assert client.get("/api/v1/github/repositories", headers=headers).status_code == 504
        assert (
            client.post(
                "/api/v1/github/analyze",
                json={"repo_full_name": "transport-dev/repo"},
                headers=headers,
            ).status_code
            == 504
        )

    # 2. Connection error -> 502
    def connect_error_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=req)

    with _install_mock_transport(connect_error_handler):
        assert client.get("/api/v1/github/repositories", headers=headers).status_code == 502
        assert (
            client.post(
                "/api/v1/github/analyze",
                json={"repo_full_name": "transport-dev/repo"},
                headers=headers,
            ).status_code
            == 502
        )

    # 3. Malformed JSON -> 502
    def bad_json_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>bad proxy html</html>")

    with _install_mock_transport(bad_json_handler):
        assert client.get("/api/v1/github/repositories", headers=headers).status_code == 502
        assert (
            client.post(
                "/api/v1/github/analyze",
                json={"repo_full_name": "transport-dev/repo"},
                headers=headers,
            ).status_code
            == 502
        )

    # 4. Unexpected non-list / non-dict root JSON -> 502 cleanly
    def wrong_shape_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/users/transport-dev/repos":
            return httpx.Response(200, json={"unexpected": "dict-instead-of-list"})
        return httpx.Response(200, json=["list-instead-of-dict"])

    with _install_mock_transport(wrong_shape_handler):
        assert client.get("/api/v1/github/repositories", headers=headers).status_code == 502
        assert (
            client.post(
                "/api/v1/github/analyze",
                json={"repo_full_name": "transport-dev/repo"},
                headers=headers,
            ).status_code
            == 502
        )

    # 5. Unexpected field types + invalid base64 content handled safely without 500
    def weird_fields_handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/users/transport-dev/repos":
            return httpx.Response(
                200,
                json=[
                    "skip-non-dict-item",
                    {
                        "full_name": "transport-dev/weird",
                        "name": "weird",
                        "html_url": "https://github.com/transport-dev/weird",
                        "description": {"nested": "unexpected"},
                        "stargazers_count": "not-an-int",
                        "forks_count": True,
                        "updated_at": 12345,
                    },
                ],
            )
        if p == "/repos/transport-dev/weird":
            return httpx.Response(
                200,
                json={
                    "owner": "unexpected-string",
                    "permissions": ["invalid-type"],
                    "description": ["not-a-str"],
                    "stargazers_count": "NaN",
                    "forks_count": None,
                },
            )
        if p == "/repos/transport-dev/weird/languages":
            return httpx.Response(200, json={"Python": 4200, "BadBool": True, "BadStr": "x"})
        if p.endswith("/git/trees/main"):
            return httpx.Response(200, json={"tree": ["bad-entry", {"path": None}, {"path": "main.py"}]})
        if p.endswith("/readme"):
            return httpx.Response(200, json={"content": "%%%not-valid-base64%%%"})
        if p.endswith("/commits"):
            return httpx.Response(200, json=[{"commit": "not-a-dict"}])
        return httpx.Response(404)

    with _install_mock_transport(weird_fields_handler):
        r_list = client.get("/api/v1/github/repositories", headers=headers)
        assert r_list.status_code == 200
        assert r_list.json()["repositories"][0]["stargazers_count"] == 0
        assert r_list.json()["repositories"][0]["description"] is None

        r_ana = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "transport-dev/weird"},
            headers=headers,
        )
        assert r_ana.status_code == 201
        ana = r_ana.json()
        assert ana["languages"] == {"Python": 4200}
        assert any("invalid base64" in w.lower() for w in ana["untrusted_warnings"])
        assert secret_token not in r_ana.text

    # Confirm candidate evidence never promoted to verified Skill
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0


def test_github_empty_repository_and_multiple_api_failures_preserve_passport(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify empty repos complete with 0 fabricated candidates and multi-call API failures do not corrupt state."""
    secret_token = "gho_multi_failure_secret_333"
    headers, user_id = _register_and_login(client, "gh_tp_empty_fail@careeros.ai")
    _connect_via_mock_transport(client, headers, monkeypatch, access_token=secret_token)

    # Seed pre-existing project & verified Skill Passport record via project flow? Or check pre-existing analysis + candidate record stays intact
    # 1. Empty repository responses (GitHub returns 404/409 for empty tree/readme/commits and {} for languages)
    def empty_repo_handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/repos/transport-dev/empty-repo":
            return httpx.Response(
                200,
                json={
                    "full_name": "transport-dev/empty-repo",
                    "html_url": "https://github.com/transport-dev/empty-repo",
                    "private": False,
                    "default_branch": "main",
                    "owner": {"login": "transport-dev"},
                },
            )
        if p.endswith("/languages"):
            return httpx.Response(200, json={})
        if p.endswith("/git/trees/main") or p.endswith("/commits"):
            return httpx.Response(409, json={"message": "Git Repository is empty."})
        if p.endswith("/readme"):
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(404)

    with _install_mock_transport(empty_repo_handler):
        empty_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "transport-dev/empty-repo"},
            headers=headers,
        )
    assert empty_res.status_code == 201
    empty_data = empty_res.json()
    assert empty_data["languages"] == {}
    assert empty_data["detected_technologies"] == []
    assert empty_data["detected_skill_candidates"] == []
    assert empty_data["has_tests"] is False
    assert empty_data["has_docs"] is False
    assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) == 0

    # Snapshot pre-failure baseline counts
    baseline_analyses = len(
        db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all()
    )
    baseline_evidence = len(
        db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()
    )

    # 2. Multiple API failures mid-analysis (meta + languages OK, /git/trees returns 502, /commits returns 504, /readme 429)
    # Must NOT persist a bogus empty ProjectAnalysis or corrupt Skill Passport
    def multi_fail_handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/repos/transport-dev/flaky-repo":
            return httpx.Response(
                200,
                json={
                    "full_name": "transport-dev/flaky-repo",
                    "html_url": "https://github.com/transport-dev/flaky-repo",
                    "private": False,
                    "default_branch": "main",
                    "owner": {"login": "transport-dev"},
                },
            )
        if p.endswith("/languages"):
            return httpx.Response(200, json={"Python": 5000})
        if p.endswith("/git/trees/main"):
            return httpx.Response(503, json={"message": "Service Unavailable"})
        if p.endswith("/readme"):
            return httpx.Response(429, headers={"Retry-After": "30"}, json={"message": "Rate limit"})
        if p.endswith("/commits"):
            raise httpx.ReadTimeout("commits timeout", request=req)
        return httpx.Response(500)

    with _install_mock_transport(multi_fail_handler):
        fail_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "transport-dev/flaky-repo"},
            headers=headers,
        )
    assert fail_res.status_code == 502
    assert secret_token not in fail_res.text

    # Verify mid-analysis 401 on /readme also propagates cleanly instead of writing partial analysis
    def mid_401_handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/repos/transport-dev/revoked-midway":
            return httpx.Response(
                200,
                json={
                    "full_name": "transport-dev/revoked-midway",
                    "default_branch": "main",
                    "owner": {"login": "transport-dev"},
                },
            )
        if p.endswith("/languages"):
            return httpx.Response(200, json={"Python": 5000})
        if p.endswith("/git/trees/main"):
            return httpx.Response(200, json={"tree": [{"path": "app.py"}]})
        if p.endswith("/readme"):
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(200, json=[])

    with _install_mock_transport(mid_401_handler):
        revoked_res = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "transport-dev/revoked-midway"},
            headers=headers,
        )
    assert revoked_res.status_code == 401
    assert secret_token not in revoked_res.text

    # Existing analysis count and Skill Passport records completely preserved/uncorrupted
    assert (
        len(db_session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.user_id == user_id)).all())
        == baseline_analyses
    )
    assert (
        len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all())
        == baseline_evidence
    )
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0
