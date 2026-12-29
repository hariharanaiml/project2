# CareerOS AI — Production Deployment Runbook

This runbook describes how to deploy CareerOS AI to production safely. It is documentation only. It does not deploy anything, run migrations, or change containers.

The application is a FastAPI backend (`backend/`) plus a React/Vite frontend (`frontend/`). The backend uses PostgreSQL 16, SQLAlchemy 2.0, Alembic, JWT, Argon2, and an optional OpenAI-compatible LLM provider.

## 1. Repository and infrastructure overview

| Item | Value |
|---|---|
| Backend image | `python:3.13-slim` (see `backend/Dockerfile`) |
| Database | PostgreSQL 16 (`postgres:16-alpine`) |
| Backend port | 8000 |
| Database port (compose) | 5433 on host, 5432 in container |
| API prefix | `/api/v1` |
| Alembic head revision | `20241226_0012` (13 migration files) |
| Health (liveness) | `GET /health` and `GET /api/v1/health` |
| Health (readiness) | `GET /api/v1/health/ready` |
| App version | 0.3.0 |

The backend container runs as a non-root user `careeros` (uid 1001). It exposes port 8000 and has a Docker `HEALTHCHECK` that calls `/api/v1/health/ready` every 30 seconds.

## 2. Production environment setup

### 2.1 Required environment variables

These must be set for production. See `docs/ENVIRONMENT_VARIABLE_REFERENCE.md` for the full list, defaults, and notes.

| Variable | Required | Notes |
|---|---|---|
| `ENVIRONMENT` | Yes | Must be `production`. Enables production validation. |
| `DEBUG` | Yes | Must be `false`. |
| `SECRET_KEY` | Yes | At least 32 characters. Must not contain weak markers. Generate with the command in section 2.2. |
| `DATABASE_URL` | Yes | PostgreSQL URL. Must not use default `careeros:careeros` credentials or localhost. |
| `CORS_ORIGINS` | Yes | Comma-separated HTTPS origins. No wildcards. |
| `TRUSTED_PROXY_IPS` | Recommended | Comma-separated proxy IPs/CIDRs. Required if behind a reverse proxy. |

### 2.2 Generate a strong SECRET_KEY

```
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Use the output as `SECRET_KEY`. Do not reuse a development secret. Do not commit it.

### 2.3 Production PostgreSQL configuration

- Use a managed or self-hosted PostgreSQL 16 instance.
- Create a dedicated database (for example `careeros`).
- Do not use the default `careeros:careeros` credentials in production.
- Set `DATABASE_URL` to the production connection string:
  `postgresql+psycopg://<user>:<password>@<host>:<port>/<database>`
- Set `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, and `DB_CONNECT_TIMEOUT_SECONDS` to match the database capacity. Defaults are 10, 20, 30, and 5.
- Set `HEALTH_CHECK_TIMEOUT_SECONDS` (default 3.0) to a value the database can meet.

### 2.4 HTTPS CORS configuration

- Set `CORS_ORIGINS` to the frontend origin(s) over HTTPS, for example `https://app.example.com`.
- Production validation rejects empty origins, wildcards, and non-HTTPS origins.
- Keep `ALLOWED` methods and headers as configured by the application.

### 2.5 GitHub OAuth/App configuration (optional)

GitHub integration is optional. The application works without it.

