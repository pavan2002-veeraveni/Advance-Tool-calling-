# Complete Project Document — Topic 11: Advanced Function Calling Runtime

**Repository:** https://github.com/pavan2002-veeraveni/Advance-Tool-calling-  
**Live Deployment (Vercel Services — Beta):** https://advanced-tools-app.vercel.app  
**Latest Verified 92-Test CI Run:** https://github.com/pavan2002-veeraveni/Advance-Tool-calling-/actions/runs/52690221027  
**Document Purpose:** Complete, audit-ready technical documentation from planning through implementation, execution, testing, and verified results, grounded strictly in the actual repository and observed outputs.

---

## 1. Project Overview

### Application Purpose
**Advanced Tools Runtime** is a full-stack reference implementation for **Topic 11 — Build and Integrate Function Calling: Advanced Tools**. It upgrades basic function calling into a production-minded runtime demonstrating:

- **Task 1 — Tool Contract:** JSON Schema input/output validation, explicit `side_effect` flag, per-call timeout, idempotency flag, per-tool rate limits, and allowlist registration.
- **Task 2 — Dry Run:** `--dry-run` CLI mode and API/UI toggle that execute read-only planning steps, skip durable writes, and produce a structured proposed diff (`SKIPPED_DRY_RUN`).
- **Task 3 — Approval Gate:** Explicit human approval (or rejection) bound to the canonical SHA-256 digest of the exact tool name and resolved arguments, recorded in persistent trace events.
- **Task 4 — Rate Limits:** Thread-safe, per-tool token-bucket limiter with configurable burst capacity, continuous refill, `Retry-After` computation, and HTTP `429` responses.
- **Task 5 — Chained Tools:** Deterministic 3-step dependent workflow (`lookup_customer_account` → `calculate_refund_quote` → `issue_refund_credit`) with explicit `$step_N.field` data-flow bindings visible in traces and UI.

### Target Users
- **Assessment Reviewers / Examiners:** Inspecting code correctness, guardrails, automated tests, and reproducible evidence artifacts.
- **Operators / Engineers:** Launching refund workflows safely in dry-run or live mode, approving/rejecting side-effecting steps, and monitoring structured traces, rate-limit buckets, and metrics.

### Scope and Key Assumptions
| Area | Current Scope / Assumption |
|---|---|
| **Domain Workflow** | Simulated customer refund workflow using in-memory `CUSTOMER_DB` (`CUST-1001`, `CUST-2002`) and `REFUND_LEDGER` in [builtin_tools.py](../backend/app/tools/builtin_tools.py). |
| **Model Provider** | Defaults to `DeterministicMockProvider` (`MODEL_PROVIDER=mock`) for deterministic, zero-cost, reproducible runs without paid API keys. No live external LLM HTTP client is wired yet. |
| **Execution Order** | Strictly **sequential** 3-step execution because steps 1 and 2 depend on upstream step outputs (`$step_0.*`, `$step_1.*`). Parallel dispatch is **not** implemented. |
| **Persistence** | SQLAlchemy ORM supports PostgreSQL 16 (Docker Compose and GitHub Actions CI) and SQLite (local dev, tests, and ephemeral `/tmp/advanced_tools.db` on Vercel). |
| **Authentication / RBAC** | Not implemented. Operator identity (`actor`) is passed in request payload / CLI defaults (`operator@local`, `web_operator`, `cli_operator`). |
| **Bonus Stretch Task** | External Topic 1 agent loop codebase is not present in this workspace; integration is **not implemented**. |

---

## 2. Requirements and Acceptance Criteria Mapping

Every requirement below is mapped strictly to its actual status and repository evidence. Items not implemented in this codebase are explicitly marked.

| Requirement / Criterion | Status | Implementation Location | Verification / Evidence |
|---|---|---|---|
| **Task 1 — Strict Tool Contract & Schemas** (input/output JSON Schema, `side_effect`, timeout, idempotency, allowlist) | **Implemented** | [contracts.py](../backend/app/domain/contracts.py), [builtin_tools.py](../backend/app/tools/builtin_tools.py) | [tool_contract_demo.txt](../evidence/tool_contract_demo.txt), [test_unit_contracts.py](../backend/tests/test_unit_contracts.py), `test_task1_*` |
| **Task 2 — Dry Run** (`--dry-run` skips writes, computes read steps, outputs diff) | **Implemented** | [orchestrator.py](../backend/app/services/orchestrator.py), [cli.py](../backend/app/cli.py), [routes.py](../backend/app/api/routes.py) | [dry_run_demo.txt](../evidence/dry_run_demo.txt), `test_task2_*` |
| **Task 3 — Approval Gate** (SHA-256 bound human confirmation, recorded in trace, rejection path) | **Implemented** | [orchestrator.py](../backend/app/services/orchestrator.py), [routes.py](../backend/app/api/routes.py), [orm_models.py](../backend/app/infrastructure/orm_models.py) | [approval_demo.txt](../evidence/approval_demo.txt), `test_task3_*`, `test_reject_then_execute_*` |
| **Task 4 — Rate Limits** (per-tool token bucket, throttling evidence, `Retry-After`) | **Implemented** | [rate_limiter.py](../backend/app/domain/rate_limiter.py), [routes.py](../backend/app/api/routes.py) | [rate_limit_demo.txt](../evidence/rate_limit_demo.txt), [test_unit_rate_limiter.py](../backend/tests/test_unit_rate_limiter.py) |
| **Task 5 — Chained Tools** (3 dependent calls with visible data flow) | **Implemented** | [provider.py](../backend/app/infrastructure/provider.py), [orchestrator.py](../backend/app/services/orchestrator.py) | [dry_run_demo.txt](../evidence/dry_run_demo.txt), [approval_demo.txt](../evidence/approval_demo.txt), `test_task5_*` |
| **Dispatch Loop** | **Implemented (declarative step loop)** | [orchestrator.py](../backend/app/services/orchestrator.py) (`execute_run`) | Iterates `plan_json` sequentially with validation, gates, retry, timeout, and tracing. Note: does **not** use chat-style `assistant.tool_calls` / `role: "tool"` message arrays. |
| **Parallel Tool Calls** | **Not Implemented** | N/A | Steps are executed sequentially due to upstream `$step_N` dependencies. |
| **Recoverable Errors** (transient retry vs permanent contract failure) | **Implemented** | [contracts.py](../backend/app/domain/contracts.py), [orchestrator.py](../backend/app/services/orchestrator.py) | `TransientToolError` retried with bounded exponential backoff; `ToolContractError` and `ToolTimeoutError` fail immediately without retry. |
| **Guardrail — Step Limit** (`MAX_STEPS_PER_RUN=5`) | **Implemented** | [config.py](../backend/app/config.py), [orchestrator.py](../backend/app/services/orchestrator.py) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) (`10 > 5`) |
| **Guardrail — Per-Call Timeout** (non-blocking) | **Implemented** | [orchestrator.py](../backend/app/services/orchestrator.py) (`_invoke_with_timeout`) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) (`1.047s` vs `2.0s` sleep) |
| **Guardrail — Retry with Exponential Backoff** (`MAX_RETRY_ATTEMPTS=3`) | **Implemented** | [orchestrator.py](../backend/app/services/orchestrator.py) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) (`0.05s`, `0.1s`) |
| **Guardrail — Input Token Budget** (`TOKEN_BUDGET_PER_RUN=1000`) | **Implemented (input only)** | [orchestrator.py](../backend/app/services/orchestrator.py), [provider.py](../backend/app/infrastructure/provider.py) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) (`1600 > 1000`). **Output token budget is not implemented.** |
| **Guardrail — Output Validation / Quarantine** | **Implemented** | [contracts.py](../backend/app/domain/contracts.py) (`validate_output`) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt), `test_output_validation_quarantines_*` |
| **Guardrail — Secret Hygiene & Redaction** | **Implemented** | [config.py](../backend/app/config.py), [redaction.py](../backend/app/domain/redaction.py) | [secret_hygiene.txt](../evidence/secret_hygiene.txt) (`43` files, `0` hits), [test_unit_redaction.py](../backend/tests/test_unit_redaction.py) |
| **Structured Traces & Measurement** | **Implemented** | [orm_models.py](../backend/app/infrastructure/orm_models.py), [routes.py](../backend/app/api/routes.py) | `GET /api/v1/runs/{id}/trace`, `GET /api/v1/metrics`, [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) |
| **Automated Tests** | **Implemented & Passing** | [backend/tests/](../backend/tests/) (7 modules) | `92 passed, 0 failed` (`17.80s` locally; green in CI run `#52690221027`) |
| **Stretch Task — Topic 1 Agent Loop Integration** | **Externally Blocked / Not Implemented** | N/A | Topic 1 codebase is not included in this workspace. |
| **Real External LLM Provider Adapter** | **Planned / Not Implemented** | Config placeholders in [config.py](../backend/app/config.py) | `EXTERNAL_LLM_API_KEY` and `EXTERNAL_LLM_BASE_URL` are declared but unused in runtime code. |
| **Demo Video (Loom/YouTube) & Screenshots** | **Pending / Not Present** | N/A | No video link or image screenshots exist in the repository. |

