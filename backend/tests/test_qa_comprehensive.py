import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import routes as api_routes
from app.domain.contracts import (
    ApprovalRequiredError,
    RateLimitConfig,
    RateLimitExceededError,
    ToolContract,
    ToolContractError,
    ToolRegistry,
    ToolTimeoutError,
    TransientToolError,
    compute_action_digest,
)
from app.domain.rate_limiter import TokenBucketLimiter
from app.domain.redaction import redact_payload
from app.infrastructure.database import Base, get_db
from app.infrastructure.orm_models import RunORM, ToolExecutionORM, TraceEventORM
from app.infrastructure.provider import DeterministicMockProvider
from app.main import app
from app.services.orchestrator import (
    BudgetExceededError,
    RunOrchestrator,
    StepLimitExceededError,
)
from app.tools.builtin_tools import (
    REFUND_LEDGER,
    TRANSIENT_FAIL_COUNTER,
    build_default_registry,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = BACKEND_ROOT.parent


@pytest.fixture
def env():
    REFUND_LEDGER.clear()
    TRANSIENT_FAIL_COUNTER.clear()
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    registry = build_default_registry()
    limiter = TokenBucketLimiter()
    sleeps: list[float] = []
    orch = RunOrchestrator(
        registry, limiter, DeterministicMockProvider(), sleeper=lambda s: sleeps.append(s)
    )
    yield db, registry, limiter, orch, sleeps
    db.close()


@pytest.fixture
def api_client(tmp_path):
    REFUND_LEDGER.clear()
    TRANSIENT_FAIL_COUNTER.clear()
    db_file = tmp_path / "api_test.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    # Fresh limiter per test so API tests are isolated
    fresh_limiter = TokenBucketLimiter()
    orig_limiter = api_routes.limiter
    orig_orch = api_routes.orchestrator
    api_routes.limiter = fresh_limiter
    api_routes.orchestrator = RunOrchestrator(
        registry=api_routes.registry, limiter=fresh_limiter, provider=api_routes.provider
    )
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    api_routes.limiter = orig_limiter
    api_routes.orchestrator = orig_orch


# ---------------------------------------------------------------------------
# Task 1 — Tool contract (schema, side_effect, timeout, idempotency, digest)
# ---------------------------------------------------------------------------
def test_task1_all_tools_declare_complete_contract(env):
    _, registry, _, _, _ = env
    tools = registry.list_all()
    assert len(tools) == 3
    names = {t.name for t in tools}
    assert names == {"lookup_customer_account", "calculate_refund_quote", "issue_refund_credit"}
    for t in tools:
        assert t.version
        assert t.description
        assert isinstance(t.input_schema, dict) and t.input_schema.get("type") == "object"
        assert isinstance(t.output_schema, dict) and t.output_schema.get("type") == "object"
        assert isinstance(t.side_effect, bool)
        assert t.timeout_sec > 0
        assert isinstance(t.idempotency_required, bool)
        assert t.rate_limit.capacity >= 1 and t.rate_limit.refill_rate_per_sec > 0


def test_task1_input_and_output_validation_and_quarantine(env):
    _, registry, _, _, _ = env
    tool = registry.get("calculate_refund_quote")

    # Success
    tool.validate_input(
        {"customer_id": "CUST-1001", "invoice_id": "INV-1", "invoice_amount": 100.0, "tier": "gold"}
    )
    out = {
        "quote_id": "QT-1",
        "customer_id": "CUST-1001",
        "invoice_id": "INV-1",
        "refund_amount": 25.0,
        "currency": "USD",
    }
    assert tool.validate_output(out) == out

    # Failure: invalid enum / extra property / missing field
    with pytest.raises(ToolContractError):
        tool.validate_input(
            {"customer_id": "CUST-1001", "invoice_id": "INV-1", "invoice_amount": 100.0, "tier": "platinum"}
        )
    with pytest.raises(ToolContractError):
        tool.validate_input(
            {
                "customer_id": "CUST-1001",
                "invoice_id": "INV-1",
                "invoice_amount": 100.0,
                "tier": "gold",
                "unexpected": True,
            }
        )

    # Failure: quarantined invalid & non-dict outputs
    with pytest.raises(ToolContractError, match="quarantined"):
        tool.validate_output({"quote_id": "QT-1"})
    with pytest.raises(ToolContractError, match="non-object"):
        tool.validate_output(["not", "a", "dict"])
    with pytest.raises(ToolContractError, match="non-object"):
        tool.validate_output("raw string")


def test_task1_canonical_action_digest_determinism():
    d1 = compute_action_digest("issue_refund_credit", {"a": 1, "b": 2})
    d2 = compute_action_digest("issue_refund_credit", {"b": 2, "a": 1})
    d3 = compute_action_digest("issue_refund_credit", {"a": 1, "b": 3})
    assert len(d1) == 64
    assert d1 == d2
    assert d1 != d3


def test_task1_registry_rejects_invalid_contract_metadata():
    reg = ToolRegistry()
    base = dict(
        name="bad_tool",
        version="1.0.0",
        description="Invalid contract test",
        fn=lambda: {},
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    )
    with pytest.raises(ToolContractError, match="timeout_sec"):
        reg.register(ToolContract(**base, timeout_sec=0.0))
    with pytest.raises(ToolContractError, match="capacity"):
        reg.register(ToolContract(**base, timeout_sec=1.0, rate_limit=RateLimitConfig(capacity=0, refill_rate_per_sec=1.0)))
    with pytest.raises(ToolContractError, match="refill_rate_per_sec"):
        reg.register(ToolContract(**base, timeout_sec=1.0, rate_limit=RateLimitConfig(capacity=1, refill_rate_per_sec=-0.5)))


# ---------------------------------------------------------------------------
# Task 2 — Dry run
# ---------------------------------------------------------------------------
def test_task2_dry_run_idempotent_repeat_and_noop_reexecute(env):
    db, _, _, orch, _ = env
    run1 = orch.create_and_plan_run(
        db, "Process refund for CUST-1001", dry_run=True, idempotency_prefix="dry-key"
    )
    run2 = orch.create_and_plan_run(
        db, "Process refund for CUST-1001", dry_run=True, idempotency_prefix="dry-key"
    )
    assert run1.status == "succeeded" and run2.status == "succeeded"
    assert len(REFUND_LEDGER) == 0
    assert run1.diff_json[0]["effect"] == "SKIPPED_DRY_RUN"
    assert run1.diff_json[0]["proposed_args"]["refund_amount"] == 50.0
    assert run2.diff_json[0]["action_digest"] == run1.diff_json[0]["action_digest"]

    # Re-executing completed dry-run is a safe no-op
    again = orch.execute_run(db, run1.id)
    assert again.status == "succeeded"
    assert len(REFUND_LEDGER) == 0


def test_task2_dry_run_failure_path_no_side_effects(env):
    db, _, _, orch, _ = env
    # Over-budget dry run fails without side effects
    with pytest.raises(BudgetExceededError):
        orch.create_and_plan_run(db, "word " * 800, dry_run=True)
    assert len(REFUND_LEDGER) == 0

    # Dry run referencing unknown customer fails cleanly with 0 ledger entries
    run = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=False)
    # Manually tamper plan to non-existent customer and mark dry_run
    run.dry_run = True
    plan = list(run.plan_json)
    plan[0] = {**plan[0], "arguments": {"customer_id": "CUST-9999"}}
    run.plan_json = plan
    db.commit()
    with pytest.raises(ValueError, match="not found"):
        orch.execute_run(db, run.id)
    assert len(REFUND_LEDGER) == 0


