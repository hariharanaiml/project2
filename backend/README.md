# CareerOS AI — Backend Engineering & Production Reference

## 1. Architecture Overview

CareerOS AI uses a **modular monolith** architecture built with **FastAPI**, **SQLAlchemy 2.0**, **Pydantic v2**, **Alembic**, and **PostgreSQL 16**:

- `backend/app/api/v1/` — HTTP routers, request validation, dependency injection (`auth`, `students`, `careers`, `skills`, `assessments`, `intelligence`, `roadmaps`, `projects`, `github`, `simulator`, `interviews`, `portfolios`, `health`).
- `backend/app/schemas/` — Strict Pydantic request/response contracts (redacting secrets, internal tokens, answer keys, and pre-submission rubrics).
- `backend/app/services/` — Deterministic engines and AI orchestration (`skill_intelligence`, `skill_gap`, `career_matching`, `skill_passport`, `roadmap_engine`, `roadmap_adapt`, `project_recommender`, `project_service`, `project_mentor`, `github_intelligence`, `readiness_simulator`, `interview_engine`, `portfolio_service`, `ai_provider`).
- `backend/app/models/` — Normalized SQLAlchemy 2.0 models with UUID primary keys, UTC timestamps, check constraints, unique constraints, and cascade policies.
- `backend/app/core/` — Configuration validation (`config.py`), pooled engine & session factory (`database.py`), Argon2 & JWT primitives (`security.py`), authenticated encryption & key rotation (`crypto.py`), auth dependencies (`deps.py`), sliding-window rate limiting (`rate_limit.py`), and request correlation/security headers (`observability.py`).

## 2. Database Schema & Migrations

Alembic revisions (`backend/alembic/versions/`):
1. `20241129_0001` — `users`
2. `20241129_0002` — `student_profiles`, `users.is_verified`
3. `20241129_0003` — `career_roles`, `skills`, `role_skills`, `assessments`, `assessment_questions`, `assessment_attempts`, `assessment_answers`, `student_skills`
4. `20241130_0004` — `roadmaps`, `roadmap_phases`, `roadmap_items`, `roadmap_resources`, `roadmap_adaptation_logs`
5. `20241130_0005` — `roadmap_revisions`, `roadmap_events`, idempotency & resource verification status
6. `20241206_0006` — `project_templates`, `student_projects`, `project_milestones`, `project_evidence_submissions`, `skill_evidence_records`, `github_connections`, `project_analyses`, `project_mentor_logs`
7. `20241216_0007` — `roadmap_adaptation_logs.idempotency_key`, `simulation_scenarios`, `mock_interview_sessions`, `mock_interview_questions`, `mock_interview_answers`, `career_portfolios`, `portfolio_share_links`
8. `20241219_0008` — project completion evidence partial unique index
9. `20241220_0009` — one active roadmap per user and career role unique index
10. `20241224_0010` — Skill Passport evidence idempotency key, promotion linkage constraints, nullable evidence reference
11. `20241225_0011` — `ai_runtime_cache`, `ai_runtime_rate_limits`, and their indexes

**AI Runtime Schema (Subphase 3G-N):** The runtime cache and rate-limit tables are owned by migration `20241225_0011`. The application never creates or alters database schema at startup or on first request. Run `alembic upgrade head` with a migration-capable role before deploying the matching backend image, then grant the runtime application role normal DML privileges (`SELECT`, `INSERT`, `UPDATE`, `DELETE` on tables and `USAGE`, `SELECT` on sequences). The runtime role does not need `CREATE`, `ALTER`, or `DROP`. For future migrations, configure default privileges or repeat table/sequence grants after migration. If migration `0011` is missing, AI rate limiting fails closed with HTTP `503`, while cache and single-flight operations fall back safely and log that Alembic migrations must be applied.

