# 03 — Implementation Details

## 1. Task 1 — Tool Contract

Every tool registered in `backend/app/tools/builtin_tools.py` is wrapped in a `ToolContract` dataclass (`backend/app/domain/contracts.py`) declaring:

- `name`, `version`, `description`, and executable callable `fn`
- `input_schema` and `output_schema` (Draft JSON Schema objects with `additionalProperties: false` on inputs)
- `side_effect: bool` — marks state-mutating tools that require dry-run skipping and approval gates
- `timeout_sec: float` — per-call wall-clock execution limit
- `idempotency_required: bool` — enforces replay protection via persistent unique keys
- `rate_limit: RateLimitConfig` — per-tool `capacity` and `refill_rate_per_sec`

### Registered Tools

| Tool Name | Version | Side Effect | Timeout | Idempotency | Rate Limit | Purpose |
|---|---|---|---|---|---|---|
| `lookup_customer_account` | `1.0.0` | `false` | `2.0s` | `false` | 5 cap / 1.0/s | Reads customer profile, loyalty tier & last invoice |
| `calculate_refund_quote` | `1.0.0` | `false` | `2.0s` | `false` | 5 cap / 1.0/s | Computes refund (`25%` gold, `10%` standard) |
| `issue_refund_credit` | `1.0.0` | `true` | `1.0s` | `true` | 2 cap / 0.5/s | Appends refund credit entry to `REFUND_LEDGER` |

## 2. Task 2 — Dry Run Mode

Triggered via CLI (`--dry-run`), API (`"dry_run": true`), or UI **Dry-Run Mode** toggle switch:

- Executes the full plan validation and **all read-only steps** (`lookup_customer_account`, `calculate_refund_quote`) so the downstream proposed refund amount (`$50.0` for `CUST-1001`) is genuinely computed.
- Intercepts every `side_effect=True` step, skips execution, records a `dry_run_skip` trace event, and produces a structured `diff` entry containing:
  - `step_index`, `tool_name`, `action_digest`, `effect: "SKIPPED_DRY_RUN"`, and `proposed_args`.
- Uses scoped idempotency keys (`dry:{run_id}:step_{idx}:{tool_name}`) so repeated dry runs with the same caller `idempotency_key` never collide.
- Re-calling `execute_run()` on an already-succeeded dry run is a safe idempotent no-op.

## 3. Task 3 — Approval Gate & Idempotency

For any live (`dry_run=False`) step where `contract.side_effect=True`:

1. Computes canonical digest:
   ```python
   canonical = json.dumps({"tool": tool_name, "args": args}, sort_keys=True, separators=(",", ":"))
   digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
   ```
2. Checks the `approvals` table for a record matching `(run_id, step_index, action_digest, decision="approved")`.
3. If absent, transitions `run.status = "awaiting_approval"`, logs `approval_check` (`status="blocked"`) with `required_digest` and `args`, commits completed read-only steps, and returns without mutating state.
4. `record_approval()` strictly validates `decision in {"approved", "rejected"}`, rejects transitions on terminal runs (`succeeded`, `denied`), records the decision in `approvals` and `trace_events` (`approval_decision`), and sets status to `ready` or `denied`.
5. After approval, `execute_run()` resumes seamlessly:
   - Steps 0 and 1 reuse their persisted `ToolExecutionORM` outputs (preventing duplicate inserts and wasted rate-limit tokens).
   - Step 2 checks `tool_executions.idempotency_key` (enforced by a DB `UNIQUE` constraint). Replays with the same `idempotency_prefix` log `idempotency_hit` (`status="replayed"`) and never double-credit `REFUND_LEDGER`.

## 4. Task 4 — Per-Tool Token-Bucket Rate Limiter

Implemented in `backend/app/domain/rate_limiter.py`:

- Thread-safe via `threading.Lock()` (verified under 20 concurrent threads racing on a `capacity=3` bucket).
- Uses an injectable monotonic `clock` (enabling deterministic unit testing without flaky sleeps).
- Refills continuously: `tokens = min(capacity, tokens + elapsed * refill_rate_per_sec)`.
- When `tokens >= 1.0`, consumes 1 token and returns `(True, 0.0, remaining)`.
- When empty, computes `retry_after = (1.0 - tokens) / refill_rate_per_sec`, returns `(False, retry_after, remaining)`, logs `rate_limit` (`status="throttled"`), and the API returns **HTTP 429** with header `Retry-After: <seconds>`.

## 5. Task 5 — Chained Tools & Data Flow

`DeterministicMockProvider.plan()` produces a 3-step dependent chain using explicit `$step_N.field` bindings:

```text
Step 0: lookup_customer_account(customer_id="CUST-1001")
          └── outputs: customer_id, name, tier ("gold"), last_invoice_id ("INV-9001"), last_invoice_amount (200.0)
                    │
Step 1: calculate_refund_quote(
          customer_id="$step_0.customer_id",
          invoice_id="$step_0.last_invoice_id",
          invoice_amount="$step_0.last_invoice_amount",
          tier="$step_0.tier"
        )
          └── outputs: quote_id ("QT-INV-9001"), customer_id, invoice_id, refund_amount (50.0), currency ("USD")
                    │
Step 2: issue_refund_credit(
          quote_id="$step_1.quote_id",
          customer_id="$step_1.customer_id",
          refund_amount="$step_1.refund_amount",
          currency="$step_1.currency"
        )
          └── outputs: refund_id ("RF-0001"), status ("credited")
```

