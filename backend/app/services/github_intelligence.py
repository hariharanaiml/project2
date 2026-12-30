"""GitHub Project Intelligence Service (Phase 4C).

Read-only, least-privilege repository analysis that maps detected artifacts
to *candidate* (unverified) Skill Passport records.

Security invariants:
  - Encrypted credential storage with key rotation support (never returned to callers or logged).
  - Signed CSRF `state` bound to authenticated user_id + explicit private-repo opt-in.
  - Strict SSRF host allowlist on GitHub API calls (never fetches arbitrary external URLs).
  - Never executes code, build scripts, or commands from analyzed repositories.
  - Quarantines untrusted README/repo metadata against prompt injection.
  - GitHub signals produce `candidate` evidence (`confidence <= 0.45`, `proficiency_level=None`)
    requiring explicit verification workflows before promoting Skill Passport status.
"""

import base64
import binascii
from datetime import datetime, timezone
import logging
import time
from urllib.parse import quote, urlencode, urlparse
from uuid import UUID

import httpx
import jwt
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import (
    decrypt_secret,
    encrypt_secret,
    sign_oauth_state,
    verify_oauth_state,
)
from app.core.rate_limit import enforce_ai_rate_limit
from app.models.career import Skill
from app.models.project import GitHubConnection, ProjectAnalysis
from app.schemas.github import (
    DetectedSkillCandidatePublic,
    GitHubAnalyzeRequest,
    GitHubAuthorizeResponse,
    GitHubConnectionPublic,
    GitHubRepoListResponse,
    GitHubRepoSummary,
    ProjectAnalysisPublic,
)
from app.services.ai_provider import sanitize_untrusted_text
from app.services.project_service import get_owned_project
from app.services.skill_passport import record_github_candidate_evidence

logger = logging.getLogger("careeros.github")

_ALLOWED_GITHUB_HOSTS = {"api.github.com", "github.com", "localhost", "127.0.0.1"}

# Classic OAuth App public connection only needs basic profile data.
_PUBLIC_CONNECTION_SCOPES = ["read:user"]

# Any of these scopes grant repository write access or broad private access.
# CareerOS never requests or stores tokens with these scopes.
_BROAD_REPO_SCOPES = frozenset(
    {
        "repo",
        "public_repo",
        "delete_repo",
        "repo:status",
        "repo_deployment",
        "repo:invite",
        "security_events",
        "admin:repo_hook",
        "write:repo_hook",
        "read:repo_hook",
    }
)

_MAX_INSTALLATION_PAGES = 5
_MAX_REPOSITORY_PAGES = 5

# Deterministic technology & skill slug detection rules
_TECH_PATTERNS: list[tuple[str, str, tuple[str, ...]]] = [
    ("Python", "python", (".py", "requirements.txt", "pyproject.toml", "pipfile", "pytest")),
    ("FastAPI", "rest-apis", ("fastapi", "uvicorn", "starlette")),
    ("TypeScript", "typescript", (".ts", ".tsx", "tsconfig.json", "typescript")),
    ("React", "react", ("react", "vite.config", "next.config")),
    ("HTML & CSS", "html-css", ("tailwind", ".css", "index.html")),
    ("PostgreSQL / SQL", "sql-databases", ("psycopg", "sqlalchemy", "alembic", "postgres", ".sql")),
    ("Authentication / JWT", "auth-security", ("pyjwt", "argon2", "passlib", "oauth", "jwt")),
    ("Pytest / Vitest", "testing-qa", ("pytest", "vitest", "jest", "tests/", "__tests__")),
    ("Docker", "docker-containers", ("dockerfile", "docker-compose.yml", "compose.yaml")),
    ("GitHub Actions CI", "cicd-devops", (".github/workflows/", "ci.yml", "deploy.yml")),
    ("Pandas / NumPy", "pandas-numpy", ("pandas", "numpy")),
    ("Apache Spark", "apache-spark", ("pyspark", "spark")),
    ("Scikit-Learn / ML", "machine-learning", ("scikit-learn", "sklearn")),
    ("PyTorch / TensorFlow", "deep-learning", ("torch", "pytorch", "tensorflow")),
    ("Terraform / IaC", "terraform-iac", (".tf", "terraform")),
    ("Kubernetes", "kubernetes", ("k8s/", "kubernetes", "helm")),
]