**Pre-Migration Backup Procedure (PostgreSQL):**
```bash
pg_dump -h localhost -p 5433 -U careeros -d careeros -Fc -f careeros_pre_migration_$(date +%Y%m%d_%H%M%S).dump
```
**Restore Procedure:**
```bash
pg_restore -h localhost -p 5433 -U careeros -d careeros --clean --if-exists careeros_pre_migration_<timestamp>.dump
```

## 3. API Endpoint Inventory (Prefix `/api/v1`)

- **Health:** `GET /health` and `GET /api/v1/health` are liveness checks (process alive, no dependency access). `GET /api/v1/health/ready` is the readiness check (bounded database probe; returns 503 with `status=degraded`, `database=unavailable` when the database cannot answer). Docker uses the readiness endpoint.
- **Auth & Profile:** `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`, `GET /students/me`, `PUT /students/me`, `GET /students/me/onboarding-status`, `POST /students/me/complete-onboarding`
- **Career & Skill Intelligence:** `GET /careers`, `GET /careers/{id}`, `GET /careers/{id}/skills`, `GET /careers/{id}/assessment`, `GET /skills`, `GET /students/me/skills`, `GET /students/me/career-matches`, `GET /students/me/career-matches/{id}/skill-gaps`
- **Skill Passport:** `GET /students/me/skill-passport`, `GET /students/me/skill-passport/skills/{skill_id}`, `POST /students/me/skill-passport/records/{record_id}/verify`, `POST /students/me/skill-passport/records/{record_id}/reject`
- **Assessments:** `GET /assessments/attempts`, `POST /assessments/{id}/attempts`, `GET /assessments/attempts/{attempt_id}`, `POST /assessments/attempts/{attempt_id}/submit`
- **Roadmaps:** `POST /roadmaps/generate`, `GET /roadmaps`, `GET /roadmaps/active`, `GET /roadmaps/{id}`, `GET /roadmaps/{id}/phases`, `PATCH /roadmaps/{id}/status`, `POST /roadmaps/{id}/archive`, `GET /roadmaps/{id}/tasks`, `POST /roadmaps/{id}/adapt`, `GET /roadmaps/{id}/history`, `PATCH /roadmap-items/{item_id}/status`, `POST /roadmap-items/{item_id}/complete`
- **Projects & AI Mentor:** `GET /projects/recommendations`, `GET /projects/templates/{id}`, `GET /projects`, `POST /projects`, `GET /projects/{id}`, `PATCH /projects/{id}/status`, `POST /projects/{id}/evidence`, `PATCH /project-milestones/{id}`, `POST /projects/{id}/mentor`, `GET /projects/{id}/mentor/history`
- **GitHub Intelligence:** `GET /github/oauth/authorize`, `POST /github/oauth/callback`, `GET /github/connection`, `DELETE /github/connection`, `GET /github/repositories`, `POST /github/analyze`, `GET /github/analyses`, `GET /github/analyses/{analysis_id}`
- **Readiness Simulator:** `POST /simulator/readiness`, `POST /simulator/compare`, `GET /simulator/scenarios`, `DELETE /simulator/scenarios/{scenario_id}`
- **Mock Interviews:** `POST /interviews/sessions`, `GET /interviews/sessions`, `GET /interviews/sessions/{id}`, `POST /interviews/sessions/{id}/submit`
- **Evidence Portfolio:** `GET /portfolio`, `PUT /portfolio`, `POST /portfolio/sync`, `GET /portfolio/share-links`, `POST /portfolio/share-links`, `DELETE /portfolio/share-links/{link_id}`, `GET /public/portfolios/{share_token}`

## 4. Core Methodology & Security Guide