# ---------------------------------------------------------------------------
# Task 3 — Approval gate & rejection/validation edge cases
# ---------------------------------------------------------------------------
def test_task3_rejection_blocks_execution_and_terminal_protection(env):
    db, _, _, orch, _ = env
    run = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=False)
    run = orch.execute_run(db, run.id)
    assert run.status == "awaiting_approval"

    blocked = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="approval_check").first()
    digest = blocked.payload_json["required_digest"]

    # Invalid decision rejected
    with pytest.raises(ValueError, match="Invalid approval decision"):
        orch.record_approval(db, run.id, 2, digest, "maybe", "qa_user")

    # Explicit rejection
    orch.record_approval(db, run.id, 2, digest, "rejected", "qa_user", "suspicious refund")
    db.refresh(run)
    assert run.status == "denied"
    assert len(REFUND_LEDGER) == 0

    # Executing denied run fails
    with pytest.raises(ApprovalRequiredError):
        orch.execute_run(db, run.id)

    # Cannot flip denied run back to approved
    with pytest.raises(ValueError, match="terminal status"):
        orch.record_approval(db, run.id, 2, digest, "approved", "qa_user")

    decisions = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="approval_decision").all()
    assert len(decisions) == 1 and decisions[0].status == "rejected"


def test_task3_cannot_approve_unknown_or_succeeded_run(env):
    db, _, _, orch, _ = env
    with pytest.raises(ValueError, match="not found"):
        orch.record_approval(db, "run_missing", 0, "abc", "approved", "qa_user")

    run = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=True)
    assert run.status == "succeeded"
    with pytest.raises(ValueError, match="terminal status"):
        orch.record_approval(db, run.id, 2, "abc", "approved", "qa_user")