---

## 3. Planning and Design

### Implementation Plan Followed
1. **Domain & Policy Spine:** Define `ToolContract`, `ToolRegistry`, canonical SHA-256 digesting, `TokenBucketLimiter`, and recursive `redact_payload`.
2. **Persistence & Migrations:** Model `runs`, `tool_executions`, `approvals`, and `trace_events` via SQLAlchemy 2.x and Alembic (`0001_initial_schema`).
3. **Orchestrator & Tools:** Build the 3-step refund chain, `$step_N.field` argument resolver, dry-run diff generator, approval gate, idempotency replay, non-blocking timeout executor, and bounded retry loop.
4. **Transport Interfaces:** Expose FastAPI REST endpoints (`/api/v1/*`) and standalone CLI (`app.cli`).
5. **Frontend Dashboard:** Build a zero-dependency React + TypeScript + Vite SPA with a custom CSS design system (`styles.css`) covering Runs, Plan & Approval, Trace, Tool Contracts, and Metrics.
6. **Delivery & Hardening:** Add multi-stage Dockerfiles, PostgreSQL Compose stack, GitHub Actions CI/CD, Vercel Services deployment config, 92 automated tests, saved evidence artifacts, and documentation.

### Key Design Decisions & Alternatives Evidenced
| Decision | Chosen Approach | Alternative Evidenced in Repo | Reason |
|---|---|---|---|
| **Planner / Model** | `DeterministicMockProvider` | External LLM via `EXTERNAL_LLM_*` env vars | Guarantees reproducible, zero-cost CI, test, and assessment outputs without network flakiness or secrets. |
| **Database Engine** | SQLAlchemy supporting both PostgreSQL 16 and SQLite | Single hardcoded SQLite file | Enables zero-setup local dev/tests (SQLite) while validating real PostgreSQL 16 migrations in Docker Compose and GitHub Actions. |
| **Timeout Mechanism** | Explicit `ThreadPoolExecutor` + `shutdown(wait=False, cancel_futures=True)` | Context-managed `with ThreadPoolExecutor(...)` | The earlier `with` block waited for sleeping threads to finish on exit; explicit non-blocking shutdown makes timeouts fire promptly (`1.047s` vs `2.0s` sleep). |
| **Frontend Runtime Container** | Multi-stage `node:22-alpine` → `nginxinc/nginx-unprivileged:1.27-alpine` | Single-stage `npm run dev` container | Eliminates dev server exposure in production, runs non-root on port `5173`, adds `/healthz`, gzip, and security headers. |
| **Vercel Deployment** | Vercel Services (`vercel.json`) with Vite frontend + FastAPI backend in one project | Separate frontend/backend projects | Keeps both services on one origin (`/api/*` → backend, `/*` → frontend) with zero CORS issues and atomic deployments. |
| **Frontend Build Tool** | Upgraded `vite@^8.4.6` + `@vitejs/plugin-react@^6.4.0` with `"type": "module"` | Original `vite@^5.4.21` | Resolved `npm audit` findings (1 critical, 1 moderate), removed 51 packages, removed CJS deprecation warnings, and cut build time from `2.40s` to `295ms`. |

### System Architecture Diagram

```mermaid
flowchart LR
    User["User / Operator"] --> UI["React + Vite Frontend (frontend/src/App.tsx)"]
    User --> CLI["CLI Runner (backend/app/cli.py)"]

    UI -->|"HTTP JSON /api/v1"| API["FastAPI Router (backend/app/api/routes.py)"]
    CLI --> Orch["RunOrchestrator (backend/app/services/orchestrator.py)"]
    API --> Orch

    Orch --> Provider["DeterministicMockProvider (backend/app/infrastructure/provider.py)"]
    Orch --> Registry["ToolRegistry & JSON Schema Contracts (backend/app/domain/contracts.py)"]
    Orch --> Limiter["TokenBucketLimiter (backend/app/domain/rate_limiter.py)"]
    Orch --> Redact["redact_payload (backend/app/domain/redaction.py)"]
    Orch --> DB[("PostgreSQL 16 (Compose/CI) or SQLite (Local/Vercel /tmp)")]

    Registry --> T0["Step 0: lookup_customer_account (read-only)"]
    Registry --> T1["Step 1: calculate_refund_quote (read-only)"]
    Registry --> T2["Step 2: issue_refund_credit (side_effect=true)"]
```