def _validate_github_base_url(base_url: str) -> str:
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("https", "http") or host not in _ALLOWED_GITHUB_HOSTS:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Configured GitHub endpoint failed host safety check",
        )
    if host not in ("localhost", "127.0.0.1") and parsed.scheme != "https":
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Remote GitHub endpoints must use HTTPS",
        )
    return base_url.rstrip("/")


def _github_headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "CareerOS-AI-Inspector/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _safe_int(value: object, default: int = 0) -> int:
    try:
        return int(value) if value is not None and not isinstance(value, bool) else default
    except (TypeError, ValueError):
        return default


def _github_get_json(
    path_or_url: str, token: str | None = None, params: dict | None = None
) -> dict | list:
    settings = get_settings()
    base = _validate_github_base_url(settings.github_api_base_url)
    url = f"{base}/{path_or_url.lstrip('/')}"
    parsed = urlparse(url)
    if (parsed.hostname or "").lower() not in _ALLOWED_GITHUB_HOSTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Disallowed GitHub API target")

    try:
        with httpx.Client(timeout=settings.github_request_timeout_seconds) as client:
            resp = client.get(url, headers=_github_headers(token), params=params)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Timed out communicating with GitHub API",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach GitHub API",
        ) from exc

    if resp.status_code == 401:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="GitHub authorization token is expired or revoked. Please reconnect GitHub.",
        )
    retry_after = resp.headers.get("Retry-After")
    rate_limit_headers = {"Retry-After": retry_after} if retry_after else None
    if resp.status_code == 429 or (
        resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0"
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="GitHub API rate limit exceeded. Please try again later.",
            headers=rate_limit_headers,
        )
    if resp.status_code == 403:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="GitHub API access denied due to insufficient permissions or API restrictions",
        )
    if resp.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found or inaccessible with current permissions",
        )
    if resp.status_code == 409:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="GitHub repository resource is empty or temporarily unavailable",
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub API returned unexpected error ({resp.status_code})",
        )
    try:
        return resp.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub API returned malformed JSON response",
        ) from exc


def _exchange_oauth_code(
    code: str,
    *,
    client_id: str | None = None,
    client_secret: str | None = None,
) -> dict:
    settings = get_settings()
    resolved_client_id = client_id or settings.github_client_id
    resolved_client_secret = client_secret or settings.github_client_secret
    if not resolved_client_id or not resolved_client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Required GitHub OAuth credentials are not configured on the server.",
        )
    token_url = _validate_github_base_url(settings.github_oauth_token_url)
    try:
        with httpx.Client(timeout=settings.github_request_timeout_seconds) as client:
            resp = client.post(
                token_url,
                headers={"Accept": "application/json"},
                data={
                    "client_id": resolved_client_id,
                    "client_secret": resolved_client_secret,
                    "code": code,
                    "redirect_uri": settings.github_redirect_uri,
                },
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Timed out exchanging GitHub authorization code",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach GitHub OAuth service",
        ) from exc

    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="GitHub OAuth rate limit exceeded. Please try again later.",
            headers={"Retry-After": retry_after} if retry_after else None,
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to exchange GitHub authorization code ({resp.status_code})",
        )

    try:
        data = resp.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub OAuth returned malformed JSON response",
        ) from exc

    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unexpected response structure returned by GitHub OAuth",
        )

    if "access_token" not in data or not isinstance(data["access_token"], str) or not data["access_token"]:
        err_desc = data.get("error_description") or data.get("error") or "OAuth exchange rejected"
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err_desc)[:300])
    return data


def _github_app_configured(settings) -> bool:
    return bool(
        settings.github_app_id
        and settings.github_app_private_key
        and settings.github_app_client_id
        and settings.github_app_client_secret
    )


def _github_app_setup_instructions() -> str:
    return (
        "Private repository analysis requires a GitHub App with Metadata=Read-only and "
        "Contents=Read-only repository permissions. Configure GITHUB_APP_ID, "
        "GITHUB_APP_PRIVATE_KEY, GITHUB_APP_CLIENT_ID, GITHUB_APP_CLIENT_SECRET, and "
        "GITHUB_APP_SLUG. Public repository analysis does not require GitHub authorization."
    )


def _parse_granted_scopes(raw_scope: object) -> list[str]:
    return [s.strip() for s in str(raw_scope or "").replace(",", " ").split() if s.strip()]


def _has_broad_repo_scopes(scopes: list[str] | None) -> bool:
    return any(str(scope) in _BROAD_REPO_SCOPES for scope in (scopes or []))


