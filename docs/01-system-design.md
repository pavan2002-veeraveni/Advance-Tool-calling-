# 01 — System Design & Architecture

## 1. High-Level Architecture

The application follows a clean, layered full-stack architecture separating **API transport**, **orchestration**, **domain policy**, **infrastructure persistence**, and **presentation**.

```mermaid
flowchart LR
    User["Operator / User"] --> UI["React + Vite Frontend (Port 5173)"]
    User --> CLI["CLI Runner (python -m app.cli)"]
    UI -->|REST JSON /api/v1| API["FastAPI Router (Port 8000)"]
    CLI --> Orch["RunOrchestrator"]
    API --> Orch

    Orch --> Provider["DeterministicMockProvider (Planner)"]
    Orch --> Registry["ToolRegistry & JSON Schema Contracts"]
    Orch --> Limiter["TokenBucketLimiter (Per-Tool)"]
    Orch --> Redact["Secret Redaction"]
    Orch --> DB[("PostgreSQL 16 / SQLite")]

    Registry --> T0["Step 0: lookup_customer_account (Read Only)"]
    Registry --> T1["Step 1: calculate_refund_quote (Read Only)"]
    Registry --> T2["Step 2: issue_refund_credit (Side Effect)"]
```

## 2. Execution Lifecycle Sequence

Below is the complete end-to-end flow for a **live 3-step chained refund workflow** requiring human approval before the side-effecting write executes.

```mermaid
sequenceDiagram
    actor Operator
    participant API as FastAPI / CLI
    participant Orch as RunOrchestrator
    participant Lim as TokenBucketLimiter
    participant Tools as Builtin Tools
    participant DB as Database

    Operator->>API: POST /runs (goal, dry_run=false)
    API->>Orch: create_and_plan_run()
    Orch->>Orch: Check token budget (<= 1000)
    Orch->>Orch: Generate 3-step plan & check step limit (<= 5)
    Orch->>DB: Persist Run (status=awaiting_approval) & model_plan trace
    API-->>Operator: Run plan JSON

    Operator->>API: POST /runs/{id}/execute
    API->>Orch: execute_run()
    Orch->>Lim: acquire("lookup_customer_account")
    Orch->>Tools: Step 0 lookup_customer_account(CUST-1001)
    Tools-->>Orch: validated output (gold, $200.0)
    Orch->>Lim: acquire("calculate_refund_quote")
    Orch->>Tools: Step 1 calculate_refund_quote($step_0 bindings)
    Tools-->>Orch: validated output (QT-INV-9001, $50.0)
    Orch->>Orch: Compute SHA-256 digest for Step 2 args
    Orch->>DB: Persist approval_check trace (status=blocked)
    Orch-->>Operator: status=awaiting_approval + required_digest

    Operator->>API: POST /runs/{id}/approve (step=2, action_digest)
    API->>Orch: record_approval(decision="approved")
    Orch->>DB: Persist ApprovalORM & approval_decision trace (status=ready)

    Operator->>API: POST /runs/{id}/execute
    API->>Orch: execute_run()
    Orch->>DB: Reuse cached Step 0 & Step 1 results
    Orch->>Orch: Verify exact digest match in approvals table
    Orch->>Orch: Check idempotency_key in tool_executions
    Orch->>Lim: acquire("issue_refund_credit")
    Orch->>Tools: Step 2 issue_refund_credit($step_1 bindings) with timeout & retry
    Tools-->>Orch: validated output (RF-0001, credited)
    Orch->>DB: Persist ToolExecutionORM, trace events & Run (status=succeeded)
    Orch-->>Operator: status=succeeded
```

## 3. Run State Machine

Terminal states (`succeeded`, `denied`) cannot be flipped back to `ready` via approval endpoints.

```mermaid
stateDiagram-v2
    [*] --> planned
    planned --> failed: Budget or step limit exceeded
    planned --> ready: Dry-run or read-only plan
    planned --> awaiting_approval: Plan contains side-effect step

    ready --> running: execute_run()
    running --> awaiting_approval: Side-effect step lacks exact SHA-256 approval
    running --> succeeded: All steps succeeded (or dry-run diff saved)
    running --> failed: Timeout, validation, rate limit, or exhausted retry

    awaiting_approval --> ready: approval_decision = approved
    awaiting_approval --> denied: approval_decision = rejected

    denied --> [*]
    succeeded --> [*]
```

## 4. Database Entity-Relationship Schema

Managed via SQLAlchemy ORM (`app/infrastructure/orm_models.py`) and Alembic migration `0001_initial_schema.py`. Works identically with **PostgreSQL 16** (Docker Compose & CI) and **SQLite** (local dev & tests).

```mermaid
erDiagram
    runs ||--o{ tool_executions : "records"
    runs ||--o{ approvals : "requires"
    runs ||--o{ trace_events : "emits"

    runs {
        string id PK
        text goal
        boolean dry_run
        string status
        int step_count
        int tokens_used
        json plan_json
        json diff_json
        datetime created_at
        datetime updated_at
        datetime finished_at
    }

    tool_executions {
        int id PK
        string run_id FK
        int step_index
        string tool_name
        string tool_version
        string action_digest
        string idempotency_key UK
        json arguments_json
        string status
        json result_json
        text error_message
        int attempt_count
        float duration_ms
        datetime created_at
    }

    approvals {
        int id PK
        string run_id FK
        int step_index
        string action_digest
        string decision
        string actor
        text note
        datetime created_at
    }

    trace_events {
        int id PK
        string run_id FK
        int sequence
        string event_type
        string tool_or_provider
        string status
        int attempt
        float duration_ms
        json payload_json
        datetime created_at
    }
```

## 5. Defense-in-Depth & Architectural Decisions

1. **Allowlist Registry**: Only tools explicitly registered in `ToolRegistry` can be planned or executed; unknown tools raise `ToolContractError`.
2. **Cryptographic Approval Binding**: Approvals bind to `SHA-256(canonical_json({tool, args}))`. Even a single-character argument change invalidates prior approval.
3. **Database-Enforced Idempotency**: `tool_executions.idempotency_key` carries a `UNIQUE` constraint (`uq_tool_executions_idempotency_key`). Re-running an approved workflow replays the prior succeeded output without duplicating side effects.
4. **Non-Blocking Timeouts**: Each tool call runs in an isolated worker thread; on `TimeoutError`, the executor shuts down with `wait=False, cancel_futures=True` so hanging downstream calls cannot stall the orchestrator.
5. **Dual-Side JSON Schema Validation**: Both input arguments and output payloads are validated against JSON Schema (`jsonschema.validate`). Non-dict or malformed tool outputs are immediately quarantined (`ToolContractError`) and never persisted or returned.
6. **Env-Only Credentials & Redaction**: Secrets are loaded solely via `pydantic-settings` environment variables. Trace events and stored tool payloads recursively pass through `redact_payload()`.
7. **Deterministic Mock Provider**: Defaults to `MODEL_PROVIDER=mock` so tests, CLI demos, CI pipelines, and reviewers reproduce identical results without paid API keys or flaky network dependencies.
8. **Production Container Hardening**:
   - Backend runs as non-root `appuser` (UID `10001`) using an isolated `/opt/venv`.
   - Frontend builds via `node:20-alpine` and serves static assets via `nginxinc/nginx-unprivileged:1.27-alpine` on port `5173`.
   - PostgreSQL 16 uses a persistent named volume (`pgdata`) and `service_healthy` startup ordering.