### Workflow Sequence Diagram (Live Approved Run)

```mermaid
sequenceDiagram
    actor Operator
    participant API as FastAPI / CLI
    participant Orch as RunOrchestrator
    participant Lim as TokenBucketLimiter
    participant Tool as Builtin Tools
    participant DB as Database

    Operator->>API: POST /api/v1/runs (goal, dry_run=false)
    API->>Orch: create_and_plan_run()
    Orch->>Orch: Check input token budget (<= 1000)
    Orch->>Orch: Plan 3 steps & check step limit (<= 5)
    Orch->>DB: Save RunORM (awaiting_approval) + model_plan trace
    API-->>Operator: Run JSON

    Operator->>API: POST /api/v1/runs/{id}/execute
    API->>Orch: execute_run()
    Orch->>Lim: acquire("lookup_customer_account")
    Orch->>Tool: Step 0 lookup_customer_account
    Tool-->>Orch: validated output
    Orch->>Lim: acquire("calculate_refund_quote")
    Orch->>Tool: Step 1 calculate_refund_quote ($step_0 bindings)
    Tool-->>Orch: validated output (quote + refund_amount)
    Orch->>Orch: Compute SHA-256 digest for Step 2 args
    Orch->>DB: Save approval_check trace (status=blocked)
    Orch-->>Operator: status=awaiting_approval + required_digest

    Operator->>API: POST /api/v1/runs/{id}/approve (step_index, action_digest)
    API->>Orch: record_approval(decision="approved")
    Orch->>DB: Save ApprovalORM + approval_decision trace (status=ready)

    Operator->>API: POST /api/v1/runs/{id}/execute
    API->>Orch: execute_run()
    Orch->>DB: Reuse cached Step 0 & Step 1 results
    Orch->>Orch: Match approval digest & check idempotency_key
    Orch->>Lim: acquire("issue_refund_credit")
    Orch->>Tool: Step 2 issue_refund_credit (timeout + retry)
    Tool-->>Orch: validated output (RF-0001, credited)
    Orch->>DB: Save ToolExecutionORM, traces & Run (succeeded)
    Orch-->>Operator: status=succeeded
```

### Run Lifecycle State Diagram

```mermaid
stateDiagram-v2
    [*] --> planned
    planned --> failed: Budget or step limit exceeded
    planned --> ready: Dry-run or read-only plan
    planned --> awaiting_approval: Plan has side_effect step

    ready --> running: execute_run()
    running --> awaiting_approval: Missing exact SHA-256 approval
    running --> succeeded: All steps finished (or dry-run diff stored)
    running --> failed: Timeout, validation, rate limit, or exhausted retry

    awaiting_approval --> ready: approval_decision = approved
    awaiting_approval --> denied: approval_decision = rejected

    denied --> [*]
    succeeded --> [*]
```

---

## 4. Application Architecture

### Layer Responsibilities & Key Repository Paths
| Layer | Path(s) | Responsibility |
|---|---|---|
| **Frontend UI** | [frontend/src/App.tsx](../frontend/src/App.tsx), [frontend/src/styles.css](../frontend/src/styles.css), [frontend/src/main.tsx](../frontend/src/main.tsx), [frontend/index.html](../frontend/index.html) | 5-tab SPA (`Runs`, `Plan & Approval`, `Trace`, `Tool Contracts`, `Metrics`) using custom CSS design tokens and inline SVG icons. |
| **API Client** | [frontend/src/api/client.ts](../frontend/src/api/client.ts) | Typed `fetch` wrapper using `VITE_API_BASE_URL` (auto-defaults to `/api/v1` in production builds and `http://localhost:8000/api/v1` in local dev); parses FastAPI `422` validation error arrays into readable messages. |
| **FastAPI Entrypoint** | [backend/app/main.py](../backend/app/main.py) | Initializes FastAPI with `lifespan` (`Base.metadata.create_all`), CORS middleware (`allow_origins=["*"]`, `allow_credentials=False`), and mounts `/api/v1` router. |
| **API Routes** | [backend/app/api/routes.py](../backend/app/api/routes.py) | Pydantic request models, singleton registry/limiter/provider/orchestrator instances, REST endpoints, JSON serialization, and HTTP status code mapping. |
| **CLI Runner** | [backend/app/cli.py](../backend/app/cli.py) | Argparse CLI (`--goal`, `--dry-run`, `--approve`, `--rate-limit-demo`) emitting structured JSON or throttling lines. |
| **Orchestrator** | [backend/app/services/orchestrator.py](../backend/app/services/orchestrator.py) | Central execution engine enforcing budget/step guards, binding resolution, dry-run diffs, SHA-256 approval gates, DB idempotency, rate limits, non-blocking timeouts, exponential backoff retries, output validation, and tracing. |
| **Domain Policy** | [contracts.py](../backend/app/domain/contracts.py), [rate_limiter.py](../backend/app/domain/rate_limiter.py), [redaction.py](../backend/app/domain/redaction.py) | Pure, framework-independent contracts, token-bucket limiter, and recursive payload redactor. |
| **Tools & Planner** | [builtin_tools.py](../backend/app/tools/builtin_tools.py), [provider.py](../backend/app/infrastructure/provider.py) | 3 builtin tools with JSON Schemas + deterministic mock planner. |
| **Persistence** | [database.py](../backend/app/infrastructure/database.py), [orm_models.py](../backend/app/infrastructure/orm_models.py), [0001_initial_schema.py](../backend/migrations/versions/0001_initial_schema.py), [env.py](../backend/migrations/env.py) | SQLAlchemy 2.x engine/session, 4 ORM tables, and Alembic migration dynamically reading `settings.database_url` (with `%` escaping). |
| **Configuration** | [config.py](../backend/app/config.py), [.env.example](../.env.example) | `pydantic-settings` env loader; automatically selects `sqlite:////tmp/advanced_tools.db` on Vercel when `DATABASE_URL` is unset. |
| **Containers & CI/CD** | [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile), [nginx.conf](../frontend/nginx.conf), [docker-compose.yml](../docker-compose.yml), [ci-cd.yml](../.github/workflows/ci-cd.yml), [vercel.json](../vercel.json) | Production multi-stage Docker images, Compose stack with healthchecks, 5-job GitHub Actions workflow, and Vercel Services config. |