def _build_github_app_jwt(settings) -> str:
    """Create a short-lived RS256 JWT that identifies this GitHub App only."""
    if not settings.github_app_id or not settings.github_app_private_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App credentials are not configured on the server.",
        )
    private_key = settings.github_app_private_key.replace("\\n", "\n").strip()
    now = int(time.time())
    try:
        return jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": str(settings.github_app_id)},
            private_key,
            algorithm="RS256",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App private key is invalid or not configured correctly.",
        ) from None


def _create_installation_token(installation_id: int) -> str:
    """Create a short-lived, read-only installation token in memory (never persisted or logged)."""
    settings = get_settings()
    if not _github_app_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_github_app_setup_instructions(),
        )
    app_jwt = _build_github_app_jwt(settings)
    base = _validate_github_base_url(settings.github_api_base_url)
    url = f"{base}/app/installations/{installation_id}/access_tokens"
    parsed = urlparse(url)
    if (parsed.hostname or "").lower() not in _ALLOWED_GITHUB_HOSTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Disallowed GitHub API target")

    try:
        with httpx.Client(timeout=settings.github_request_timeout_seconds) as client:
            resp = client.post(url, headers=_github_headers(app_jwt))
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Timed out requesting GitHub App installation access",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach GitHub API",
        ) from exc

    if resp.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub App credentials were rejected or lack installation access",
        )
    if resp.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="GitHub App installation not found",
        )
    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="GitHub API rate limit exceeded. Please try again later.",
            headers={"Retry-After": retry_after} if retry_after else None,
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub App token request returned unexpected error ({resp.status_code})",
        )
    try:
        data = resp.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub App token response was not valid JSON",
        ) from exc
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unexpected response structure from GitHub App token request",
        )
    token = data.get("token")
    if not isinstance(token, str) or not token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub App token response did not include an access token",
        )
    permissions = data.get("permissions")
    if isinstance(permissions, dict):
        excessive = [
            name
            for name, level in permissions.items()
            if not (isinstance(level, str) and level.lower() == "read")
        ]
        if excessive:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "GitHub App installation has permissions beyond read-only. "
                    "Configure Metadata and Contents as read-only."
                ),
            )
    return token


def _invalidate_github_connection(db: Session, conn: GitHubConnection) -> None:
    """Clear stored credentials after GitHub reports an expired or revoked authorization."""
    conn.is_active = False
    conn.encrypted_access_token = "[REVOKED]"
    conn.scopes = []
    conn.include_private_repos = False
    conn.revoked_at = datetime.now(timezone.utc)
    db.commit()


def _list_user_installations(user_token: str) -> list[dict]:
    installations: list[dict] = []
    for page in range(1, _MAX_INSTALLATION_PAGES + 1):
        data = _github_get_json(
            "/user/installations",
            user_token,
            params={"per_page": 100, "page": page},
        )
        if not isinstance(data, dict) or not isinstance(data.get("installations"), list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid GitHub installations response",
            )
        items = data["installations"]
        for item in items:
            if isinstance(item, dict):
                raw_id = item.get("id")
                if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id > 0:
                    installations.append(item)
        if len(items) < 100:
            break
    return installations


def _list_installation_repositories(user_token: str, installation_id: int) -> list[dict]:
    repositories: list[dict] = []
    for page in range(1, _MAX_REPOSITORY_PAGES + 1):
        data = _github_get_json(
            f"/user/installations/{installation_id}/repositories",
            user_token,
            params={"per_page": 100, "page": page},
        )
        if not isinstance(data, dict) or not isinstance(data.get("repositories"), list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid GitHub installation repository response",
            )
        items = data["repositories"]
        repositories.extend(item for item in items if isinstance(item, dict))
        if len(items) < 100:
            break
    return repositories


def _repo_summary_from_payload(r: dict) -> GitHubRepoSummary:
    is_priv = bool(r.get("private", False))
    desc = r.get("description")
    lang = r.get("language")
    updated = r.get("updated_at")
    return GitHubRepoSummary(
        full_name=str(r.get("full_name") or ""),
        name=str(r.get("name") or ""),
        html_url=str(r.get("html_url") or ""),
        description=desc if isinstance(desc, str) else None,
        private=is_priv,
        default_branch=str(r.get("default_branch") or "main"),
        language=lang if isinstance(lang, str) else None,
        stargazers_count=_safe_int(r.get("stargazers_count")),
        forks_count=_safe_int(r.get("forks_count")),
        updated_at=updated if isinstance(updated, str) else None,
    )


