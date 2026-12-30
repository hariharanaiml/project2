# CareerOS AI — Environment Variable Reference

This reference lists every environment variable used by the backend. It is based on `backend/app/core/config.py` and `backend/.env.example`. Defaults shown are development defaults. Never use development credentials in production.

## Required for production

| Variable | Default | Description |
|---|---|---|
| `ENVIRONMENT` | `development` | Set to `production` to enable production validation. |
| `DEBUG` | `true` | Set to `false` in production. |
| `SECRET_KEY` | `change-me-to-a-long-random-secret` | JWT signing key. At least 32 characters. Must not contain weak markers. |
| `DATABASE_URL` | `postgresql+psycopg://careeros:careeros@localhost:5433/careeros` | PostgreSQL connection URL. Must use PostgreSQL in production. Must not use default credentials or localhost. |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Comma-separated allowed origins. Must be HTTPS in production. |

## Application

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `CareerOS AI` | Application name. |
| `API_V1_PREFIX` | `/api/v1` | API route prefix. |
| `LOG_LEVEL` | `INFO` | Logging level. Must be a valid level name. |

## Authentication and encryption

| Variable | Default | Description |
|---|---|---|
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Access token lifetime in minutes. |
| `ENCRYPTION_KEY` | (empty) | Symmetric key for credential encryption. Defaults to a key derived from `SECRET_KEY`. |
| `ENCRYPTION_PREVIOUS_KEY` | (empty) | Previous encryption key for zero-downtime rotation. |

## Database and pooling

| Variable | Default | Description |
|---|---|---|
| `TEST_DATABASE_URL` | (empty) | Dedicated test database URL. Never the development database. |
| `DB_POOL_SIZE` | `10` | SQLAlchemy pool size. Must be >= 1. |
| `DB_MAX_OVERFLOW` | `20` | Pool overflow. Must be >= 0. |
| `DB_POOL_TIMEOUT` | `30` | Pool checkout timeout in seconds. Must be >= 1. |
| `DB_CONNECT_TIMEOUT_SECONDS` | `5` | TCP connect timeout in seconds. Must be >= 1. |
| `HEALTH_CHECK_TIMEOUT_SECONDS` | `3.0` | Readiness probe timeout in seconds. |

## LLM provider (optional)

| Variable | Default | Description |
|---|---|---|
| `LLM_API_KEY` | (empty) | Provider API key. Empty disables LLM features (deterministic fallback). |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | Provider base URL. |
| `LLM_MODEL` | `gpt-4o-mini` | Model name. |
| `LLM_TIMEOUT_SECONDS` | `10.0` | Request timeout. |
| `LLM_MAX_RETRIES` | `2` | Retry count. |
| `LLM_MAX_TOKENS` | `900` | Max tokens per response. |
| `PROJECT_RECOMMENDATION_MAX_PROVIDER_CALLS` | `5` | Hard cap on provider calls per recommendation request. |

## AI cache and rate limiting

| Variable | Default | Description |
|---|---|---|
| `AI_CACHE_ENABLED` | `true` | Enable AI response cache. |
| `AI_CACHE_TTL_SECONDS` | `900` | Cache TTL in seconds. |
| `AI_CACHE_MAX_ENTRIES` | `2000` | Max cache entries. |
| `AI_SINGLEFLIGHT_WAIT_SECONDS` | `3.0` | Single-flight wait time. |
| `RATE_LIMIT_ENABLED` | `true` | Enable rate limiting. |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate limit window. |
| `RATE_LIMIT_AUTH_REQUESTS` | `20` | Auth request limit per window. |
| `RATE_LIMIT_AI_REQUESTS` | `15` | AI request limit per window. |
| `RATE_LIMIT_AI_WINDOW_SECONDS` | `60` | AI rate limit window. |
| `RATE_LIMIT_DEFAULT_REQUESTS` | `120` | Default request limit per window. |
| `RATE_LIMIT_UNAUTHENTICATED_REQUESTS` | `60` | Unauthenticated request limit per window. |
| `RATE_LIMIT_EXPENSIVE_REQUESTS` | `30` | Expensive operation limit per window. |
| `RATE_LIMIT_LOCAL_MAX_KEYS` | `10000` | In-process limiter max keys. |
| `RATE_LIMIT_CLEANUP_INTERVAL_SECONDS` | `60` | Cleanup interval. |
| `RATE_LIMIT_RETENTION_SECONDS` | `3600` | State retention. |

## Request protection

| Variable | Default | Description |
|---|---|---|
| `TRUSTED_PROXY_IPS` | (empty) | Comma-separated trusted proxy IPs/CIDRs. |
| `MAX_REQUEST_BODY_BYTES` | `1048576` | Max request body size (1 MiB). |
| `MAX_REQUEST_JSON_DEPTH` | `32` | Max JSON nesting depth. |

## GitHub integration (optional)

| Variable | Default | Description |
|---|---|---|
| `GITHUB_CLIENT_ID` | (empty) | Classic OAuth App client ID. |
| `GITHUB_CLIENT_SECRET` | (empty) | Classic OAuth App client secret. |
| `GITHUB_APP_ID` | (empty) | GitHub App ID. |
| `GITHUB_APP_PRIVATE_KEY` | (empty) | GitHub App private key (PEM, use `\n` for newlines). |
| `GITHUB_APP_CLIENT_ID` | (empty) | GitHub App client ID. |
| `GITHUB_APP_CLIENT_SECRET` | (empty) | GitHub App client secret. |
| `GITHUB_APP_SLUG` | (empty) | GitHub App slug (optional, for install link). |
| `GITHUB_REDIRECT_URI` | `http://localhost:5173/github/callback` | OAuth callback URL. Must match GitHub settings. |
| `GITHUB_OAUTH_AUTHORIZE_URL` | `https://github.com/login/oauth/authorize` | OAuth authorize URL. |
| `GITHUB_OAUTH_TOKEN_URL` | `https://github.com/login/oauth/access_token` | OAuth token URL. |
| `GITHUB_API_BASE_URL` | `https://api.github.com` | GitHub API base URL. |
| `GITHUB_REQUEST_TIMEOUT_SECONDS` | `10.0` | GitHub request timeout. |

## Production validation rules

When `ENVIRONMENT=production`, the application validates:

- `SECRET_KEY` must be at least 32 characters and not contain weak markers.
- `DEBUG` must be `false`.
- `CORS_ORIGINS` must be non-empty, HTTPS, and contain no wildcards.
- `TRUSTED_PROXY_IPS` entries must be valid IP/CIDR.
- `DATABASE_URL` must use PostgreSQL, must not use default `careeros:careeros` credentials, and must not point to localhost.
- `GITHUB_REDIRECT_URI` must use HTTPS.
- Numeric settings (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_CONNECT_TIMEOUT_SECONDS`, `HEALTH_CHECK_TIMEOUT_SECONDS`, `MAX_REQUEST_BODY_BYTES`, `MAX_REQUEST_JSON_DEPTH`) must be valid.
- `LOG_LEVEL` must be a valid level name.

## Notes

- `.env` is gitignored. Never commit it.
- `.env.example` is the template. Copy it to `.env` and adjust.
- Environment variables take precedence over `.env` file values.