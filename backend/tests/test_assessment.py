import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.domain.contracts import (
    ToolContractError,
    ToolTimeoutError,
)
from app.domain.rate_limiter import TokenBucketLimiter
from app.infrastructure.database import Base
from app.infrastructure.orm_models import TraceEventORM
from app.infrastructure.provider import DeterministicMockProvider
from app.services.orchestrator import (
    BudgetExceededError,
    RunOrchestrator,
    StepLimitExceededError,
)
from app.tools.builtin_tools import REFUND_LEDGER, TRANSIENT_FAIL_COUNTER, build_default_registry


@pytest.fixture
def ctx():
    REFUND_LEDGER.clear()
    TRANSIENT_FAIL_COUNTER.clear()
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    registry = build_default_registry()
    limiter = TokenBucketLimiter()
    orch = RunOrchestrator(registry, limiter, DeterministicMockProvider(), sleeper=lambda _: None)
    yield db, registry, limiter, orch
    db.close()


def test_task1_tool_contract_validation(ctx):
    _, registry, _, _ = ctx
    tool = registry.get("lookup_customer_account")
    tool.validate_input({"customer_id": "CUST-1001"})
    with pytest.raises(ToolContractError):
        tool.validate_input({"customer_id": "X"})
    with pytest.raises(ToolContractError):
        registry.get("unregistered_shell_exec")


def test_task2_dry_run_no_side_effects(ctx):
    db, _, _, orch = ctx
    run = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=True)
    assert run.status == "succeeded"
    assert len(REFUND_LEDGER) == 0
    assert len(run.diff_json) == 1
    assert run.diff_json[0]["effect"] == "SKIPPED_DRY_RUN"
    assert run.diff_json[0]["proposed_args"]["refund_amount"] == 50.0


def test_task3_approval_gate_and_idempotency(ctx):
    db, _, _, orch = ctx
    run = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=False, idempotency_prefix="req-1")
    run = orch.execute_run(db, run.id)
    assert run.status == "awaiting_approval"
    assert len(REFUND_LEDGER) == 0

    blocked = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="approval_check").first()
    digest = blocked.payload_json["required_digest"]

    orch.record_approval(db, run.id, 2, "wrong_digest", "approved", "tester")
    run = orch.execute_run(db, run.id)
    assert run.status == "awaiting_approval"

    orch.record_approval(db, run.id, 2, digest, "approved", "tester")
    run = orch.execute_run(db, run.id)
    assert run.status == "succeeded"
    assert len(REFUND_LEDGER) == 1

    run2 = orch.create_and_plan_run(db, "Process refund for CUST-1001", dry_run=False, idempotency_prefix="req-1")
    orch.record_approval(db, run2.id, 2, digest, "approved", "tester")
    run2 = orch.execute_run(db, run2.id)
    assert run2.status == "succeeded"
    assert len(REFUND_LEDGER) == 1


def test_task4_rate_limit_throttling(ctx):
    _, registry, limiter, _ = ctx
    contract = registry.get("issue_refund_credit")
    assert limiter.acquire(contract.name, contract.rate_limit)[0] is True
    assert limiter.acquire(contract.name, contract.rate_limit)[0] is True
    allowed, retry_after, _ = limiter.acquire(contract.name, contract.rate_limit)
    assert allowed is False
    assert retry_after > 0


def test_task5_chained_retry_and_guardrails(ctx):
    db, registry, _, orch = ctx

    run = orch.create_and_plan_run(db, "Process refund for CUST-1001 transient", dry_run=False)
    run = orch.execute_run(db, run.id)
    blocked = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="approval_check").first()
    orch.record_approval(db, run.id, 2, blocked.payload_json["required_digest"], "approved", "tester")
    run = orch.execute_run(db, run.id)
    assert run.status == "succeeded"
    retries = db.query(TraceEventORM).filter_by(run_id=run.id, event_type="tool_retry").all()
    assert len(retries) == 2

    with pytest.raises(StepLimitExceededError):
        orch.create_and_plan_run(db, "Run too many steps")

    with pytest.raises(BudgetExceededError):
        orch.create_and_plan_run(db, "word " * 800)

    run_bad = orch.create_and_plan_run(db, "Process refund for CUST-1001 corrupt", dry_run=False)
    run_bad = orch.execute_run(db, run_bad.id)
    blocked_bad = db.query(TraceEventORM).filter_by(run_id=run_bad.id, event_type="approval_check").first()
    orch.record_approval(db, run_bad.id, 2, blocked_bad.payload_json["required_digest"], "approved", "tester")
    with pytest.raises(ToolContractError):
        orch.execute_run(db, run_bad.id)

    orch_to = RunOrchestrator(registry, TokenBucketLimiter(), DeterministicMockProvider(), sleeper=lambda _: None)
    run_to = orch_to.create_and_plan_run(db, "Process refund for CUST-2002 timeout", dry_run=False)
    run_to = orch_to.execute_run(db, run_to.id)
    blocked_to = db.query(TraceEventORM).filter_by(run_id=run_to.id, event_type="approval_check").first()
    orch_to.record_approval(db, run_to.id, 2, blocked_to.payload_json["required_digest"], "approved", "tester")
    with pytest.raises(ToolTimeoutError):
        orch_to.execute_run(db, run_to.id)