def _fetch_private_repository_metadata(
    db: Session,
    conn: GitHubConnection | None,
    *,
    owner: str,
    repo_name: str,
    target_full_name: str,
    metadata_known_private: bool,
) -> tuple[dict, str]:
    """Resolve private repository access only through a read-only GitHub App installation."""
    settings = get_settings()
    if conn is None or not conn.include_private_repos:
        if metadata_known_private:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Private repository analysis requires explicit GitHub App authorization.",
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found or not accessible with public read-only access.",
        )
    if _has_broad_repo_scopes(conn.scopes):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This GitHub connection uses broad repository scopes. Disconnect and reconnect "
                "with the read-only GitHub App."
            ),
        )
    if not _github_app_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_github_app_setup_instructions(),
        )

    target_lower = target_full_name.lower()
    try:
        user_token = decrypt_secret(conn.encrypted_access_token)
        installations = _list_user_installations(user_token)
        chosen_installation_id: int | None = None
        for installation in installations:
            installation_id = installation.get("id")
            if not isinstance(installation_id, int) or isinstance(installation_id, bool) or installation_id <= 0:
                continue
            repos = _list_installation_repositories(user_token, installation_id)
            if any(
                str(repo.get("full_name") or "").lower() == target_lower for repo in repos
            ):
                chosen_installation_id = installation_id
                break
        if chosen_installation_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Connected GitHub App installation does not grant access to this repository.",
            )
        installation_token = _create_installation_token(chosen_installation_id)
        repo_meta = _github_get_json(f"/repos/{owner}/{repo_name}", installation_token)
        if not isinstance(repo_meta, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid repository metadata",
            )
        resolved_name = str(repo_meta.get("full_name") or target_full_name)
        if resolved_name.lower() != target_lower:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Repository metadata does not match the authorized repository.",
            )
        return repo_meta, installation_token
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            _invalidate_github_connection(db, conn)
        raise


def build_github_authorize_url(
    *,
    user_id: UUID,
    include_private_repos: bool = False,
) -> GitHubAuthorizeResponse:
    settings = get_settings()
    if include_private_repos:
        # GitHub App user authorization does not use OAuth scopes. Repository access is
        # controlled by the app installation and its read-only permissions.
        if not _github_app_configured(settings):
            return GitHubAuthorizeResponse(
                configured=False,
                requested_scopes=[],
                include_private_repos=True,
                setup_instructions=_github_app_setup_instructions(),
            )
        state = sign_oauth_state(user_id=user_id, include_private_repos=True)
        query = urlencode(
            {
                "client_id": settings.github_app_client_id,
                "redirect_uri": settings.github_redirect_uri,
                "state": state,
                "allow_signup": "false",
            }
        )
        auth_base = _validate_github_base_url(settings.github_oauth_authorize_url)
        installation_url = None
        if settings.github_app_slug:
            installation_url = f"https://github.com/apps/{quote(settings.github_app_slug, safe='')}/installations/new"
        return GitHubAuthorizeResponse(
            configured=True,
            authorization_url=f"{auth_base}?{query}",
            state=state,
            requested_scopes=[],
            include_private_repos=True,
            installation_url=installation_url,
        )

    # Optional public account connection: no repository scopes are requested.
    scopes = list(_PUBLIC_CONNECTION_SCOPES)
    if not settings.github_client_id:
        return GitHubAuthorizeResponse(
            configured=False,
            requested_scopes=scopes,
            include_private_repos=False,
            setup_instructions=(
                "Public repository analysis works without GitHub authorization. Optional account "
                "connection needs GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, and GITHUB_REDIRECT_URI."
            ),
        )

    state = sign_oauth_state(user_id=user_id, include_private_repos=False)
    query = urlencode(
        {
            "client_id": settings.github_client_id,
            "redirect_uri": settings.github_redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
            "allow_signup": "false",
        }
    )
    auth_base = _validate_github_base_url(settings.github_oauth_authorize_url)
    return GitHubAuthorizeResponse(
        configured=True,
        authorization_url=f"{auth_base}?{query}",
        state=state,
        requested_scopes=scopes,
        include_private_repos=False,
    )


