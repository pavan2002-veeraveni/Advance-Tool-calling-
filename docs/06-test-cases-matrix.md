# 06 — Formal QA Test Cases & Execution Matrix

**Total Automated Test Executions**: **92 / 92 PASSED** (`pytest -v` in `17.80s`, Python `3.13.15` / CI Python `3.11` + PostgreSQL 16)

## Suite Summary

| Test Module | Scope | Test Cases | Type | Status |
|---|---|---|---|---|
| `tests/test_assessment.py` | Topic 11 Tasks 1–5 core acceptance checks | 5 | Integration | PASS |
| `tests/test_qa_comprehensive.py` | Extended requirements, guardrails, API & CLI E2E | 15 | Integration / E2E / Concurrency | PASS |
| `tests/test_unit_contracts.py` | `ToolContract`, `ToolRegistry`, digest, builtin tools | 29 | Unit / Parametrized / Boundary | PASS |
| `tests/test_unit_rate_limiter.py` | `TokenBucketLimiter` refill, clock skew, isolation, race | 7 | Unit / Concurrency | PASS |
| `tests/test_unit_redaction.py` | `redact_payload` keys, casing, nesting, immutability | 19 | Unit / Security | PASS |
| `tests/test_unit_provider_and_config.py` | `DeterministicMockProvider` & `Settings` env overrides | 8 | Unit | PASS |
| `tests/test_unit_api_errors.py` | Pydantic `422`, `403`, `400`, timeout `422`, CORS headers | 9 | API Unit / Security | PASS |
| **Total** | **Full Application & Guardrails Coverage** | **92** | **Unit + Integration + E2E** | **92 / 92 PASS** |

## Structured Test Case Matrix

### Task 1 — Tool Contract & Builtin Tools

| TC ID | Scenario | Type | Expected Result | Automated Test | Status |
|---|---|---|---|---|---|
| TC-T1-001 | Builtin registry exposes all 3 required tools in order | Unit | Returns `lookup_customer_account`, `calculate_refund_quote`, `issue_refund_credit` | `test_builtin_registry_exposes_expected_tools` | PASS |
| TC-T1-002 | All tools declare complete contract metadata | Unit | Valid schemas, `side_effect`, `timeout_sec > 0`, `idempotency_required`, `rate_limit` | `test_task1_all_tools_declare_complete_contract` | PASS |
| TC-T1-003 | Unallowlisted tool lookup is denied | Negative | Raises `ToolContractError` | `test_unregistered_tool_raises_contract_error` | PASS |
| TC-T1-004 | Invalid contract bounds (`timeout <= 0`, `capacity < 1`, negative refill) | Boundary | `ToolRegistry.register()` raises `ToolContractError` | `test_register_rejects_invalid_contract_bounds` (5 cases) | PASS |
| TC-T1-005 | Zero refill rate accepted for fixed-quota tools | Boundary | Registers cleanly with `refill_rate_per_sec == 0.0` | `test_register_accepts_zero_refill_rate` | PASS |
| TC-T1-006 | Input schema rejects missing, short, wrong-type, extra args | Negative | Raises `ToolContractError` | `test_lookup_input_schema_rejects_invalid_payloads` (4 cases) | PASS |
| TC-T1-007 | Output validation quarantines non-dict values (`None`, `str`, `int`, `bool`, `list`) | Negative | Raises `ToolContractError` (`non-object output`) | `test_output_validation_quarantines_non_dict_values` (5 cases) | PASS |
| TC-T1-008 | Output validation quarantines missing required fields | Negative | Raises `ToolContractError` (`quarantined`) | `test_output_validation_quarantines_missing_required_field` | PASS |
| TC-T1-009 | Canonical SHA-256 digest invariant to key order, sensitive to mutation | Unit | Identical 64-char hex for reordered keys; distinct on change | `test_action_digest_is_canonical_and_collision_sensitive` | PASS |
| TC-T1-010 | Customer lookup returns defensive copy | Unit | Mutating returned dict does not mutate `CUSTOMER_DB` | `test_lookup_customer_account_returns_copy_not_reference` | PASS |
| TC-T1-011 | Unknown customer lookup fails explicitly | Negative | Raises `ValueError` | `test_lookup_customer_account_unknown_raises_value_error` | PASS |
| TC-T1-012 | Tier-adjusted refund quote math (gold 25%, standard 10%) | Unit | Exact rounded USD amount | `test_calculate_refund_quote_tier_rates` (4 cases) | PASS |
| TC-T1-013 | Refund credit appends sequential ledger IDs | Unit | `RF-0001`, `RF-0002` | `test_issue_refund_credit_appends_sequential_ids` | PASS |
| TC-T1-014 | Simulated transient failures succeed on 3rd attempt | Unit | 2 `TransientToolError`s then `status == "credited"` | `test_issue_refund_credit_transient_fault_simulation` | PASS |
| TC-T1-015 | Corrupt output never mutates `REFUND_LEDGER` | Negative | Ledger length stays `0` | `test_issue_refund_credit_corrupt_output_does_not_mutate_ledger` | PASS |