# ---------------------------------------------------------------------------
# Task 4 — Rate limits (refill, per-tool isolation, concurrency)
# ---------------------------------------------------------------------------
def test_task4_refill_isolation_and_thread_safety():
    now = [100.0]
    limiter = TokenBucketLimiter(clock=lambda: now[0])
    write_cfg = RateLimitConfig(capacity=2, refill_rate_per_sec=0.5)  # 1 token every 2s
    read_cfg = RateLimitConfig(capacity=2, refill_rate_per_sec=1.0)

    assert limiter.acquire("issue_refund_credit", write_cfg) == (True, 0.0, 1.0)
    assert limiter.acquire("issue_refund_credit", write_cfg) == (True, 0.0, 0.0)
    allowed, retry_after, remaining = limiter.acquire("issue_refund_credit", write_cfg)
    assert allowed is False and retry_after == 2.0 and remaining == 0.0

    # Per-tool isolation: read tool is unaffected
    assert limiter.acquire("lookup_customer_account", read_cfg)[0] is True

    # Deterministic refill after 2.0 seconds -> exactly 1 token
    now[0] += 2.0
    assert limiter.acquire("issue_refund_credit", write_cfg)[0] is True
    assert limiter.acquire("issue_refund_credit", write_cfg)[0] is False

    # Cap at capacity even after long idle time
    now[0] += 100.0
    limiter.acquire("issue_refund_credit", write_cfg)
    assert limiter.snapshot()["issue_refund_credit"]["tokens"] == 1.0

    # Concurrency test: 20 threads racing on capacity=3
    conc_limiter = TokenBucketLimiter(clock=lambda: 0.0)
    conc_cfg = RateLimitConfig(capacity=3, refill_rate_per_sec=0.1)
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: conc_limiter.acquire("write_op", conc_cfg)[0], range(20)))
    assert sum(results) == 3
    assert results.count(False) == 17


# ---------------------------------------------------------------------------
# Task 5 — Chained tools & data flow
# ---------------------------------------------------------------------------
def test_task5_data_flow_gold_and_standard_and_missing_binding(env):
    db, _, _, orch, _ = env
    for goal, expected_amount in [
        ("Process refund for CUST-1001", 50.0),  # gold: 25% of 200
        ("Process refund for CUST-2002", 10.0),  # standard: 10% of 100
    ]:
        run = orch.create_and_plan_run(db, goal, dry_run=False)
        run = orch.execute_run(db, run.id)
        blocked = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="approval_check").first()
        orch.record_approval(db, run.id, 2, blocked.payload_json["required_digest"], "approved", "qa")
        run = orch.execute_run(db, run.id)
        assert run.status == "succeeded"

        calls = (
            db.query(TraceEventORM)
            .filter_by(run_id=run.id, event_type="tool_call")
            .order_by(TraceEventORM.sequence.asc())
            .all()
        )
        assert [c.tool_or_provider for c in calls] == [
            "lookup_customer_account",
            "calculate_refund_quote",
            "issue_refund_credit",
        ]
        # Verify explicit upstream data-flow bindings in trace
        assert "$step_0.tier" in calls[1].payload_json["input_bindings"].values()
        assert "$step_1.refund_amount" in calls[2].payload_json["input_bindings"].values()
        assert calls[2].payload_json["output"]["refund_amount"] == expected_amount

    # Failure case: missing upstream binding raises ToolContractError
    bad_run = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=True)
    bad_run.status = "ready"
    bad_plan = list(bad_run.plan_json)
    bad_plan[1] = {**bad_plan[1], "input_bindings": {"customer_id": "$step_9.customer_id"}}
    bad_run.plan_json = bad_plan
    db.commit()
    with pytest.raises(ToolContractError, match="Missing upstream output"):
        orch.execute_run(db, bad_run.id)