def complete_github_oauth_callback(
    db: Session,
    *,
    user_id: UUID,
    code: str,
    state: str,
) -> GitHubConnectionPublic:
    try:
        state_payload = verify_oauth_state(state, expected_user_id=user_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    settings = get_settings()
    include_private = bool(state_payload.get("priv", False))
    if include_private:
        if not _github_app_configured(settings):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=_github_app_setup_instructions(),
            )
        token_data = _exchange_oauth_code(
            code,
            client_id=settings.github_app_client_id,
            client_secret=settings.github_app_client_secret,
        )
    else:
        if not settings.github_client_id or not settings.github_client_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Optional GitHub account connection is not configured "
                    "(set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET)."
                ),
            )
        token_data = _exchange_oauth_code(code)

    access_token = str(token_data["access_token"])
    granted_scopes = _parse_granted_scopes(token_data.get("scope"))
    if _has_broad_repo_scopes(granted_scopes):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "GitHub returned broad repository scopes that CareerOS does not request. "
                "Remove CareerOS access in GitHub settings and connect again."
            ),
        )

    gh_user = _github_get_json("/user", access_token)
    if not isinstance(gh_user, dict) or "id" not in gh_user or "login" not in gh_user:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invalid user identity returned by GitHub",
        )

    encrypted = encrypt_secret(access_token)
    now = datetime.now(timezone.utc)

    conn = db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
    if conn is None:
        conn = GitHubConnection(
            user_id=user_id,
            github_user_id=str(gh_user["id"]),
            github_username=str(gh_user["login"]),
            encrypted_access_token=encrypted,
            scopes=granted_scopes,
            include_private_repos=include_private,
            is_active=True,
            connected_at=now,
            revoked_at=None,
        )
        db.add(conn)
    else:
        conn.github_user_id = str(gh_user["id"])
        conn.github_username=str(gh_user["login"])
        conn.encrypted_access_token = encrypted
        conn.scopes = granted_scopes
        conn.include_private_repos = include_private
        conn.is_active = True
        conn.connected_at = now
        conn.revoked_at = None

    db.commit()
    db.refresh(conn)
    logger.info("Connected GitHub account user_id=%s github_user=%s", user_id, conn.github_username)
    return GitHubConnectionPublic.model_validate(conn)


def get_active_github_connection(db: Session, user_id: UUID) -> GitHubConnection | None:
    return db.scalar(
        select(GitHubConnection).where(
            GitHubConnection.user_id == user_id,
            GitHubConnection.is_active.is_(True),
        )
    )


def disconnect_github_connection(db: Session, user_id: UUID) -> GitHubConnectionPublic | None:
    conn = db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
    if conn is None:
        return None
    conn.is_active = False
    conn.encrypted_access_token = "[REVOKED]"
    conn.scopes = []
    conn.include_private_repos = False
    conn.revoked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conn)
    logger.info("Revoked GitHub connection user_id=%s", user_id)
    return GitHubConnectionPublic.model_validate(conn)


def list_accessible_repositories(
    db: Session,
    *,
    user_id: UUID,
    page: int = 1,
    per_page: int = 20,
) -> GitHubRepoListResponse:
    conn = get_active_github_connection(db, user_id)
    if conn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active GitHub connection found. Connect GitHub first.",
        )
    if _has_broad_repo_scopes(conn.scopes):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This GitHub connection uses broad repository scopes. Disconnect and reconnect "
                "with least-privilege GitHub access."
            ),
        )

    if conn.include_private_repos:
        settings = get_settings()
        if not _github_app_configured(settings):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=_github_app_setup_instructions(),
            )
        try:
            user_token = decrypt_secret(conn.encrypted_access_token)
            installations = _list_user_installations(user_token)
            collected: list[dict] = []
            seen: set[str] = set()
            for installation in installations:
                installation_id = installation.get("id")
                if (
                    not isinstance(installation_id, int)
                    or isinstance(installation_id, bool)
                    or installation_id <= 0
                ):
                    continue
                for repo in _list_installation_repositories(user_token, installation_id):
                    full_name = str(repo.get("full_name") or "")
                    key = full_name.lower()
                    if full_name and key not in seen:
                        seen.add(key)
                        collected.append(repo)
        except HTTPException as exc:
            if exc.status_code == status.HTTP_401_UNAUTHORIZED:
                _invalidate_github_connection(db, conn)
            raise
        start = (page - 1) * per_page
        page_items = collected[start : start + per_page]
    else:
        # Public repository listing uses unauthenticated GitHub API access.
        raw_repos = _github_get_json(
            f"/users/{quote(conn.github_username, safe='')}/repos",
            None,
            params={"page": page, "per_page": per_page, "sort": "updated"},
        )
        if not isinstance(raw_repos, list):
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid repository list response")
        page_items = raw_repos

    repos: list[GitHubRepoSummary] = []
    for r in page_items:
        if not isinstance(r, dict):
            continue
        is_priv = bool(r.get("private", False))
        if is_priv and not conn.include_private_repos:
            continue
        repos.append(_repo_summary_from_payload(r))
    return GitHubRepoListResponse(page=page, per_page=per_page, repositories=repos)