- **Authentication & Authorization:** Argon2id hashing (`argon2-cffi`), HS256 JWT tokens with issuer/exp validation, and explicit per-resource ownership checks (`403 Forbidden` on cross-user access).
- **Skill Passport:** Tracks `assessment_verified`, `project_verified`, `self_reported`, `github_candidate`, and `unverified` records in `skill_evidence_records`. Missing skills remain `None` / `unknown` and are never coerced to zero.
- **GitHub Project Intelligence:** Read-only least-privilege access. Public repositories use unauthenticated GitHub API GET requests and need no OAuth authorization. An optional classic OAuth App requests only `read:user` (no repository scopes) for public account connection. Private repositories require a GitHub App with Metadata=Read-only and Contents=Read-only; access is verified server-side through the current user's accessible installations. Read-only GET requests are used for repository analysis; the only POST is the short-lived installation token request. `MultiFernet` token encryption supports key rotation (`ENCRYPTION_KEY` + `ENCRYPTION_PREVIOUS_KEY`), SSRF host allowlist, untrusted README sanitization, zero code execution, and candidate-only emission (`confidence <= 0.45`, `proficiency_level = None`).
- **GitHub Access Model (Least Privilege):**
  - **Public repositories:** `POST /github/analyze` fetches public repository metadata, tree, README, commits, and manifests with unauthenticated GET requests. No connection or authorization is required. Rate limits return `429` with `Retry-After` when available.
  - **Optional public account connection:** `GET /github/oauth/authorize?include_private_repos=false` uses the classic OAuth App with scope `read:user` only. `GET /github/repositories` lists public repositories via `GET /users/{login}/repos` without a token. Broad repository scopes returned by GitHub are rejected (`400`) and never stored. Legacy connections with broad scopes (`repo`, `public_repo`, and related write scopes) are rejected for repository endpoints until the student disconnects and reconnects.
  - **Private repositories:** `GET /github/oauth/authorize?include_private_repos=true` uses GitHub App user authorization with no OAuth scope parameters. Private repository access requires server-side validation: the user's token must list an installation containing the repository, and analysis uses a short-lived installation token with read-only permissions. The server rejects installation tokens that report any permission above `read`. If the GitHub App is not configured, the endpoint returns `configured=false` and setup instructions; private analysis stays unavailable. Frontend-supplied owner, visibility, or installation IDs are never trusted.
  - **Required external GitHub App setup (not active until completed):** Create a GitHub App, set Repository permissions `Metadata: Read-only` and `Contents: Read-only` (no write permissions), set the callback URL to `GITHUB_REDIRECT_URI`, install it only on selected repositories, and configure `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, and optional `GITHUB_APP_SLUG`. Configure the same callback URL for the optional classic OAuth App if public account connection is wanted. No credentials belong in tracked files.
  - **Token lifecycle:** User access tokens are encrypted at rest with `MultiFernet` in `github_connections` and never returned by APIs or logged. Installation tokens and app JWTs are created in memory and never stored. `DELETE /github/connection` marks the connection revoked and wipes the encrypted token. HTTP `401` from GitHub marks the connection inactive, wipes the token, and requires reconnect. Callback authorization codes, client secrets, and tokens are redacted from logs/exceptions.
  - **Read-only guarantee:** Repository analysis uses GET only. The sole POST to `api.github.com` is `/app/installations/{id}/access_tokens` to obtain a short-lived installation token. No repository write endpoint is called.
- **AI Provider Abstraction:** Unified `app/services/ai_provider.py` enforces timeouts, bounded retries, `max_tokens`, XML quarantine tags (`<untrusted_data>`), Pydantic schema validation, latency/token metadata logging, and automatic deterministic fallback. LLM outputs never determine numeric readiness, match, gap, proficiency, or rubric scores.
- **Self-Adaptive Roadmaps:** Deterministically adapts pending tasks after assessment results, verified project evidence, Skill Passport promotion, schedule updates, career role switches, or mock interview weaknesses—strictly preserving `completed` and `skipped` tasks and supporting idempotency keys.
- **Readiness Simulator:** Operates on immutable copies of `StudentSkillSnapshot` without mutating student records, explicitly stating that readiness indicates rubric alignment and **not** employment probability.
- **Mock Interview Engine:** Hides `expected_key_points` prior to evaluation, blocks duplicate submissions (`409`), scores deterministically across 6 rubric criteria (`technical_correctness`, `conceptual_understanding`, `problem_solving`, `practical_application`, `communication_clarity`, `project_understanding`), and feeds weak competencies back into active roadmaps.
- **Career Evidence Portfolio:** Private by default (`is_public = False`), stores SHA-256 hashes of share tokens (`portfolio_share_links`), enforces expiration and instant revocation, filters sections by `visibility_settings`, and strips emails, passwords, tokens, and internal UUIDs from public views.
- **Logging Security (`observability.py`):** Request logging writes a sanitized route template for public portfolio links (`/api/v1/public/portfolios/[REDACTED]`) and never the raw `share_token`. A centralized redaction filter/formatter masks bearer/basic authorization values, GitHub tokens (`ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`, `github_pat_`), LLM keys (`sk-...`), secret query parameters, exception text, and stack info. Uvicorn access/error loggers receive the same redaction. Unhandled exceptions log only correlation ID, method, sanitized path, and error type. Reverse-proxy access logs are not configured in this repository: any external proxy or load balancer must redact the `/api/v1/public/portfolios/{share_token}` path segment before writing access logs, and container log retention should be reviewed by the operator.

## 5. Environment Variable Reference

See `backend/.env.example` for every setting:
- Required in production: `ENVIRONMENT=production`, `DEBUG=false`, `SECRET_KEY` (>= 32 random chars), `DATABASE_URL`, explicit `CORS_ORIGINS`.
- Encryption rotation: `ENCRYPTION_KEY`, `ENCRYPTION_PREVIOUS_KEY`.
- Optional AI: `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `LLM_MAX_TOKENS`.
- GitHub analysis: public repository analysis needs no GitHub variables. Optional classic OAuth App for public account connection: `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`, `GITHUB_API_BASE_URL`. Private repositories require GitHub App: `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, `GITHUB_APP_SLUG` (optional) plus `GITHUB_REDIRECT_URI` for the callback URL. See `backend/.env.example` for permission and callback requirements.
- Hardening: `RATE_LIMIT_ENABLED`, `RATE_LIMIT_WINDOW_SECONDS`, `RATE_LIMIT_AUTH_REQUESTS`, `RATE_LIMIT_AI_REQUESTS`, `RATE_LIMIT_AI_WINDOW_SECONDS`, `RATE_LIMIT_DEFAULT_REQUESTS`, `RATE_LIMIT_UNAUTHENTICATED_REQUESTS`, `RATE_LIMIT_EXPENSIVE_REQUESTS`, `RATE_LIMIT_LOCAL_MAX_KEYS`, `RATE_LIMIT_CLEANUP_INTERVAL_SECONDS`, `RATE_LIMIT_RETENTION_SECONDS`, `TRUSTED_PROXY_IPS`, `MAX_REQUEST_BODY_BYTES`, `MAX_REQUEST_JSON_DEPTH`, `LOG_LEVEL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_CONNECT_TIMEOUT_SECONDS`, `HEALTH_CHECK_TIMEOUT_SECONDS`.

## 6. Local, Docker, Testing & Troubleshooting

- **Local Run:** `cd backend && .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
- **Migrations:** `alembic upgrade head` (and `alembic downgrade -1` for safe rollback of incremental changes).
- **Docker Stack:** `docker compose up -d --build` runs PostgreSQL 16 (port `5433`) + FastAPI API (port `8000`, running `alembic upgrade head` on startup).
- **Tests:** `pytest -v` inside `backend/` runs the SQLite unit/API suite and skips PostgreSQL integration tests unless `TEST_DATABASE_URL` is set.
- **PostgreSQL Integration Tests:** Start the isolated test container with `docker compose -f docker-compose.test.yml up -d`. Then run `pytest tests/postgres -v` with `TEST_DATABASE_URL=postgresql+psycopg://careeros_test:careeros_test@localhost:55432/careeros_test`. Never point `TEST_DATABASE_URL` at the development database `careeros`, and never run `docker compose down -v`. If PostgreSQL is unavailable locally on port `5433`, start `docker compose up -d db` or update `DATABASE_URL` before running online Alembic upgrades.