### Error Handling & Logging
- **Domain-to-HTTP mapping** in [routes.py](../backend/app/api/routes.py):
  - `BudgetExceededError`, `StepLimitExceededError`, `ToolContractError` (on `POST /runs`) → `400`
  - `ApprovalRequiredError` (executing a denied run) → `403`
  - Missing run/tool or `"not found"` `ValueError` → `404`
  - Pydantic validation failure, `ToolContractError` / `ToolTimeoutError` (on `/execute`), `ToolTimeoutError` (on dry-run `POST /runs`), or non-`"not found"` tool `ValueError` → `422`
  - `RateLimitExceededError` → `429` with `Retry-After` header
- **Logging:** Structured execution events are persisted in `trace_events` (not unstructured stdout logs). No Python `logging` framework configuration is present beyond Uvicorn's default access logs.

---

## 5. Data Model and API

### Database Schema (`0001_initial_schema.py`)

```mermaid
erDiagram
    runs ||--o{ tool_executions : "has"
    runs ||--o{ approvals : "has"
    runs ||--o{ trace_events : "emits"

    runs {
        string id PK "varchar(64), e.g. run_3686db9afce9"
        text goal "non-null"
        boolean dry_run "default false"
        string status "varchar(32)"
        int step_count "default 0"
        int tokens_used "default 0"
        json plan_json "list of step dicts"
        json diff_json "list of dry-run diffs"
        datetime created_at "UTC tz-aware"
        datetime updated_at "UTC tz-aware"
        datetime finished_at "nullable"
    }

    tool_executions {
        int id PK "autoincrement"
        string run_id FK "runs.id, indexed"
        int step_index "0-based"
        string tool_name "varchar(128)"
        string tool_version "varchar(32)"
        string action_digest "SHA-256 hex(64)"
        string idempotency_key UK "unique constraint"
        json arguments_json "redacted"
        string status "succeeded | skipped_dry_run"
        json result_json "redacted, nullable"
        text error_message "nullable"
        int attempt_count "default 0"
        float duration_ms "default 0"
        datetime created_at "UTC tz-aware"
    }

    approvals {
        int id PK "autoincrement"
        string run_id FK "runs.id, indexed"
        int step_index "0-based"
        string action_digest "SHA-256 hex(64), indexed"
        string decision "approved | rejected"
        string actor "varchar(128)"
        text note "nullable"
        datetime created_at "UTC tz-aware"
    }

    trace_events {
        int id PK "autoincrement"
        string run_id FK "runs.id, indexed"
        int sequence "1-based per run"
        string event_type "varchar(64)"
        string tool_or_provider "varchar(128)"
        string status "varchar(32)"
        int attempt "default 1"
        float duration_ms "default 0"
        json payload_json "redacted"
        datetime created_at "UTC tz-aware"
    }
```

### Schema Note
- In [0001_initial_schema.py](../backend/migrations/versions/0001_initial_schema.py), `tool_executions` enforces `UniqueConstraint("idempotency_key", name="uq_tool_executions_idempotency_key")`. ORM definitions in [orm_models.py](../backend/app/infrastructure/orm_models.py) also declare secondary indexes on `run_id` and `action_digest`.
- `tool_executions.error_message` is declared in the schema but currently not populated on failed executions (failure details are recorded in `trace_events` instead).

### Implemented REST Endpoints (`/api/v1`)

| Method | Route | Purpose | Request Shape | Response Shape | Error Responses |
|---|---|---|---|---|---|
| `GET` | `/api/v1/health` | Liveness probe | — | `{"status": "ok"}` | — |
| `GET` | `/api/v1/tools` | List all registered tools & full contracts | — | Array of `{name, version, description, side_effect, timeout_sec, idempotency_required, rate_limit, input_schema, output_schema}` | — |
| `GET` | `/api/v1/tools/{name}` | Fetch single tool contract | Path `name` | Same full object as list item | `404` unknown tool |
| `POST` | `/api/v1/runs` | Create & plan run (auto-executes if `dry_run=true`) | `{goal: str(3..2000), dry_run?: bool, idempotency_key?: str\|null}` | Serialized run `{id, goal, dry_run, status, step_count, tokens_used, plan, diff, executions}` | `400` budget/step/contract, `422` Pydantic/timeout, `429` rate limit + `Retry-After` |
| `GET` | `/api/v1/runs` | List up to 50 most recent runs | — | Array of serialized runs | — |
| `GET` | `/api/v1/runs/{run_id}` | Fetch single run | Path `run_id` | Serialized run | `404` run not found |
| `GET` | `/api/v1/runs/{run_id}/trace` | Ordered trace events for a run | Path `run_id` | Array of `{sequence, event_type, tool_or_provider, status, attempt, duration_ms, payload, created_at}` | `404` run not found |
| `POST` | `/api/v1/runs/{run_id}/approve` | Record approval bound to SHA-256 digest | `{step_index: int>=0, action_digest: str(1..128), actor?: str(1..128), note?: str\|null}` | `{"status":"approved","run_id":...,"step_index":...}` | `400` invalid decision/terminal run, `404` run not found, `422` validation |
| `POST` | `/api/v1/runs/{run_id}/reject` | Reject step & transition run to terminal `denied` | Same `ApprovalRequest` | `{"status":"rejected","run_id":...,"step_index":...}` | `400` terminal run, `404` run not found, `422` validation |
| `POST` | `/api/v1/runs/{run_id}/execute` | Execute eligible steps / resume after approval | Path `run_id` | Serialized run | `403` denied run, `404` not found, `422` contract/timeout/ValueError, `429` rate limit + `Retry-After` |
| `GET` | `/api/v1/metrics` | Runtime counters, success rate, latency & bucket state | — | `{total_runs, tool_calls, retries, throttles, failures, success_rate_pct, avg_tool_latency_ms, rate_limit_buckets}` | — |

---

## 6. Function Calling Implementation

### Registered Tools & JSON Schemas ([builtin_tools.py](../backend/app/tools/builtin_tools.py))