def _evaluate_readme(readme_text: str) -> dict:
    lower = readme_text.lower()
    has_setup = any(k in lower for k in ("install", "setup", "getting started", "quickstart", "docker compose"))
    has_arch = any(k in lower for k in ("architecture", "schema", "design", "endpoints", "api"))
    has_tests_doc = any(k in lower for k in ("pytest", "vitest", "npm test", "testing"))
    word_count = len(readme_text.split())
    score = 0
    if word_count >= 30:
        score += 35
    if has_setup:
        score += 25
    if has_arch:
        score += 25
    if has_tests_doc:
        score += 15
    return {
        "present": bool(readme_text.strip()),
        "word_count": word_count,
        "has_setup_instructions": has_setup,
        "has_architecture_notes": has_arch,
        "has_testing_notes": has_tests_doc,
        "quality_score": min(100, score),
    }


def _to_analysis_public(row: ProjectAnalysis) -> ProjectAnalysisPublic:
    return ProjectAnalysisPublic(
        id=row.id,
        user_id=row.user_id,
        student_project_id=row.student_project_id,
        repo_full_name=row.repo_full_name,
        repo_url=row.repo_url,
        is_private=row.is_private,
        analysis_status=row.analysis_status,
        metadata_summary=row.metadata_summary or {},
        languages=row.languages or {},
        detected_technologies=list(row.detected_technologies or []),
        directory_summary=list(row.directory_summary or []),
        has_tests=row.has_tests,
        has_ci=row.has_ci,
        has_docs=row.has_docs,
        test_coverage_pct=row.test_coverage_pct,
        detected_skill_candidates=[
            DetectedSkillCandidatePublic.model_validate(item)
            for item in (row.detected_skill_candidates or [])
        ],
        untrusted_warnings=list(row.untrusted_warnings or []),
        analyzed_at=row.analyzed_at,
    )


