# 02 — Codebase Structure & Module Reference

## 1. Repository Tree

```text
advanced-tools-app/
├── .env.example                        # Environment configuration template
├── .github/
│   └── workflows/
│       └── ci-cd.yml                   # Single end-to-end CI/CD workflow pipeline
├── docker-compose.yml                  # PostgreSQL 16 + Backend + Frontend production stack
├── README.md                           # Quick start & assessment command summary
├── backend/
│   ├── .dockerignore                   # Excludes venvs, caches, DB files, local secrets
│   ├── Dockerfile                      # Multi-stage python:3.11-slim (builder, dev, production)
│   ├── alembic.ini                     # Alembic migration configuration
│   ├── pyproject.toml                  # Package metadata, dependencies & setuptools discovery
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py                   # pydantic-settings environment configuration
│   │   ├── main.py                     # FastAPI app initialization, CORS & router mounting
│   │   ├── cli.py                      # CLI runner (--dry-run, --approve, --rate-limit-demo)
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   └── routes.py               # REST API routes under /api/v1
│   │   ├── domain/
│   │   │   ├── __init__.py
│   │   │   ├── contracts.py            # ToolContract, ToolRegistry, exceptions & SHA-256 digest
│   │   │   ├── rate_limiter.py         # Thread-safe per-tool TokenBucketLimiter
│   │   │   └── redaction.py            # Recursive sensitive-key payload redaction
│   │   ├── infrastructure/
│   │   │   ├── __init__.py
│   │   │   ├── database.py             # SQLAlchemy engine, SessionLocal & get_db dependency
│   │   │   ├── orm_models.py           # RunORM, ToolExecutionORM, ApprovalORM, TraceEventORM
│   │   │   └── provider.py             # DeterministicMockProvider (planner & token estimator)
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   └── orchestrator.py         # RunOrchestrator: planning, dry-run, approval, retry, timeout
│   │   └── tools/
│   │       ├── __init__.py
│   │       └── builtin_tools.py        # 3 registered tools + simulated fault controls
│   ├── migrations/
│   │   ├── env.py                      # Dynamic Alembic env reading settings.database_url
│   │   └── versions/
│   │       └── 0001_initial_schema.py  # Initial schema DDL for runs/executions/approvals/traces
│   └── tests/
│       ├── test_assessment.py          # Core 5 assessment task tests
│       └── test_qa_comprehensive.py    # 14 extended QA, concurrency, API & CLI E2E tests
├── frontend/
│   ├── .dockerignore                   # Excludes node_modules, dist, local envs
│   ├── Dockerfile                      # Multi-stage node:22-alpine -> nginx-unprivileged
│   ├── nginx.conf                      # SPA fallback, gzip, security headers & /healthz
│   ├── index.html                      # HTML entry with Inter & JetBrains Mono fonts
│   ├── package.json                    # React 18, TypeScript 5.5, Vite 8.4 dependencies
│   ├── package-lock.json               # Deterministic dependency lockfile for npm ci
│   ├── tsconfig.json                   # Strict TypeScript config scoped to ./node_modules/@types
│   └── src/
│       ├── vite-env.d.ts               # Vite ImportMeta.env client type declarations
│       ├── main.tsx                    # React entrypoint importing styles.css
│       ├── styles.css                  # Full design system & responsive application CSS
│       ├── App.tsx                     # 5-tab interactive control-plane dashboard
│       └── api/
│           └── client.ts               # Typed fetch wrapper targeting VITE_API_BASE_URL
├── evidence/
│   ├── dry_run_demo.txt                # Saved CLI --dry-run JSON & diff output
│   ├── approval_demo.txt               # Saved CLI --approve end-to-end trace output
│   ├── rate_limit_demo.txt             # Saved CLI --rate-limit-demo throttling output
│   ├── guardrails_and_metrics.txt      # Saved guardrail logs & measured latency summary
│   └── secret_hygiene.txt              # Saved secret regex scan report (43 files, 0 hits)
└── docs/                               # This documentation suite
```

## 2. Backend Module Responsibilities