| Tool | `side_effect` | `timeout_sec` | `idempotency_required` | Rate Limit | Input Schema (strict: `additionalProperties: false`) | Output Schema (required fields) |
|---|---|---|---|---|---|---|
| `lookup_customer_account` (`v1.0.0`) | `false` | `2.0s` | `false` | `5` cap, `1.0/s` | `customer_id`: string, `minLength: 4` (required) | `customer_id`, `name`, `tier`, `last_invoice_id`, `last_invoice_amount` |
| `calculate_refund_quote` (`v1.0.0`) | `false` | `2.0s` | `false` | `5` cap, `1.0/s` | `customer_id`, `invoice_id` (strings), `invoice_amount` (number `>= 0.01`), `tier` (enum `["gold","standard"]`) | `quote_id`, `customer_id`, `invoice_id`, `refund_amount`, `currency` |
| `issue_refund_credit` (`v1.0.0`) | `true` | `1.0s` | `true` | `2` cap, `0.5/s` | `quote_id`, `customer_id`, `currency` (strings), `refund_amount` (number `>= 0.01`), optional `simulate_transient_failures` (`int >= 0`), `simulate_sleep_sec` (`number >= 0`), `corrupt_output` (`bool`) | `refund_id`, `quote_id`, `customer_id`, `refund_amount`, `currency`, `status` |

### Message / Dispatch Format (Important Distinction)
- **Does NOT implement a chat-message tool-call loop:** The runtime does **not** exchange OpenAI/Anthropic `assistant.tool_calls` and matching `role: "tool"` messages.
- **Uses a declarative step-plan pipeline (`plan_json`):** `DeterministicMockProvider.plan(goal)` returns a JSON list of steps containing `step_index`, `tool_name`, static `arguments`, and `input_bindings` (`$step_N.field`). `RunOrchestrator._resolve_args()` resolves bindings from `prior_outputs` before validating each step's arguments against its JSON Schema.

### Edge-Case Handling
- **Multiple / Parallel Calls:** Multiple sequential dependent calls (3 steps) are implemented and traced. **Parallel tool execution is not implemented.**
- **Unknown Tools:** `ToolRegistry.get(name)` rejects any unregistered name with `ToolContractError("Unknown or unallowlisted tool: '...'")`.
- **Malformed Arguments:** `ToolContract.validate_input()` validates against JSON Schema (`jsonschema.validate`) before calling the function or computing the digest.
- **Validation Failures & Output Quarantine:** `ToolContract.validate_output()` rejects non-`dict` returns and schema mismatches with `ToolContractError` (`quarantined`) before caching, persisting, or returning output.
- **Tool Exceptions:**
  - `TransientToolError` → retried up to `MAX_RETRY_ATTEMPTS` (`3`) with exponential backoff (`base * 2^(attempt-1)`).
  - `ToolTimeoutError`, `ToolContractError`, and other exceptions → fail immediately (no retry), mark run `failed`, record `tool_timeout` or `tool_error` trace event.