def analyze_github_repository(
    db: Session,
    *,
    user_id: UUID,
    payload: GitHubAnalyzeRequest,
) -> ProjectAnalysisPublic:
    """Safely inspect a connected GitHub repository read-only and emit candidate skill evidence."""
    enforce_ai_rate_limit("github_analyze", user_id=user_id, db=db)

    if payload.student_project_id is not None:
        get_owned_project(db, payload.student_project_id, user_id)

    owner, repo_name = payload.repo_full_name.split("/", 1)
    conn = get_active_github_connection(db, user_id)

    # Public repositories are analyzed with unauthenticated read-only GET requests.
    token: str | None = None
    used_private_authorization = False
    try:
        repo_meta = _github_get_json(f"/repos/{owner}/{repo_name}", None)
    except HTTPException as exc:
        if exc.status_code != status.HTTP_404_NOT_FOUND:
            raise
        repo_meta = None

    if repo_meta is None:
        repo_meta, token = _fetch_private_repository_metadata(
            db,
            conn,
            owner=owner,
            repo_name=repo_name,
            target_full_name=payload.repo_full_name,
            metadata_known_private=False,
        )
        used_private_authorization = True
    elif isinstance(repo_meta, dict) and bool(repo_meta.get("private", False)):
        repo_meta, token = _fetch_private_repository_metadata(
            db,
            conn,
            owner=owner,
            repo_name=repo_name,
            target_full_name=payload.repo_full_name,
            metadata_known_private=True,
        )
        used_private_authorization = True

    if not isinstance(repo_meta, dict):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid repository metadata")

    is_private = bool(repo_meta.get("private", False))
    if is_private and not used_private_authorization:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Private repository analysis requires GitHub App authorization.",
        )

    default_branch = str(repo_meta.get("default_branch") or "main")

    # Languages (non-fatal only on 404/409 empty state)
    raw_langs = _github_get_json(f"/repos/{owner}/{repo_name}/languages", token)
    languages = (
        {
            str(k): _safe_int(v)
            for k, v in raw_langs.items()
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
        }
        if isinstance(raw_langs, dict)
        else {}
    )

    # File tree (bounded read-only; allow 404/409 on empty repo, propagate transport/auth/rate failures)
    file_paths: list[str] = []
    try:
        tree_resp = _github_get_json(
            f"/repos/{owner}/{repo_name}/git/trees/{default_branch}",
            token,
            params={"recursive": "1"},
        )
        if isinstance(tree_resp, dict) and isinstance(tree_resp.get("tree"), list):
            for entry in tree_resp["tree"][:400]:
                if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"]:
                    file_paths.append(entry["path"])
    except HTTPException as exc:
        if exc.status_code not in (status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT):
            raise

    # README (optional 404 safe, strictly untrusted content sanitization; propagate transport/auth/rate failures)
    readme_text = ""
    warnings: list[str] = []
    try:
        readme_resp = _github_get_json(f"/repos/{owner}/{repo_name}/readme", token)
        if isinstance(readme_resp, dict) and isinstance(readme_resp.get("content"), str) and readme_resp["content"]:
            try:
                decoded = base64.b64decode(readme_resp["content"]).decode("utf-8", errors="replace")
                readme_text, readme_warnings = sanitize_untrusted_text(decoded, max_chars=8000)
                warnings.extend(readme_warnings)
            except (binascii.Error, ValueError):
                warnings.append("Ignored invalid base64 content in README payload.")
    except HTTPException as exc:
        if exc.status_code != status.HTTP_404_NOT_FOUND:
            raise

    # Recent commit activity (allow 404/409 empty repo, propagate transport/auth/rate failures)
    recent_commits_count = 0
    latest_commit_date: str | None = None
    try:
        commits_resp = _github_get_json(
            f"/repos/{owner}/{repo_name}/commits",
            token,
            params={"per_page": 10},
        )
        if isinstance(commits_resp, list):
            recent_commits_count = len(commits_resp)
            if commits_resp and isinstance(commits_resp[0], dict):
                commit_obj = commits_resp[0].get("commit")
                author_obj = commit_obj.get("author") if isinstance(commit_obj, dict) else None
                raw_date = author_obj.get("date") if isinstance(author_obj, dict) else None
                latest_commit_date = raw_date if isinstance(raw_date, str) else None
    except HTTPException as exc:
        if exc.status_code not in (status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT):
            raise

    raw_desc = repo_meta.get("description")
    desc_sanitized, desc_warnings = sanitize_untrusted_text(
        raw_desc if isinstance(raw_desc, str) else None,
        max_chars=500,
    )
    warnings.extend(desc_warnings)

    # Read dependency manifests safely via GitHub Contents API (no execution!)
    manifest_files = [
        p
        for p in file_paths
        if p.lower().endswith(("requirements.txt", "pyproject.toml", "package.json", "dockerfile", "docker-compose.yml"))
    ][:5]
    manifest_snippets: list[str] = []
    for mf in manifest_files:
        try:
            c_resp = _github_get_json(f"/repos/{owner}/{repo_name}/contents/{mf}", token)
            if (
                isinstance(c_resp, dict)
                and isinstance(c_resp.get("content"), str)
                and c_resp["content"]
                and _safe_int(c_resp.get("size")) <= 32768
            ):
                try:
                    raw_m = base64.b64decode(c_resp["content"]).decode("utf-8", errors="replace")
                    clean_m, m_warn = sanitize_untrusted_text(raw_m, max_chars=3000)
                    warnings.extend(m_warn)
                    manifest_snippets.append(f"{mf}\n{clean_m}")
                except (binascii.Error, ValueError):
                    warnings.append(f"Ignored invalid base64 content in manifest {mf}.")
        except HTTPException as exc:
            if exc.status_code != status.HTTP_404_NOT_FOUND:
                raise
            continue

    lower_corpus = "\n".join(
        [
            " ".join(languages.keys()).lower(),
            " ".join(file_paths).lower(),
            readme_text.lower(),
            desc_sanitized.lower(),
            "\n".join(manifest_snippets).lower(),
        ]
    )

    has_tests = any(
        "test" in p.lower() or p.lower().endswith(("_test.py", ".test.ts", ".test.tsx", ".spec.ts"))
        for p in file_paths
    )
    has_ci = any(".github/workflows/" in p.lower() or "gitlab-ci" in p.lower() for p in file_paths)
    has_docs = bool(readme_text.strip()) or any(p.lower().startswith("docs/") for p in file_paths)

    top_dirs = sorted(
        {p.split("/", 1)[0] for p in file_paths if "/" in p}
    )[:20]

    detected_techs: list[str] = []
    skill_signals: dict[str, list[str]] = {}
    for tech_label, skill_slug, needles in _TECH_PATTERNS:
        matched_needles = [n for n in needles if n in lower_corpus]
        if matched_needles:
            detected_techs.append(tech_label)
            skill_signals.setdefault(skill_slug, []).extend(
                [f"Matched {tech_label} indicator ({', '.join(matched_needles[:3])})"]
            )

    if any(k.lower() == "python" for k in languages):
        skill_signals.setdefault("python", []).append("Detected Python primary language bytes")
    if any(k.lower() in ("typescript", "javascript") for k in languages):
        skill_signals.setdefault("typescript", []).append("Detected TypeScript/JavaScript repository language")
    if file_paths:
        skill_signals.setdefault("git-version-control", []).append("Structured Git repository history")

    skills_by_slug = {s.slug: s for s in db.scalars(select(Skill)).all()}
    candidates: list[dict] = []
    candidate_skill_ids: list[UUID] = []

    for slug, sigs in skill_signals.items():
        skill = skills_by_slug.get(slug)
        if skill is None:
            continue
        conf = round(min(0.45, 0.25 + 0.06 * len(sigs) + (0.05 if has_tests else 0.0)), 2)
        candidates.append(
            {
                "skill_slug": skill.slug,
                "skill_name": skill.name,
                "confidence": conf,
                "verification_status": "candidate",
                "signals": sigs[:4],
            }
        )
        candidate_skill_ids.append(skill.id)

    readme_eval = _evaluate_readme(readme_text)
    analysis = ProjectAnalysis(
        user_id=user_id,
        student_project_id=payload.student_project_id,
        repo_full_name=str(repo_meta.get("full_name") or payload.repo_full_name),
        repo_url=str(repo_meta.get("html_url") or f"https://github.com/{payload.repo_full_name}"),
        is_private=is_private,
        analysis_status="completed",
        metadata_summary={
            "description": desc_sanitized,
            "default_branch": default_branch,
            "stargazers_count": _safe_int(repo_meta.get("stargazers_count")),
            "forks_count": _safe_int(repo_meta.get("forks_count")),
            "recent_commits_sampled": recent_commits_count,
            "latest_commit_at": latest_commit_date,
            "dependency_manifests": manifest_files,
            "readme_quality": readme_eval,
        },
        languages=languages,
        detected_technologies=sorted(set(detected_techs)),
        directory_summary=top_dirs,
        has_tests=has_tests,
        has_ci=has_ci,
        has_docs=has_docs,
        test_coverage_pct=None,  # Only reported when reliable parsed coverage reports exist
        detected_skill_candidates=candidates,
        untrusted_warnings=list(dict.fromkeys(warnings)),
        analyzed_at=datetime.now(timezone.utc),
    )
    db.add(analysis)
    db.flush()

    if candidate_skill_ids:
        record_github_candidate_evidence(
            db,
            user_id=user_id,
            skill_ids=candidate_skill_ids,
            repo_full_name=analysis.repo_full_name,
            related_project_id=payload.student_project_id,
            confidence=0.38 if has_tests else 0.3,
            signals_summary=(
                f"Candidate technologies detected in read-only scan of {analysis.repo_full_name} "
                f"({len(detected_techs)} stack signals; requires verified assessment or completed project rubric)."
            ),
        )

    from app.services.portfolio_service import sync_portfolio_if_exists

    sync_portfolio_if_exists(db, user_id=user_id)

    db.commit()
    db.refresh(analysis)
    return _to_analysis_public(analysis)


def list_github_analyses(
    db: Session,
    *,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> list[ProjectAnalysisPublic]:
    rows = list(
        db.scalars(
            select(ProjectAnalysis)
            .where(ProjectAnalysis.user_id == user_id)
            .order_by(ProjectAnalysis.analyzed_at.desc(), ProjectAnalysis.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return [_to_analysis_public(r) for r in rows]


def get_owned_analysis(
    db: Session,
    *,
    analysis_id: UUID,
    user_id: UUID,
) -> ProjectAnalysisPublic:
    row = db.scalar(select(ProjectAnalysis).where(ProjectAnalysis.id == analysis_id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository analysis not found")
    if row.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this analysis")
    return _to_analysis_public(row)