- Public repository analysis uses unauthenticated GitHub API requests. No credentials are required.
- Optional classic OAuth App: set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. Set `GITHUB_REDIRECT_URI` to the production callback URL. The callback URL must match the OAuth App settings.
- Optional GitHub App (private repository analysis): set `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY`, `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, and optionally `GITHUB_APP_SLUG`. Configure repository permissions as Metadata=Read-only and Contents=Read-only.

### 2.6 Optional LLM provider configuration

The LLM provider is optional. If unset, the application falls back to deterministic rule-based explanations.

- `LLM_API_KEY`: provider API key.
- `LLM_BASE_URL`: default `https://api.openai.com/v1`.
- `LLM_MODEL`: default `gpt-4o-mini`.
- `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `LLM_MAX_TOKENS`: tuning values.

### 2.7 Trusted proxy configuration

- If the backend sits behind a reverse proxy or load balancer, set `TRUSTED_PROXY_IPS` to the proxy IPs/CIDRs.
- Forwarded headers are trusted only from those peers.
- Leave empty if the backend is directly exposed.

### 2.8 Database migration and runtime roles

Use two database roles:

1. **Migration role** (used only during deployment): has permission to create, alter, and drop schema objects. Runs `alembic upgrade head`.
2. **Runtime role** (used by the application): has only DML and sequence access.

Grant the runtime role these privileges after migration:

```
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE "<database>" TO "<runtime_role>";
GRANT USAGE ON SCHEMA public TO "<runtime_role>";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "<runtime_role>";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "<runtime_role>";
```

The runtime role must not have `CREATE`, `ALTER`, or `DROP`. The application never runs DDL at startup or on first request. If a migration is missing, AI rate limiting fails closed with HTTP 503, while cache and single-flight operations fall back safely.

For future migrations, repeat the table and sequence grants, or configure default privileges.

## 3. Database migration procedure

### 3.1 Why application startup must not be the uncontrolled migration mechanism

The Dockerfile runs `alembic upgrade head` before Uvicorn starts. This is acceptable for a single controlled deployment because it runs once per container start. However, in production you should run migrations as a separate, explicit step before starting the application. Reasons:

- Multiple backend workers or replicas would race to apply the same migration.
- A failed migration would leave the container in a restart loop.
- Migration errors would be mixed with application startup errors.
- Rollback requires knowing the exact revision and running it deliberately.

Recommended production approach: run `alembic upgrade head` as a one-off job or init container using the migration role, verify the revision, then start the application containers.

### 3.2 Pre-migration validation

1. Confirm the target database is reachable.
2. Confirm the current Alembic revision:
   ```
   alembic current
   ```
3. Confirm the migration role credentials work.
4. Confirm the backup from section 5 exists and is valid.

### 3.3 Backup before migration

Always back up the database before migration. See section 5.

### 3.4 Run the migration

Using the migration role:

```
cd backend
DATABASE_URL="postgresql+psycopg://<migration_user>:<migration_password>@<host>:<port>/<database>" alembic upgrade head
```

Or with the env file loaded:

```
alembic upgrade head
```

Do not apply migrations to the development database. Do not apply migrations during this documentation task.

### 3.5 Verify the resulting revision

```
alembic current
```

Expected output: `20241226_0012 (head)`.

Also verify the database tables exist:

```
psql -U <migration_user> -d <database> -c "\dt"
```

### 3.6 Grant runtime role permissions

Run the grant statements from section 2.8 after every migration that adds tables or sequences.

### 3.7 Post-migration validation

1. Start the application.
2. Check readiness: `GET /api/v1/health/ready` returns 200 with `"database": "connected"`.
3. Check liveness: `GET /health` returns 200.
4. Register a test user and log in.
5. Run a career match and roadmap generation request.
6. Check application logs for startup errors.

### 3.8 Recovery if migration fails

1. Stop new traffic to the application.
2. Do not start the application containers.
3. Inspect the Alembic error output.
4. If the migration partially applied, check `alembic current` and the `alembic_version` table.
5. If recovery is possible, run:
   ```
   alembic downgrade <previous_revision>
   ```
   Only downgrade if the migration supports it and data loss is acceptable.
6. If recovery is not possible, restore the database from the pre-migration backup (section 5.3).
7. Re-deploy the previous compatible application image (section 4.7).
8. Re-run validation.

## 4. Docker release procedure

### 4.1 Build the backend image

From the repository root:

```
docker build -t careeros-backend:<version> -f backend/Dockerfile backend
```

Use a version tag that matches the release, for example `careeros-backend:0.3.0` or a Git commit SHA.

### 4.2 Tag and identify the image

```
docker tag careeros-backend:<version> careeros-backend:latest
docker images careeros-backend
```

Record the image digest for rollback:

```
docker inspect --format='{{index .RepoDigests 0}}' careeros-backend:<version>
```

### 4.3 Configuration injection

- Provide production values through a `.env` file or environment variables.
- In compose, `DATABASE_URL` is overridden to point at the `db` service. For production, set `DATABASE_URL` to the production database host.
- Never bake secrets into the image. The Dockerfile does not copy `.env`.

### 4.4 Start the service after migration

Only after the migration and grants are complete:

```
docker compose up -d backend
```

Or with a specific image:

```
docker run -d --name careeros-backend -p 8000:8000 --env-file /path/to/.env careeros-backend:<version>
```

### 4.5 Readiness and liveness verification

```
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/api/v1/health/ready
```

Readiness must return HTTP 200 with `"database": "connected"`. Liveness must return HTTP 200.

### 4.6 Log inspection

```
docker logs careeros-backend --tail 100
docker logs careeros-backend -f
```

Look for startup seed success, no `Application startup failed` messages, and no migration errors.

### 4.7 Rollback to a previous compatible image

1. Stop the current application container.
2. Start the previous image:
   ```
   docker run -d --name careeros-backend -p 8000:8000 --env-file /path/to/.env careeros-backend:<previous_version>
   ```
3. If the database schema is incompatible with the previous image, restore the database from the pre-migration backup and re-run the previous migration revision.
4. Verify readiness and liveness.

Do not roll back the database without a backup. The application image and database schema must be compatible.

## 5. Backup and recovery

### 5.1 PostgreSQL backup procedure

Use `pg_dump` in custom format:

```
pg_dump -h <host> -p <port> -U <backup_user> -Fc -f backups/careeros_$(date +%Y%m%d_%H%M%S).dump <database>
```

The repository already stores backups in `backups/` with names like `careeros_20261217_215451.dump`.

### 5.2 Backup verification

Verify the backup is readable:

```
pg_restore --list backups/careeros_YYYYMMDD_HHMMSS.dump | head
```

Test a restore into a separate database periodically (section 5.3).

### 5.3 Restore procedure using a separate recovery database

1. Create a new database:
   ```
   createdb -h <host> -p <port> -U <admin_user> careeros_recovery
   ```
2. Restore:
   ```
   pg_restore -h <host> -p <port> -U <admin_user> -d careeros_recovery backups/careeros_YYYYMMDD_HHMMSS.dump
   ```
3. Validate the restored data (row counts, Alembic revision).
4. If validation passes, point the application at the recovery database or replace the production database.

Never restore directly over the production database without a validated recovery database.

### 5.4 Recovery considerations for schema and application versions

- The application image and database schema must match. Do not restore an old backup against a newer application image.
- If restoring an old backup, use the application image from the same release.
- Re-run migrations after restore if needed: `alembic upgrade head`.

### 5.5 Backup retention recommendations

- Keep daily backups for at least 7 days.
- Keep weekly backups for at least 4 weeks.
- Keep monthly backups for at least 3 months.
- Store backups off-site (object storage or a separate host).
- Test restore quarterly.

## 6. Monitoring and troubleshooting

### 6.1 Application health and readiness

- Liveness: `GET /health` (process alive, no dependency checks).
- Readiness: `GET /api/v1/health/ready` (database must respond within `HEALTH_CHECK_TIMEOUT_SECONDS`).
- If readiness returns 503, the database is unavailable or slow.

### 6.2 Database connection failures

- Check `DATABASE_URL` and network connectivity.
- Check pool settings (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`).
- Check database logs for connection limits or authentication errors.
- Verify the runtime role has `CONNECT` privilege.