- **Unsafe Dispatch & Traceback Leakage:**
  - Allowlist-only dispatch (never uses `eval`, `exec`, or dynamic module imports).
  - `side_effect=True` writes cannot run in live mode without matching `(run_id, step_index, action_digest, decision="approved")` in `approvals`.
  - FastAPI catches typed exceptions and returns concise `detail` strings rather than raw Python stack traces. (Note: any unexpected uncaught server error relies on FastAPI's default `500` handler without custom middleware.)

---

## 7. Reliability, Security, and Observability

### Implemented Controls
| Control | Setting / Value | Actual Behavior |
|---|---|---|
| **Step Limit** | `MAX_STEPS_PER_RUN=5` | Rejects plans with `> 5` steps (`StepLimitExceededError`), marks run `failed`, logs `step_limit_check` (`rejected`). |
| **Input Token Budget** | `TOKEN_BUDGET_PER_RUN=1000` | Estimates `max(1, len(text.split()) * 2)` pre-plan; rejects oversized prompts (`BudgetExceededError`), logs `budget_check` (`rejected`). |
| **Per-Call Timeout** | `2.0s` read / `1.0s` write | Runs tool inside `ThreadPoolExecutor(max_workers=1)`; calls `future.cancel()` and `pool.shutdown(wait=False, cancel_futures=True)` on timeout. |
| **Retry / Exponential Backoff** | `MAX_RETRY_ATTEMPTS=3`, base `0.05s` (`0.1s` in `.env.example`) | Retries only `TransientToolError`; emits `tool_retry` only when another attempt remains and `tool_error` when exhausted. |
| **Rate Limiting** | Read: `5` cap / `1.0/s`; Write: `2` cap / `0.5/s` | Thread-safe `TokenBucketLimiter` per tool; raises `RateLimitExceededError` (HTTP `429` + `Retry-After`). |
| **Idempotency** | DB `UNIQUE` `idempotency_key` | Reuses prior succeeded `ToolExecutionORM` rows on resume/replay; emits `idempotency_hit` (`replayed`) for `idempotency_required=True` tools. |
| **Output Validation** | JSON Schema per tool | Non-dict or schema-invalid outputs are quarantined (`ToolContractError`). |
| **Secret Hygiene** | Env-only via `pydantic-settings` | No hardcoded keys; verified via regex scan across `43` files (`0` hits) in [secret_hygiene.txt](../evidence/secret_hygiene.txt). |
| **Redaction** | `redact_payload()` | Recursively masks `api_key`, `token`, `secret`, `password`, `authorization`, `ssn`, `credit_card` (case-insensitive, non-mutating) in stored args, results, and traces. Does not false-positive on `tokens_used`. |
| **CORS** | `allow_origins=["*"]`, `allow_credentials=False` | Avoids invalid wildcard + credentials CORS combination. |

### Structured Trace Fields (`trace_events`)
Each event contains: `sequence`, `event_type` (`model_plan`, `budget_check`, `step_limit_check`, `rate_limit`, `tool_call`, `tool_retry`, `tool_timeout`, `tool_error`, `approval_check`, `approval_decision`, `dry_run_skip`, `idempotency_hit`), `tool_or_provider`, `status`, `attempt`, `duration_ms`, redacted `payload`, and UTC `created_at`.

Sanitized live trace examples:
- [evidence/dry_run_demo.txt](../evidence/dry_run_demo.txt) — 6-event dry-run trace ending in `dry_run_skip`
- [evidence/approval_demo.txt](../evidence/approval_demo.txt) — 9-event live trace showing `approval_check` → `approval_decision` → `rate_limit` → `tool_call`

### Missing or Partially Implemented Guardrails
- **Output / Completion Token Budget:** Not implemented (only input tokens are checked against `TOKEN_BUDGET_PER_RUN`).
- **Authentication / Authorization:** No user login, API key auth, or RBAC on approval endpoints.
- **Distributed Rate Limiting:** `TokenBucketLimiter` is in-memory per process, so multiple serverless instances on Vercel or scaled workers do not share bucket state.
- **Durable Ledger Storage:** `REFUND_LEDGER` and `TRANSIENT_FAIL_COUNTER` are Python in-memory globals; durable DB state holds runs/executions/approvals/traces, not the ledger table itself.
- **External LLM Integration:** Not implemented beyond configuration placeholders.
- **Automated Secret Scanning Beyond Regex:** CI checks `sk-[A-Za-z0-9]{20,}` and `AIza[0-9A-Za-z_-]{35}`; tools like Gitleaks/TruffleHog are not configured.
- **Backend Dependency Lockfile:** `frontend/package-lock.json` is pinned, whereas `backend/pyproject.toml` specifies lower bounds (`>=`) without a lockfile.

---

## 8. Frontend Experience

Implemented in [App.tsx](../frontend/src/App.tsx) and [styles.css](../frontend/src/styles.css) with zero external UI component libraries:

- **Top Header & KPI Strip:** Brand identity, live `API Online / Offline` pill, Refresh button, 5 icon tabs with live counts, and 6 summary KPI cards (`Total Runs`, `Tool Calls`, `Retries`, `Throttles`, `Failures`, `Avg Latency`).
- **Runs Tab:** Goal composer with character counter (`0–2000`), 6 one-click preset scenario chips (Gold Refund, Standard Refund, Transient Retry, Timeout Guardrail, Corrupt Output Quarantine, Step Limit Exceeded), optional Idempotency Key field, Dry-Run toggle switch, loading spinner CTA, and clickable Recent Runs list (up to 50).
- **Plan & Approval Tab:** Copyable Run ID, status/mode badges, Goal banner, amber **Human Approval Gate** card showing key-value proposed arguments, copyable SHA-256 digest, **Approve & Execute / Reject & Deny** buttons, connected 3-step pipeline cards with `arg ← $step_N.field` chips and collapsible JSON details, plus a **Dry-Run Proposed Diff** table.
- **Trace Tab:** Vertical color-coded timeline with filter chips (`All`, `Tool Calls`, `Approvals & Dry-Run`, `Limits`, `Retries & Errors`), expandable JSON payloads, and `Raw JSON` toggle.
- **Tool Contracts Tab:** Card grid displaying `Side Effect` vs `Read Only` badges, `Idempotency Required`, timeout, burst cap, refill rate, and collapsible Input/Output JSON Schemas.
- **Metrics Tab:** Color-shifting live token-bucket progress gauges (`green → amber → rose`) plus raw `GET /api/v1/metrics` JSON.
- **States Handled:** Loading spinners (`busy` flags), empty states on Runs/Plan/Trace/Metrics, dismissible error and notice banners, and `preserveError` handling so refresh failures don't mask primary execution errors.
- **Screenshots:** **None exist** in the repository (zero `.png`/`.jpg`/`.webp`/`.gif` files found outside `node_modules`/`.venv`).

---

## 9. Setup and Execution

### Prerequisites
- Python `3.10+` (verified locally on `3.13.15`; Docker/CI use `3.11`)
- Node.js `20.19+` or `22+` (verified locally on `v24.13.0` / npm `11.21.3`; Docker/CI use `22`)
- Docker Desktop *(optional, for local Compose)*

### Environment Variables (Names Only — No Secret Values)
Defined in [.env.example](../.env.example) and [config.py](../backend/app/config.py):
- `DATABASE_URL`
- `MODEL_PROVIDER` (default `mock`)
- `EXTERNAL_LLM_API_KEY` *(placeholder — unused at runtime)*
- `EXTERNAL_LLM_BASE_URL` *(placeholder — unused at runtime)*
- `MAX_STEPS_PER_RUN`
- `TOKEN_BUDGET_PER_RUN`
- `DEFAULT_TOOL_TIMEOUT_SEC`
- `MAX_RETRY_ATTEMPTS`
- `RETRY_BASE_DELAY_SEC`
- `VITE_API_BASE_URL`

### Local Setup (Without Docker)

```powershell
# Backend (Windows PowerShell)
cd advanced-tools-app\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
alembic upgrade head
pytest -v
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
# Backend (Linux / macOS)
cd advanced-tools-app/backend
python -m venv .venv
source .venv/bin/activate
pip install -e .
alembic upgrade head
pytest -v
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
# Frontend
cd advanced-tools-app/frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

### CLI Demo Commands
```bash
cd backend
python -m app.cli --dry-run
python -m app.cli --approve
python -m app.cli --rate-limit-demo
```

### Mock vs. Real Provider
- **Mock mode (supported & default):** Runs out-of-the-box with `MODEL_PROVIDER=mock`.
- **Real provider mode:** **Not implemented.** Setting `EXTERNAL_LLM_API_KEY` or `EXTERNAL_LLM_BASE_URL` currently has no runtime effect because `routes.py` and `cli.py` instantiate `DeterministicMockProvider()` directly.

### Docker Compose & Vercel
```bash
# Docker Compose (runs PostgreSQL 16 + Alembic + FastAPI + Nginx)
cd advanced-tools-app
docker compose up --build -d

# Vercel Services deployment (Beta)
vercel deploy --prod --yes
```

### Observed Sample Output (`evidence/rate_limit_demo.txt`)
```text
--- Rate Limit Demo (capacity=2) ---
Call 1: allowed=True remaining=1.0 retry_after=0.0s
Call 2: allowed=True remaining=0.0 retry_after=0.0s
Call 3: allowed=False remaining=0.0 retry_after=2.0s
Call 4: allowed=False remaining=0.0 retry_after=2.0s
```

---

## 10. Testing and Verification

### Automated Test Files (92 Total Test Executions)
| Test File | Tests | Verifies |
|---|---|---|
| [test_assessment.py](../backend/tests/test_assessment.py) | 5 | Core Tasks 1–5 (contracts, dry run, approval + idempotency, rate limit, retry + step limit + budget + quarantine + timeout). |
| [test_qa_comprehensive.py](../backend/tests/test_qa_comprehensive.py) | 15 | Complete contract metadata, output quarantine, digest determinism, repeated dry runs, rejection/terminal protection, refill/isolation/20-thread concurrency, gold & standard data flow, missing binding, exponential backoff & exhaustion, non-blocking timeout (`< 1.5s`), redaction & repo secret scan, full API lifecycle (`404`/`400`/`422`/`429`), CLI subprocess E2E. |
| [test_unit_contracts.py](../backend/tests/test_unit_contracts.py) | 29 | Parametrized `ToolRegistry` bounds, zero refill, input/output validation, digest sensitivity, `RateLimitExceededError` rounding, defensive copy, tier math, sequential IDs, transient fault simulation, corrupt-output non-mutation. |
| [test_unit_rate_limiter.py](../backend/tests/test_unit_rate_limiter.py) | 7 | Burst depletion, fractional refill `retry_after`, backward clock skew, capacity cap, zero-refill `60.0s` fallback, per-tool isolation, 25-thread contention (`4` allowed / `21` throttled). |
| [test_unit_redaction.py](../backend/tests/test_unit_redaction.py) | 19 | All 7 sensitive keys, mixed casing, deep nesting, no false-positive on `tokens_used`, immutability, primitive passthrough. |
| [test_unit_provider_and_config.py](../backend/tests/test_unit_provider_and_config.py) | 8 | Token estimation, 3-step binding graph, `CUST-2002` selection, 10-step overflow, fault keywords, `Settings` env overrides. |
| [test_unit_api_errors.py](../backend/tests/test_unit_api_errors.py) | 9 | Pydantic `422` list responses, `403` execute after reject, `400` re-approve, `422` corrupt/timeout, CORS preflight header safety. |

Full per-case IDs (`TC-T1-001`–`TC-CLI-001`) are listed in [06-test-cases-matrix.md](06-test-cases-matrix.md).

### Coverage vs. Requested Scenarios
| Scenario | Automated Test Exists? | Observed Result |
|---|---|---|
| Success path (chained 3-step refund) | Yes | PASS |
| Parallel tool calls | **No** (feature not implemented) | N/A |
| Unknown tools | Yes | PASS (`ToolContractError`) |
| Bad arguments / schema bounds | Yes | PASS (`ToolContractError` / HTTP `422`) |
| Tool exceptions (transient & non-transient) | Yes | PASS |
| Timeout (non-blocking) | Yes | PASS (`1.047s` vs `2.0s` sleep) |
| Retry & exponential backoff + exhaustion | Yes | PASS (`0.05s`, `0.1s`) |
| Budget rejection (input tokens) | Yes | PASS (`1600 > 1000`) |
| Hop / step limit | Yes | PASS (`10 > 5`) |
| Final-output validation / quarantine | Yes | PASS |

### Automated Checks Actually Run
| Command | Observed Result |
|---|---|
| `pytest -v` (local, Python `3.13.15`) | **`92 passed, 1 warning in 17.80s`** *(non-blocking `StarletteDeprecationWarning` suggesting `httpx2`)* |
| `pip check` | `No broken requirements found.` |
| `npm run build` (`tsc && vite build`, Vite `8.4.6`) | Passed in **`295ms`** (`index-C_Ml7AJz.css` `20.08 kB`, `index-CWiZWjTk.js` `167.42 kB`) |
| `npm audit` | **`0` vulnerabilities** |
| `python -m compileall -q app tests migrations` | Exit `0` |
| `alembic upgrade head` (clean SQLite DB) | Exit `0` |
| `docker compose config --quiet` | `docker-compose.yml is valid.` |
| GitHub Actions Run [#52690221027](https://github.com/pavan2002-veeraveni/Advance-Tool-calling-/actions/runs/52690221027) (commit `ce03537`, 92 tests) | **All 5 jobs `success`** (`Secret Hygiene Check`, `Backend CI (Python 3.11 + Postgres 16)`, `Frontend CI (Node 22)`, `Docker Build, Smoke Test & Publish`, `Deploy to Production`) |

### Manual / Live Runtime Checks (Separate from Automated Tests)
- **Live Vercel Production Smoke Test** (`https://advanced-tools-app.vercel.app`, commit `4736a35` deploy):
  - `GET /` → HTTP `200` (`Advanced Tools Runtime`)
  - `GET /api/v1/health` → `{"status":"ok"}`
  - `GET /api/v1/tools` → `3` tools
  - `POST /api/v1/runs` (dry run) → `id=run_c912fb16df0e`, `status=succeeded`, `effect=SKIPPED_DRY_RUN`, `amount=50.0`
  - `GET /api/v1/metrics` → `total_runs=1`, `tool_calls=2`, `success_rate_pct=100.0`, `avg_tool_latency_ms=2.9`
- **Local Docker Desktop Build:** **Not run locally** (Docker Desktop daemon was not running on Windows host; Docker builds and Compose smoke tests were executed and passed on GitHub Actions Linux runners instead).

---

## 11. Results and Evidence

### Measured Values (Observed — Not Estimated)
| Measurement | Value | Source |
|---|---|---|
| Automated tests passing | `92 / 92` (`17.80s`) | Local `pytest -v` + CI run `#52690221027` |
| Guardrails run — succeeded tool calls | `7` | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) |
| Guardrails run — retries recorded | `2` (`backoff_sec=0.05`, `0.1`) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) |
| Guardrails run — failures / rejections | `2` failures / `2` rejections | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) |
| Guardrails run — average tool latency | `28.15 ms` | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) |
| Live Vercel dry-run — average tool latency | `2.9 ms` (`2` calls) | `GET /api/v1/metrics` on production |
| Non-blocking timeout firing time | `1.047 s` (limit `1.0s`, tool sleep `2.0s`) | [guardrails_and_metrics.txt](../evidence/guardrails_and_metrics.txt) |
| Secret hygiene scan | `43` files scanned, `0` matches (`PASS`) | [secret_hygiene.txt](../evidence/secret_hygiene.txt) |
| Frontend vulnerabilities | `0` (`npm audit` after Vite 8 upgrade) | Local `npm install` output |
| Frontend production build | `295 ms` (`CSS 20.08 kB`, `JS 167.42 kB`) | Local `npm run build` |
| Vercel production build duration | `26 s` | `vercel deploy --prod --yes` |
| Dry-run ledger side effects | `0` (`run_3686db9afce9`, 6 trace events) | [dry_run_demo.txt](../evidence/dry_run_demo.txt) |
| Approved live run ledger writes | `1` (`RF-0001`, `run_c7dbcb345d83`, 9 trace events) | [approval_demo.txt](../evidence/approval_demo.txt) |

