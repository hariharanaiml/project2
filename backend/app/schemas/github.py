from datetime import datetime
import re
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

REPO_FULL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def normalize_github_repo_ref(value: str) -> str:
    """Validate and normalize either `owner/repo` or `https://github.com/owner/repo` (SSRF-safe)."""
    raw = value.strip()
    if raw.startswith("http://") or raw.startswith("https://"):
        parsed = urlparse(raw)
        if parsed.scheme != "https" or parsed.netloc.lower() not in ("github.com", "www.github.com"):
            raise ValueError("Only https://github.com/<owner>/<repo> URLs are permitted")
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) < 2:
            raise ValueError("GitHub repository URL must include owner and repository name")
        owner, repo = parts[0], parts[1].removesuffix(".git")
        candidate = f"{owner}/{repo}"
    else:
        candidate = raw.removesuffix(".git")

    if not REPO_FULL_NAME_RE.match(candidate) or ".." in candidate:
        raise ValueError("Repository must be specified as 'owner/repo' with valid characters")
    return candidate


class GitHubAuthorizeResponse(BaseModel):
    configured: bool
    authorization_url: str | None = None
    state: str | None = None
    requested_scopes: list[str] = Field(default_factory=list)
    include_private_repos: bool = False
    installation_url: str | None = None
    setup_instructions: str | None = None


class GitHubCallbackRequest(BaseModel):
    code: str = Field(min_length=4, max_length=512)
    state: str = Field(min_length=16, max_length=1024)


class GitHubConnectionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    github_user_id: str
    github_username: str
    scopes: list[str] = Field(default_factory=list)
    include_private_repos: bool
    is_active: bool
    connected_at: datetime
    revoked_at: datetime | None = None


class GitHubRepoSummary(BaseModel):
    full_name: str
    name: str
    html_url: str
    description: str | None = None
    private: bool = False
    default_branch: str = "main"
    language: str | None = None
    stargazers_count: int = 0
    forks_count: int = 0
    updated_at: str | None = None


class GitHubRepoListResponse(BaseModel):
    page: int
    per_page: int
    repositories: list[GitHubRepoSummary] = Field(default_factory=list)


class GitHubAnalyzeRequest(BaseModel):
    repo_full_name: str = Field(min_length=3, max_length=255)
    student_project_id: UUID | None = None

    @field_validator("repo_full_name")
    @classmethod
    def check_repo_ref(cls, value: str) -> str:
        return normalize_github_repo_ref(value)


class DetectedSkillCandidatePublic(BaseModel):
    skill_slug: str
    skill_name: str
    confidence: float
    verification_status: str = "candidate"
    signals: list[str] = Field(default_factory=list)


class ProjectAnalysisPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    student_project_id: UUID | None = None
    repo_full_name: str
    repo_url: str
    is_private: bool
    analysis_status: str
    metadata_summary: dict = Field(default_factory=dict)
    languages: dict = Field(default_factory=dict)
    detected_technologies: list[str] = Field(default_factory=list)
    directory_summary: list[str] = Field(default_factory=list)
    has_tests: bool
    has_ci: bool
    has_docs: bool
    test_coverage_pct: float | None = None
    detected_skill_candidates: list[DetectedSkillCandidatePublic] = Field(default_factory=list)
    untrusted_warnings: list[str] = Field(default_factory=list)
    analyzed_at: datetime