### Task 2 — Dry Run

| TC ID | Scenario | Type | Expected Result | Automated Test | Status |
|---|---|---|---|---|---|
| TC-T2-001 | Dry-run produces `SKIPPED_DRY_RUN` diff (`refund_amount=50.0`) with zero writes | Integration | `status == "succeeded"`, ledger `0` | `test_task2_dry_run_no_side_effects` | PASS |
| TC-T2-002 | Repeated dry runs with identical `idempotency_key` & re-execution | Integration | No `IntegrityError`; safe idempotent no-op | `test_task2_dry_run_idempotent_repeat_and_noop_reexecute` | PASS |
| TC-T2-003 | Over-budget or unknown-customer dry run fails safely | Negative | Raises exception, ledger stays `0` | `test_task2_dry_run_failure_path_no_side_effects` | PASS |

### Task 3 — Approval Gate & Idempotency

| TC ID | Scenario | Type | Expected Result | Automated Test | Status |
|---|---|---|---|---|---|
| TC-T3-001 | Unapproved write blocked; wrong digest blocked; exact digest succeeds once | Integration | Replay with same prefix leaves ledger at `1` | `test_task3_approval_gate_and_idempotency` | PASS |
| TC-T3-002 | Invalid decision string rejected; explicit rejection denies permanently | Negative | Raises `ValueError` / `ApprovalRequiredError`; ledger `0` | `test_task3_rejection_blocks_execution_and_terminal_protection` | PASS |
| TC-T3-003 | Approving unknown or succeeded run is blocked | Negative | Raises `ValueError` | `test_task3_cannot_approve_unknown_or_succeeded_run` | PASS |

### Task 4 — Rate Limits (Token Bucket)

| TC ID | Scenario | Type | Expected Result | Automated Test | Status |
|---|---|---|---|---|---|
| TC-T4-001 | Initial burst allows exact capacity then throttles | Unit | `3` allowed, 4th returns `allowed=False`, `retry_after=1.0` | `test_initial_burst_allows_exact_capacity_then_throttles` | PASS |
| TC-T4-002 | Fractional token refill computes exact `retry_after` | Unit | `0.25` accrued → `retry_after == 1.5s` | `test_fractional_refill_reports_accurate_retry_after` | PASS |
| TC-T4-003 | Backward clock skew never removes accrued tokens | Boundary | Continues allowing remaining capacity | `test_clock_moving_backward_never_removes_tokens` | PASS |
| TC-T4-004 | Idle refill never exceeds `capacity` | Boundary | Tokens capped at `capacity` | `test_refill_never_exceeds_bucket_capacity` | PASS |
| TC-T4-005 | Zero refill rate falls back to `60.0s` `retry_after` | Boundary | Returns `(False, 60.0, 0.0)` | `test_zero_refill_rate_returns_60s_retry_after_fallback` | PASS |
| TC-T4-006 | Per-tool isolation | Unit | Exhausting `write_tool` leaves `read_tool` unaffected | `test_buckets_are_isolated_per_tool` | PASS |
| TC-T4-007 | 25 concurrent threads racing on `capacity=4` bucket | Concurrency | Exact `4` allowed, `21` throttled | `test_concurrent_acquires_respect_exact_capacity` | PASS |
| TC-T4-008 | Deterministic refill + 20-thread race (`capacity=3`) | Concurrency | Exact `3` allowed, `17` throttled | `test_task4_refill_isolation_and_thread_safety` | PASS |