### Measurements Not Collected
- Real external LLM API latency, token counts, or USD cost (no external provider adapter is wired).
- High-concurrency HTTP load/throughput benchmarks (only in-process `TokenBucketLimiter` thread races were tested).
- Automated browser E2E test results (e.g., Playwright) or visual screenshots.
- Exact saved raw `pytest -v` log file in `evidence/` (observed output was printed to terminal / CI logs).

---

## 12. Limitations and Improvements

### Current Limitations & Risks
1. **Ephemeral Vercel Database:** Without an external `DATABASE_URL`, Vercel uses `/tmp/advanced_tools.db`, which resets on serverless cold starts.
2. **In-Memory Domain State:** `REFUND_LEDGER`, `TRANSIENT_FAIL_COUNTER`, and `TokenBucketLimiter` live in process memory, not PostgreSQL/Redis.
3. **No Authentication or RBAC:** Anyone reaching the API can approve or reject runs.
4. **Mock Planner Only:** `EXTERNAL_LLM_API_KEY` and `EXTERNAL_LLM_BASE_URL` are not yet wired to a live LLM adapter or chat-message tool-call loop.
5. **No Parallel Tool Dispatch or Output Token Budget:** Only sequential steps and input token budgets are enforced.
6. **Backend Dependency Lockfile Missing:** `pyproject.toml` uses `>=` bounds rather than a pinned lockfile.
7. **Import-Time vs Migration Ordering:** `main.py` creates tables in `lifespan`; if `uvicorn` creates a fresh SQLite DB before Alembic runs, users must run `alembic stamp head` once before future migrations.
8. **Minor Upstream Deprecation Warning:** `StarletteDeprecationWarning` emitted when `httpx` is used with `starlette.testclient`.