### 6.3 JWT and authentication failures

- Verify `SECRET_KEY` is set and stable across restarts. Changing it invalidates all tokens.
- Check token expiration (`ACCESS_TOKEN_EXPIRE_MINUTES`, default 60).
- Check CORS settings if browser requests fail preflight.
- Inspect application logs for 401 responses.

### 6.4 AI provider failures and fallback

- If `LLM_API_KEY` is unset, AI features use deterministic fallback.
- If set but failing, check `LLM_BASE_URL`, `LLM_MODEL`, and network access.
- AI cache and rate limiting use database tables. If migrations are missing, rate limiting fails closed with HTTP 503.
- Check logs for `verify Alembic migrations are applied` messages.

### 6.5 GitHub integration failures

- Verify `GITHUB_REDIRECT_URI` matches the GitHub App/OAuth settings.
- Check that repository permissions are Metadata=Read-only and Contents=Read-only.
- Public repository analysis needs no credentials.
- Check application logs for GitHub API errors and rate limits.

### 6.6 Rate limiting

- Rate limits are per IP and per user, in-process with database-backed AI limits.
- Adjust `RATE_LIMIT_*` variables if legitimate traffic is blocked.
- Check `TRUSTED_PROXY_IPS` if all traffic appears to come from one IP behind a proxy.