| File | Responsibility |
|---|---|
| `app/config.py` | Declares `Settings` (`database_url`, `model_provider`, `external_llm_api_key`, `external_llm_base_url`, `max_steps_per_run`, `token_budget_per_run`, `default_tool_timeout_sec`, `max_retry_attempts`, `retry_base_delay_sec`). Reads `.env` and environment variables with `extra="ignore"`. |
| `app/domain/contracts.py` | Defines domain exceptions (`ToolContractError`, `TransientToolError`, `ToolTimeoutError`, `RateLimitExceededError`, `ApprovalRequiredError`), `RateLimitConfig`, `ToolContract`, `ToolRegistry`, and canonical `compute_action_digest()`. |
| `app/domain/rate_limiter.py` | Implements thread-safe `TokenBucketLimiter` using `threading.Lock`, injectable monotonic `clock`, fractional token refill capped at `capacity`, `Retry-After` computation, and `snapshot()` telemetry. |
| `app/domain/redaction.py` | Recursively redacts sensitive keys (`api_key`, `token`, `secret`, `password`, `authorization`, `ssn`, `credit_card`) case-insensitively inside dicts and lists before storage or tracing. |
| `app/infrastructure/database.py` | Creates SQLAlchemy `engine`, `SessionLocal`, `Base`, and FastAPI `get_db()` generator dependency. Automatically configures SQLite `check_same_thread=False`. |
| `app/infrastructure/orm_models.py` | Defines relational tables: `runs`, `tool_executions` (with unique `idempotency_key`), `approvals` (indexed by `run_id` and `action_digest`), and `trace_events`. |
| `app/infrastructure/provider.py` | Deterministic mock planner supporting customer selection (`CUST-1001`, `CUST-2002`), step-limit test trigger (`too many steps`), and fault triggers (`transient`, `timeout`, `corrupt`). |
| `app/tools/builtin_tools.py` | Implements and registers the 3 chained refund workflow tools plus `CUSTOMER_DB`, `REFUND_LEDGER`, and `TRANSIENT_FAIL_COUNTER`. |
| `app/services/orchestrator.py` | Core runtime engine handling token budgeting, step-limit checks, upstream `$step_N.field` binding resolution, dry-run diffing, approval gate enforcement, idempotent replay, rate-limit checks, non-blocking timeouts, bounded exponential backoff retries, output validation/quarantine, and structured trace emission. |
| `app/api/routes.py` | Exposes REST API endpoints under `/api/v1` with Pydantic validation and semantic HTTP status mapping (`200`, `400`, `403`, `404`, `422`, `429` with `Retry-After`). |
| `app/cli.py` | Standalone CLI supporting `--goal`, `--dry-run`, `--approve`, and `--rate-limit-demo`. Outputs machine-readable JSON for reproducible evidence capture. |
| `migrations/env.py` | Configures Alembic online migrations dynamically from `settings.database_url` so the same migration script targets SQLite locally and PostgreSQL 16 in Docker/CI. |

## 3. Frontend Module Responsibilities

| File | Responsibility |
|---|---|
| `src/api/client.ts` | Centralized `fetch` client reading `import.meta.env.VITE_API_BASE_URL` (default `http://localhost:8000/api/v1`) with JSON error extraction for all 9 backend endpoints. |
| `src/styles.css` | Zero-dependency CSS design system featuring design tokens, frosted sticky header, KPI cards, interactive switches, approval banner, connected pipeline cards, vertical audit timeline, schema viewers, token-bucket gauges, and responsive grid breakpoints. |
| `src/App.tsx` | Five-tab control-plane dashboard (`Runs`, `Plan & Approval`, `Trace`, `Tool Contracts`, `Metrics`) with preset scenario chips, live API status indicator, copy-to-clipboard IDs/digests, trace filters, raw JSON toggle, and complete `try/catch` error surfacing. |
| `src/vite-env.d.ts` | Provides `/// <reference types="vite/client" />` for strict TypeScript checking of `import.meta.env`. |

## 4. Infrastructure & DevOps Files

| File | Responsibility |
|---|---|
| `backend/Dockerfile` | Multi-stage build with `builder`, optional `dev` (`--reload`), and default `production` target running as non-root `appuser` (UID `10001`) with a stdlib Python `HEALTHCHECK`. |
| `frontend/Dockerfile` | Multi-stage build with `deps` (`npm ci`), optional `dev` (HMR), `builder` (`tsc && vite build` with `VITE_API_BASE_URL` build arg), and default `production` target using `node:22-alpine` → `nginxinc/nginx-unprivileged:1.27-alpine` on port `5173`. |
| `frontend/nginx.conf` | Configures SPA fallback (`try_files`), `/healthz` readiness endpoint, gzip compression, security headers (`nosniff`, `DENY`, `strict-origin-when-cross-origin`), and 1-year immutable asset caching. |
| `docker-compose.yml` | Composes `db` (`postgres:16-alpine` + `pgdata` volume), `backend` (auto-runs `alembic upgrade head` before `uvicorn`), and `frontend` with `service_healthy` dependency gates. |
| `.github/workflows/ci-cd.yml` | Unified 5-job pipeline: `secret-hygiene`, `backend-ci` (Postgres 16), `frontend-ci`, `docker-build-and-publish` (Buildx + Compose smoke test + GHCR push), and `deploy-production`. |
