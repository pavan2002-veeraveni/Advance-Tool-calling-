# Topic 11 — Advanced Function Calling Runtime Documentation

Welcome to the engineering documentation for the **Topic 11 — Build and Integrate Function Calling: Advanced Tools** full-stack application.

This application demonstrates production-minded tool execution: strict JSON Schema tool contracts, dry-run diff previews, cryptographic SHA-256 human approval gates, idempotent writes, thread-safe per-tool token-bucket rate limiting, bounded retries, non-blocking timeouts, secret redaction, structured observability traces, containerized deployment, and automated CI/CD.

## Documentation Index

| Document | Contents |
|---|---|
| [PROJECT_DOCUMENTATION.md](PROJECT_DOCUMENTATION.md) | **Complete standalone assessor document** (overview, requirements mapping, planning, architecture, data model/API, function calling, guardrails, setup, testing, evidence, limitations, 300-word reflection & checklist) |
| [01-system-design.md](01-system-design.md) | Architecture diagram, execution sequence, run state machine, database ER schema, security & guardrail design, and key architectural decisions |
| [02-codebase-structure.md](02-codebase-structure.md) | Complete folder tree and file-by-file module reference for backend, frontend, Docker, CI/CD, and evidence artifacts |
| [03-implementation-details.md](03-implementation-details.md) | Deep walkthrough of Tasks 1–5, all 6 guardrails, REST API specification, ORM models, environment configuration, and frontend design system |
| [04-execution-guide.md](04-execution-guide.md) | Local setup (Windows/Linux/macOS), CLI command reference, Docker Compose production deployment, CI/CD pipeline stages, and troubleshooting |
| [05-testing-and-results.md](05-testing-and-results.md) | Test strategy, build verification, live evidence & metrics summary, QA defect fixes, and 100-point rubric scorecard |
| [06-test-cases-matrix.md](06-test-cases-matrix.md) | Formal QA test case matrix mapping all 92 automated unit, integration, concurrency, security, API, and CLI test cases |

## Quick Links

- **Root README**: [../README.md](../README.md)
- **Docker Compose Stack**: [../docker-compose.yml](../docker-compose.yml)
- **CI/CD Workflow**: [../.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml)
- **Saved Evidence Artifacts**: [../evidence/](../evidence/)
  - [tool_contract_demo.txt](../evidence/tool_contract_demo.txt)
  - [dry_run_demo.txt](../evidence/dry_run_demo.txt)
  - [approval_demo.txt](../evidence/approval_demo.txt)
  - [rate_limit_demo.txt](../evidence/rate_limit_demo.txt)
  - [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt)
  - [secret_hygiene.txt](../evidence/secret_hygiene.txt)

## Requirements Traceability Matrix

| Assessment Requirement | Implementation Location | Automated Tests | Evidence Artifact |
|---|---|---|---|
| **Task 1 — Tool Contract** (schema, `side_effect`, timeout, idempotency) | `backend/app/domain/contracts.py`, `backend/app/tools/builtin_tools.py` | `test_task1_*` (5 tests) | `evidence/tool_contract_demo.txt` |
| **Task 2 — Dry Run** (`--dry-run` executes plan without side effects, prints diff) | `backend/app/services/orchestrator.py`, `backend/app/cli.py` | `test_task2_*` (3 tests) | `evidence/dry_run_demo.txt` |
| **Task 3 — Approval Gate** (explicit confirmation bound to SHA-256 digest, traced) | `backend/app/services/orchestrator.py`, `backend/app/api/routes.py` | `test_task3_*` (3 tests) | `evidence/approval_demo.txt` |
| **Task 4 — Rate Limits** (per-tool token bucket with `Retry-After`) | `backend/app/domain/rate_limiter.py` | `test_task4_*` (2 tests) | `evidence/rate_limit_demo.txt` |
| **Task 5 — Chained Tools** (3 dependent calls with visible data flow) | `backend/app/infrastructure/provider.py`, `backend/app/services/orchestrator.py` | `test_task5_*` (2 tests) | `evidence/dry_run_demo.txt`, `evidence/approval_demo.txt` |
| **Guardrail — Step Limit** (`MAX_STEPS_PER_RUN=5`) | `backend/app/services/orchestrator.py` | `test_task5_*`, `test_api_*` | `evidence/guardrails_and_metrics.txt` |
| **Guardrail — Timeout** (non-blocking per-call timeout) | `backend/app/services/orchestrator.py` | `test_guardrail_timeout_*` | `evidence/guardrails_and_metrics.txt` |
| **Guardrail — Retry** (bounded exponential backoff on transient errors) | `backend/app/services/orchestrator.py` | `test_guardrail_retry_*` | `evidence/guardrails_and_metrics.txt` |
| **Guardrail — Token Budget** (`TOKEN_BUDGET_PER_RUN=1000`) | `backend/app/services/orchestrator.py` | `test_task5_*`, `test_api_*` | `evidence/guardrails_and_metrics.txt` |
| **Guardrail — Validation** (input + output JSON Schema quarantine) | `backend/app/domain/contracts.py` | `test_task1_*`, `test_task5_*` | `evidence/guardrails_and_metrics.txt` |
| **Guardrail — Secret Hygiene** (env-only keys + recursive redaction) | `backend/app/config.py`, `backend/app/domain/redaction.py` | `test_guardrail_secret_*` | `evidence/secret_hygiene.txt` |
| **UI, Containers & CI/CD** | `frontend/`, `backend/Dockerfile`, `frontend/Dockerfile`, `.github/workflows/ci-cd.yml` | `test_api_*`, `test_cli_*`, `npm run build` | Build logs & smoke checks |

## Key Status Snapshot

- **Backend Automated Tests**: `92 passed, 0 failed` (`pytest -v` across 7 test modules)
- **Frontend Production Build**: `tsc && vite build` passed cleanly (`0` errors)
- **Secret Hygiene Scan**: `43` files scanned, `0` hardcoded API key matches (`PASS`)
- **Database Migrations**: Alembic `0001_initial_schema` verified (`alembic upgrade head`)
- **Docker Compose Config**: Validated (`docker compose config --quiet`)
- **Bonus Stretch Task**: External Topic 1 agent loop integration is outside this repository scope.