### Task 5 — Chained Tools, Planner & Config

| TC ID | Scenario | Type | Expected Result | Automated Test | Status |
|---|---|---|---|---|---|
| TC-T5-001 | Gold (`50.0`) and standard (`10.0`) 3-step binding data flow | Integration | `input_bindings` recorded in `tool_call` traces | `test_task5_data_flow_gold_and_standard_and_missing_binding` | PASS |
| TC-T5-002 | Missing upstream binding `$step_9.customer_id` | Negative | Raises `ToolContractError` | `test_task5_data_flow_gold_and_standard_and_missing_binding` | PASS |
| TC-T5-003 | Planner token estimation, 3-step graph, customer selection & fault flags | Unit | Exact step count, bindings, and keyword injection | `TestDeterministicMockProvider` (7 cases) | PASS |
| TC-T5-004 | `Settings` reads environment overrides cleanly | Unit | Env vars override defaults | `test_env_overrides_defaults` | PASS |

### Guardrails, Security, API & CLI

| TC ID | Scenario | Type | Expected Result | Automated Test | Status |
|---|---|---|---|---|---|
| TC-GR-001 | Exponential backoff doubling + exhaustion emits `tool_error` | Integration | Sleeps double; 2 retries + 1 final error | `test_guardrail_retry_exponential_backoff_and_exhaustion` | PASS |
| TC-GR-002 | Non-blocking timeout fires promptly (`< 1.5s` vs `2.0s` sleep) | Integration | Raises `ToolTimeoutError`, logs `tool_timeout` | `test_guardrail_timeout_returns_promptly_without_blocking` | PASS |
| TC-GR-003 | Redaction masks all 7 sensitive keys, mixed case & nesting without mutation | Security | `[REDACTED]`, leaves `tokens_used` untouched | `test_unit_redaction.py` (19 cases) | PASS |
| TC-GR-004 | Repo-wide scan detects zero hardcoded API keys | Security | `0` matches across `backend/` & `frontend/` | `test_guardrail_secret_redaction_and_repo_hygiene` | PASS |
| TC-API-001 | Full lifecycle, metrics (`success_rate_pct`), `404`/`400`/`422`/`429` (`Retry-After`) | Integration | Exact status codes & headers | `test_api_full_lifecycle_metrics_and_error_codes` | PASS |
| TC-API-002 | Goal length bounds (`""`, `"ab"`, `2001` chars) | Boundary | HTTP `422` with structured detail list | `test_create_run_validates_goal_length` (3 cases) | PASS |
| TC-API-003 | Approval request bounds (negative step, empty digest/actor) | Boundary | HTTP `422` | `test_approve_validates_request_bounds` (3 cases) | PASS |
| TC-API-004 | Reject → execute returns `403`; re-approve returns `400` | Negative | Enforces terminal denial | `test_reject_then_execute_returns_403_and_reapprove_returns_400` | PASS |
| TC-API-005 | Corrupt output & timeout return HTTP `422` | Negative | Clean `422` response | `test_corrupt_output_and_timeout_return_422` | PASS |
| TC-API-006 | CORS preflight never pairs wildcard origin with credentials | Security | `access-control-allow-credentials != "true"` | `test_cors_does_not_combine_wildcard_with_credentials` | PASS |
| TC-CLI-001 | CLI `--dry-run`, `--approve`, `--rate-limit-demo` subprocess E2E | E2E | Exit `0`, valid JSON / throttling output | `test_cli_modes_end_to_end` | PASS |