### Prioritized Next Steps
1. **Attach Durable Postgres (Neon)** on Vercel (`DATABASE_URL`) and move `REFUND_LEDGER` into a relational table with transactional idempotency.
2. **Add Auth & RBAC** (e.g., signed JWT / Clerk / OIDC) so approval actions require verified approver identity and audit attribution.
3. **Implement Distributed Rate Limiting** (e.g., Upstash Redis) for multi-instance consistency.
4. **Add Real LLM Provider Adapter** behind `MODEL_PROVIDER` with strict JSON tool-call parsing and output token budgeting.
5. **Pin Backend Dependencies** (`uv.lock` or `pip-compile` lockfile) and add automated browser E2E tests (Playwright) with captured screenshots.
6. **Wire Topic 1 Agent Loop** when the Topic 1 codebase is available.

---

## 13. Reflection (~300 Words)

Building and auditing this Topic 11 runtime reinforced the gap between toy function-calling demos and reliable production systems. A simple registry wrapper works on the happy path, but real-world defects surface immediately once retries, approvals, persistence, builds, and containers interact.

Several concrete findings shaped the final architecture. First, testing surfaced a subtle idempotency bug where resuming an approved run crashed with a SQLite `UNIQUE` constraint violation on read-only steps that had already persisted during the initial pass; resolving cached outputs unconditionally before re-executing fixed both approval resumption and replay safety. Second, using Python's context-managed `ThreadPoolExecutor` for timeouts silently blocked callers until sleeping worker threads finished, defeating the guardrail; switching to explicit `shutdown(wait=False, cancel_futures=True)` produced genuine non-blocking timeouts measured at 1.047 seconds against a 2-second sleep. Third, strict end-to-end validation uncovered build and security defects that unit tests alone miss: missing setuptools package discovery in `pyproject.toml`, Alembic ignoring `DATABASE_URL` for PostgreSQL, TypeScript picking up parent `@types` packages, FastAPI `422` validation arrays rendering as `[object Object]` in the UI, invalid wildcard-plus-credentials CORS headers, and critical/moderate Vite and esbuild vulnerabilities resolved by upgrading to Vite 8.

Using a deterministic mock provider kept 92 automated tests, database migrations, Docker Compose smoke tests, and GitHub Actions completely reproducible without secrets or flakiness. The primary trade-offs are explicit: the current system lacks a live LLM adapter, parallel execution, authentication, distributed rate limiting, and durable Postgres backing on Vercel's serverless runtime. Addressing those items—starting with managed Postgres, real approver identity, Redis-backed token buckets, and a backend lockfile—represents the clearest path from an assessment-ready reference implementation to a multi-user production service.

---

## 14. Submission Checklist

| Deliverable | Status | Notes |
|---|---|---|
| Source code (backend + frontend) | **Verified** | [backend/](../backend/), [frontend/](../frontend/) |
| Pinned frontend dependencies | **Verified** | [frontend/package-lock.json](../frontend/package-lock.json) (`0` npm audit vulns) |
| Pinned backend dependencies (lockfile) | **Incomplete** | [backend/pyproject.toml](../backend/pyproject.toml) uses `>=` ranges; no lockfile committed |
| Automated tests (`pytest -v`) | **Verified** | `92 passed, 0 failed` across 7 modules |
| Sanitized trace / evidence artifacts | **Verified** | 6 files in [evidence/](../evidence/) |
| README & engineering documentation | **Verified** | [README.md](../README.md), [docs/](../docs/) |
| Dockerfiles & Compose config | **Verified (CI)** | Validated locally and built/smoke-tested in GitHub Actions |
| CI/CD pipeline | **Verified** | [ci-cd.yml](../.github/workflows/ci-cd.yml) — all 5 jobs green (`#52690221027`) |
| Public GitHub repository | **Verified** | https://github.com/pavan2002-veeraveni/Advance-Tool-calling- |
| Live hosted deployment | **Verified** | https://advanced-tools-app.vercel.app *(ephemeral `/tmp` SQLite)* |
| UI screenshots in repository | **Pending** | No screenshot files present |
| Loom / YouTube demo video | **Pending** | Not created or linked |
| Bonus Stretch Task (Topic 1 integration) | **Externally Blocked** | Topic 1 codebase not in workspace |

---

## Assessor-Facing Summary

- **What Works:** All five core Topic 11 tasks (strict contracts, dry-run diffing, SHA-256 human approval gate with rejection/terminal protection, per-tool thread-safe token-bucket rate limiting, and sequential 3-step chained execution with visible `$step_N` data flow), all six required guardrails (step limit, non-blocking timeout, bounded exponential retry, input token budget, output quarantine, secret hygiene/redaction), structured DB traces, metrics, a responsive React control-plane UI, Docker/Compose, GitHub Actions CI/CD, and a live Vercel Services deployment.
- **What Was Verified:** `92/92` automated tests pass locally and on GitHub Actions with PostgreSQL 16; `npm audit` reports `0` vulnerabilities; `vite build` passes in `295ms`; secret scan scanned `43` files with `0` hits; live Vercel endpoints (`/`, `/api/v1/health`, `/api/v1/tools`, dry-run `POST /api/v1/runs`, `/api/v1/metrics`) all return valid responses; all 5 CI jobs pass green (`#52690221027`).
- **What Remains Incomplete:** Live external LLM provider wiring, chat-message-style tool-call loops, parallel dispatch, output token budget, auth/RBAC, durable external Postgres on Vercel, backend lockfile, UI screenshots, demo video, and the external Topic 1 stretch task.