# ---------------------------------------------------------------------------
# Guardrails: backoff schedule, exhaustion, non-blocking timeout, redaction
# ---------------------------------------------------------------------------
def test_guardrail_retry_exponential_backoff_and_exhaustion(env):
    db, _, _, orch, sleeps = env
    run = orch.create_and_plan_run(db, "Process refund for CUST-1001 transient", dry_run=False)
    run = orch.execute_run(db, run.id)
    blocked = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="approval_check").first()
    orch.record_approval(db, run.id, 2, blocked.payload_json["required_digest"], "approved", "qa")
    run = orch.execute_run(db, run.id)
    assert run.status == "succeeded"
    assert len(sleeps) == 2
    assert sleeps[1] == pytest.approx(sleeps[0] * 2)

    # Exhaustion path: 3 transient failures > max_retry_attempts (3)
    sleeps.clear()
    run_ex = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=False)
    plan = list(run_ex.plan_json)
    plan[2] = {**plan[2], "arguments": {"simulate_transient_failures": 5}}
    run_ex.plan_json = plan
    db.commit()
    run_ex = orch.execute_run(db, run_ex.id)
    blk = db.query(TraceEventORM).filter_by(run_id=run_ex.id, event_type="approval_check").first()
    orch.record_approval(db, run_ex.id, 2, blk.payload_json["required_digest"], "approved", "qa")
    with pytest.raises(TransientToolError):
        orch.execute_run(db, run_ex.id)
    retries = db.query(TraceEventORM).filter_by(run_id=run_ex.id, event_type="tool_retry").all()
    errors = db.query(TraceEventORM).filter_by(run_id=run_ex.id, event_type="tool_error").all()
    assert len(retries) == 2
    assert len(errors) == 1
    assert "Retries exhausted" in errors[0].payload_json["error"]


def test_guardrail_timeout_returns_promptly_without_blocking(env):
    db, _, _, orch, _ = env
    run_to = orch.create_and_plan_run(db, "Process refund for CUST-2002 timeout", dry_run=False)
    run_to = orch.execute_run(db, run_to.id)
    blk = db.query(TraceEventORM).filter_by(run_id=run_to.id, event_type="approval_check").first()
    orch.record_approval(db, run_to.id, 2, blk.payload_json["required_digest"], "approved", "qa")

    t0 = time.perf_counter()
    with pytest.raises(ToolTimeoutError):
        orch.execute_run(db, run_to.id)
    elapsed = time.perf_counter() - t0
    # tool timeout is 1.0s while sleep is 2.0s -> must NOT block for 2.0s
    assert elapsed < 1.5, f"Timeout blocked caller for {elapsed:.2f}s (expected < 1.5s)"

    to_events = db.query(TraceEventORM).filter_by(run_id=run_to.id, event_type="tool_timeout").all()
    assert len(to_events) == 1