### 6.7 Database connection saturation

- Symptoms: connection timeouts, readiness 503, `connection timeout expired`.
- Check active connections in PostgreSQL: `SELECT count(*) FROM pg_stat_activity;`.
- Terminate idle-in-transaction sessions if safe.
- Increase pool size or reduce workers.
- Ensure `_clean_postgres_database` truncation (tests only) is not running in production.

### 6.8 Migration failures

- Check `alembic current` and the error output.
- Verify the migration role has DDL privileges.
- Do not start the application until the migration succeeds.
- See section 3.8 for recovery.

### 6.9 Docker restart loops

- Check logs: `docker logs <container>`.
- Common causes: failed migration, database unreachable, missing env vars, production validation failure.
- The container runs `alembic upgrade head` before Uvicorn. A migration failure stops the container.
- Fix the root cause, then restart the container.

## 7. CI/CD preparation

Recommended safe sequence (do not implement a workflow yet; this is guidance):

1. **Python compilation**: `python -m compileall -q app tests`
2. **SQLite tests**: `pytest` with `TEST_DATABASE_URL` unset (skips PostgreSQL tests).
3. **Isolated PostgreSQL tests**: start a PostgreSQL 16 container, set `TEST_DATABASE_URL` to a test database, run `pytest tests/postgres`.
4. **Alembic migration validation**: run `alembic upgrade head` against a fresh test database, then `alembic downgrade base` and `alembic upgrade head`.
5. **Docker image build**: `docker build -t careeros-backend:<version> -f backend/Dockerfile backend`.
6. **Deployment approval gate**: manual approval before deploying to production.

The workflow `.github/workflows/ci.yml` now implements the sequence above (Python validation, SQLite tests, PostgreSQL integration tests, Alembic migration validation, Docker image build, and a release validation gate). A future deployment job should use a protected GitHub Environment named `production` with required reviewers; see the commented `deploy-production` block in `.github/workflows/ci.yml`. Do not configure production secrets or deploy from CI until hosting is selected.

## 8. External work required

You must configure these manually before production deployment:

1. **Production PostgreSQL**: provision a PostgreSQL 16 database. Create a migration role and a runtime role. Set `DATABASE_URL`.
2. **Secrets**: generate `SECRET_KEY` (section 2.2). Set `ENCRYPTION_KEY` if you want a separate encryption key.
3. **Domain and TLS**: obtain a domain and TLS certificate. Configure the reverse proxy. Set `CORS_ORIGINS` and `TRUSTED_PROXY_IPS`.
4. **Hosting**: choose a host or container platform. Provide the `.env` file or environment variables.
5. **GitHub credentials** (optional): create a GitHub OAuth App or GitHub App if you want GitHub integration. Set the callback URLs.
6. **LLM credentials** (optional): obtain an API key from your provider. Set `LLM_API_KEY`.
7. **Backups**: configure `pg_dump` cron jobs and off-site storage.
8. **Monitoring**: set up log aggregation and alerting.

Do not assume any of these resources exist.

## 9. Strict boundaries respected

This document is documentation only. No application code, database, container, or production configuration was changed. No migrations were run. No commits or pushes were made.