Every `tool_call` trace event records `input_bindings`, resolved `args`, and validated `output`, making data lineage completely auditable.

## 6. Guardrails Implementation Summary

| Guardrail | Default | Mechanism | Failure Signal |
|---|---|---|---|
| **Step Limit** | `MAX_STEPS_PER_RUN=5` | Checked after planning | `StepLimitExceededError` (HTTP `400`), `step_limit_check` trace |
| **Token Budget** | `TOKEN_BUDGET_PER_RUN=1000` | Estimated pre-plan | `BudgetExceededError` (HTTP `400`), `budget_check` trace |
| **Timeout** | `1.0s` write / `2.0s` read | Isolated `ThreadPoolExecutor` + `shutdown(wait=False, cancel_futures=True)` | `ToolTimeoutError` (HTTP `422`), `tool_timeout` trace |
| **Retry** | `MAX_RETRY_ATTEMPTS=3`, base `0.05s` | Exponential backoff (`base * 2^(attempt-1)`) only on `TransientToolError` | `tool_retry` trace per retry, `tool_error` on exhaustion |
| **Validation** | Draft JSON Schema | Input & output validation; non-dict/invalid outputs quarantined | `ToolContractError` (HTTP `422`), not persisted |
| **Secret Hygiene** | Env-only keys | `pydantic-settings` + recursive `redact_payload()` | `[REDACTED]` in DB/traces; regex scan in CI |

## 7. REST API Specification (`/api/v1`)

| Method | Path | Purpose | Status Codes |
|---|---|---|---|
| `GET` | `/health` | Liveness check returning `{"status": "ok"}` | `200` |
| `GET` | `/tools` | Lists all registered tool contracts with rate limits & schemas | `200` |
| `GET` | `/tools/{name}` | Full contract detail for a single tool | `200`, `404` |
| `POST` | `/runs` | Creates & plans a run (auto-executes if `dry_run=true`) | `200`, `400`, `422`, `429` |
| `GET` | `/runs` | Lists up to 50 recent runs (newest first) | `200` |
| `GET` | `/runs/{run_id}` | Returns run metadata, plan, diff & executions | `200`, `404` |
| `GET` | `/runs/{run_id}/trace` | Ordered trace event list for a run | `200`, `404` |
| `POST` | `/runs/{run_id}/approve` | Records human approval bound to `step_index` & `action_digest` | `200`, `400`, `404` |
| `POST` | `/runs/{run_id}/reject` | Records rejection and transitions run to terminal `denied` | `200`, `400`, `404` |
| `POST` | `/runs/{run_id}/execute` | Executes eligible steps (resumes after approval) | `200`, `403`, `404`, `422`, `429` |
| `GET` | `/metrics` | Counts (`total_runs`, `tool_calls`, `retries`, `throttles`, `failures`), `success_rate_pct`, `avg_tool_latency_ms`, `rate_limit_buckets` | `200` |

## 8. Environment Variables (`.env.example`)

| Variable | Default (`config.py`) | Docker Compose (`.env.example`) |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./advanced_tools.db` | `postgresql+psycopg://postgres:postgres@db:5432/advanced_tools` |
| `MODEL_PROVIDER` | `mock` | `mock` |
| `EXTERNAL_LLM_API_KEY` | `""` | `""` |
| `EXTERNAL_LLM_BASE_URL` | `""` | `""` |
| `MAX_STEPS_PER_RUN` | `5` | `5` |
| `TOKEN_BUDGET_PER_RUN` | `1000` | `1000` |
| `DEFAULT_TOOL_TIMEOUT_SEC` | `5.0` | `5.0` |
| `MAX_RETRY_ATTEMPTS` | `3` | `3` |
| `RETRY_BASE_DELAY_SEC` | `0.05` | `0.1` |
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` (client fallback) | `http://localhost:8000/api/v1` |

## 9. Frontend UI & CSS Design System

Built in `frontend/src/styles.css` and `frontend/src/App.tsx` with zero external UI library dependencies:

- **Design Tokens**: CSS custom properties for typography (`Inter` + `JetBrains Mono`), indigo primary accent, semantic emerald/amber/rose/sky states, layered shadows, and responsive breakpoints (`1024px`, `640px`).
- **5 Dedicated Views**:
  1. **Runs** — Goal composer, 6 one-click scenario chips, Dry-Run toggle switch, and clickable Recent Runs history.
  2. **Plan & Approval** — Run header with copyable ID, prominent approval gate card showing readable arguments + copyable SHA-256 digest, connected 3-step pipeline cards with upstream binding chips, and Dry-Run diff table.
  3. **Trace** — Color-coded vertical audit timeline with category filters and Raw JSON toggle.
  4. **Tool Contracts** — Schema cards showing side-effect/idempotency badges, timeouts, burst/refill specs, and collapsible JSON schemas.
  5. **Metrics** — Live animated token-bucket gauges plus raw `/api/v1/metrics` telemetry output.