def test_guardrail_secret_redaction_and_repo_hygiene():
    payload = {
        "api_key": "sk-secret",
        "nested": {"Authorization": "Bearer xyz", "items": [{"credit_card": "4111-1111"}]},
        "safe": "hello",
    }
    redacted = redact_payload(payload)
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["Authorization"] == "[REDACTED]"
    assert redacted["nested"]["items"][0]["credit_card"] == "[REDACTED]"
    assert redacted["safe"] == "hello"

    pattern = re.compile(r"sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{35}")
    skip_dirs = {"node_modules", ".venv", "dist", "__pycache__", ".pytest_cache"}
    for sub in ("backend", "frontend"):
        base = APP_ROOT / sub
        for path in base.rglob("*"):
            if any(part in skip_dirs for part in path.parts) or not path.is_file():
                continue
            if path.suffix in {".db", ".sqlite", ".pyc", ".png", ".ico"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert not pattern.search(text), f"Potential secret found in {path}"


# ---------------------------------------------------------------------------
# REST API Integration Tests
# ---------------------------------------------------------------------------
def test_api_full_lifecycle_metrics_and_error_codes(api_client):
    assert api_client.get("/api/v1/health").json() == {"status": "ok"}

    tools = api_client.get("/api/v1/tools").json()
    assert len(tools) == 3
    detail = api_client.get("/api/v1/tools/issue_refund_credit").json()
    assert detail["idempotency_required"] is True
    assert detail["rate_limit"]["capacity"] == 2
    assert api_client.get("/api/v1/tools/nonexistent").status_code == 404

    # 404s for unknown runs
    assert api_client.get("/api/v1/runs/missing").status_code == 404
    assert api_client.get("/api/v1/runs/missing/trace").status_code == 404
    assert (
        api_client.post("/api/v1/runs/missing/approve", json={"step_index": 2, "action_digest": "x"}).status_code
        == 404
    )
    assert api_client.post("/api/v1/runs/missing/execute").status_code == 404

    # Dry-run repeated with same idempotency_key
    d1 = api_client.post(
        "/api/v1/runs",
        json={"goal": "Process refund for CUST-1001", "dry_run": True, "idempotency_key": "api-dry"},
    )
    d2 = api_client.post(
        "/api/v1/runs",
        json={"goal": "Process refund for CUST-1001", "dry_run": True, "idempotency_key": "api-dry"},
    )
    assert d1.status_code == 200 and d2.status_code == 200
    assert d1.json()["diff"][0]["effect"] == "SKIPPED_DRY_RUN"

    # Approval lifecycle
    created = api_client.post("/api/v1/runs", json={"goal": "Process refund for CUST-1001", "dry_run": False})
    run_id = created.json()["id"]
    exec1 = api_client.post(f"/api/v1/runs/{run_id}/execute")
    assert exec1.status_code == 200 and exec1.json()["status"] == "awaiting_approval"

    trace = api_client.get(f"/api/v1/runs/{run_id}/trace").json()
    digest = next(e for e in trace if e["event_type"] == "approval_check")["payload"]["required_digest"]

    assert (
        api_client.post(
            f"/api/v1/runs/{run_id}/approve",
            json={"step_index": 2, "action_digest": digest, "actor": "api_qa"},
        ).status_code
        == 200
    )
    exec2 = api_client.post(f"/api/v1/runs/{run_id}/execute")
    assert exec2.status_code == 200 and exec2.json()["status"] == "succeeded"

    # Guardrail HTTP errors: step limit (400), token budget (400), and schema max_length (422)
    assert api_client.post("/api/v1/runs", json={"goal": "too many steps"}).status_code == 400
    assert api_client.post("/api/v1/runs", json={"goal": "a " * 600}).status_code == 400
    assert api_client.post("/api/v1/runs", json={"goal": "word " * 800}).status_code == 422

    # Metrics snapshot
    metrics = api_client.get("/api/v1/metrics").json()
    assert metrics["total_runs"] >= 4
    assert metrics["tool_calls"] >= 7
    assert "avg_tool_latency_ms" in metrics
    assert "success_rate_pct" in metrics and 0 <= metrics["success_rate_pct"] <= 100
    assert "issue_refund_credit" in metrics["rate_limit_buckets"]

    # Trigger HTTP 429 rate-limit response with Retry-After header
    # (1 token already used above; run 2nd to exhaust, 3rd to hit 429)
    statuses = []
    retry_after_header = None
    for _ in range(2):
        r = api_client.post("/api/v1/runs", json={"goal": "Process refund for CUST-1001", "dry_run": False})
        rid = r.json()["id"]
        api_client.post(f"/api/v1/runs/{rid}/execute")
        tr = api_client.get(f"/api/v1/runs/{rid}/trace").json()
        dg = next(e for e in tr if e["event_type"] == "approval_check")["payload"]["required_digest"]
        api_client.post(f"/api/v1/runs/{rid}/approve", json={"step_index": 2, "action_digest": dg})
        res = api_client.post(f"/api/v1/runs/{rid}/execute")
        statuses.append(res.status_code)
        if res.status_code == 429:
            retry_after_header = res.headers.get("Retry-After")
    assert statuses == [200, 429]
    assert retry_after_header is not None and float(retry_after_header) > 0


# ---------------------------------------------------------------------------
# CLI End-to-End Subprocess Verification
# ---------------------------------------------------------------------------
def test_cli_modes_end_to_end(tmp_path):
    db_file = tmp_path / "cli_test.db"
    env_vars = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}"}

    r_dry = subprocess.run(
        [sys.executable, "-m", "app.cli", "--dry-run"],
        cwd=str(BACKEND_ROOT),
        env=env_vars,
        capture_output=True,
        text=True,
        check=True,
    )
    dry_data = json.loads(r_dry.stdout)
    assert dry_data["dry_run"] is True and dry_data["status"] == "succeeded"
    assert dry_data["refund_ledger_count"] == 0
    assert dry_data["diff"][0]["effect"] == "SKIPPED_DRY_RUN"

    r_app = subprocess.run(
        [sys.executable, "-m", "app.cli", "--approve"],
        cwd=str(BACKEND_ROOT),
        env=env_vars,
        capture_output=True,
        text=True,
        check=True,
    )
    app_data = json.loads(r_app.stdout)
    assert app_data["dry_run"] is False and app_data["status"] == "succeeded"
    assert app_data["refund_ledger_count"] == 1

    r_rl = subprocess.run(
        [sys.executable, "-m", "app.cli", "--rate-limit-demo"],
        cwd=str(BACKEND_ROOT),
        env=env_vars,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "allowed=True" in r_rl.stdout
    assert "allowed=False" in r_rl.stdout
    assert "retry_after=" in r_rl.stdout
