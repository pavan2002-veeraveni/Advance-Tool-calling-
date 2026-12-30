from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.domain.contracts import (
    ApprovalRequiredError,
    RateLimitExceededError,
    ToolContractError,
    ToolTimeoutError,
)
from app.domain.rate_limiter import TokenBucketLimiter
from app.infrastructure.database import get_db
from app.infrastructure.orm_models import RunORM, ToolExecutionORM, TraceEventORM
from app.infrastructure.provider import DeterministicMockProvider
from app.services.orchestrator import (
    BudgetExceededError,
    RunOrchestrator,
    StepLimitExceededError,
)
from app.tools.builtin_tools import build_default_registry

router = APIRouter(prefix="/api/v1")

registry = build_default_registry()
limiter = TokenBucketLimiter()
provider = DeterministicMockProvider()
orchestrator = RunOrchestrator(registry=registry, limiter=limiter, provider=provider)


class CreateRunRequest(BaseModel):
    goal: str = Field(..., min_length=3, max_length=2000)
    dry_run: bool = False
    idempotency_key: str | None = None


class ApprovalRequest(BaseModel):
    step_index: int = Field(..., ge=0)
    action_digest: str = Field(..., min_length=1, max_length=128)
    actor: str = Field(default="operator@local", min_length=1, max_length=128)
    note: str | None = Field(default=None, max_length=1000)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/tools")
def list_tools():
    return [
        {
            "name": t.name,
            "version": t.version,
            "description": t.description,
            "side_effect": t.side_effect,
            "timeout_sec": t.timeout_sec,
            "idempotency_required": t.idempotency_required,
            "rate_limit": {
                "capacity": t.rate_limit.capacity,
                "refill_rate_per_sec": t.rate_limit.refill_rate_per_sec,
            },
            "input_schema": t.input_schema,
            "output_schema": t.output_schema,
        }
        for t in registry.list_all()
    ]


@router.get("/tools/{name}")
def get_tool(name: str):
    try:
        t = registry.get(name)
    except ToolContractError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {
        "name": t.name,
        "version": t.version,
        "description": t.description,
        "side_effect": t.side_effect,
        "timeout_sec": t.timeout_sec,
        "idempotency_required": t.idempotency_required,
        "rate_limit": {
            "capacity": t.rate_limit.capacity,
            "refill_rate_per_sec": t.rate_limit.refill_rate_per_sec,
        },
        "input_schema": t.input_schema,
        "output_schema": t.output_schema,
    }


@router.post("/runs")
def create_run(req: CreateRunRequest, db: Session = Depends(get_db)):
    try:
        run = orchestrator.create_and_plan_run(
            db, goal=req.goal, dry_run=req.dry_run, idempotency_prefix=req.idempotency_key
        )
        return _serialize_run(db, run)
    except (BudgetExceededError, StepLimitExceededError, ToolContractError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ToolTimeoutError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)})


@router.get("/runs")
def list_runs(db: Session = Depends(get_db)):
    runs = db.query(RunORM).order_by(RunORM.created_at.desc()).limit(50).all()
    return [_serialize_run(db, r) for r in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(RunORM, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return _serialize_run(db, run)


@router.get("/runs/{run_id}/trace")
def get_trace(run_id: str, db: Session = Depends(get_db)):
    if not db.get(RunORM, run_id):
        raise HTTPException(status_code=404, detail="Run not found")
    events = (
        db.query(TraceEventORM)
        .filter(TraceEventORM.run_id == run_id)
        .order_by(TraceEventORM.sequence.asc())
        .all()
    )
    return [
        {
            "sequence": e.sequence,
            "event_type": e.event_type,
            "tool_or_provider": e.tool_or_provider,
            "status": e.status,
            "attempt": e.attempt,
            "duration_ms": e.duration_ms,
            "payload": e.payload_json,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.post("/runs/{run_id}/approve")
def approve_step(run_id: str, req: ApprovalRequest, db: Session = Depends(get_db)):
    try:
        orchestrator.record_approval(
            db, run_id, req.step_index, req.action_digest, "approved", req.actor, req.note
        )
    except ValueError as exc:
        code = 404 if "not found" in str(exc).lower() else 400
        raise HTTPException(status_code=code, detail=str(exc))
    return {"status": "approved", "run_id": run_id, "step_index": req.step_index}


@router.post("/runs/{run_id}/reject")
def reject_step(run_id: str, req: ApprovalRequest, db: Session = Depends(get_db)):
    try:
        orchestrator.record_approval(
            db, run_id, req.step_index, req.action_digest, "rejected", req.actor, req.note
        )
    except ValueError as exc:
        code = 404 if "not found" in str(exc).lower() else 400
        raise HTTPException(status_code=code, detail=str(exc))
    return {"status": "rejected", "run_id": run_id, "step_index": req.step_index}


@router.post("/runs/{run_id}/execute")
def execute_run(run_id: str, db: Session = Depends(get_db)):
    try:
        run = orchestrator.execute_run(db, run_id)
        return _serialize_run(db, run)
    except ValueError as exc:
        code = 404 if "not found" in str(exc).lower() else 422
        raise HTTPException(status_code=code, detail=str(exc))
    except ApprovalRequiredError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)})
    except (ToolContractError, ToolTimeoutError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/metrics")
def get_metrics(db: Session = Depends(get_db)):
    events = db.query(TraceEventORM).all()
    calls = [e for e in events if e.event_type == "tool_call"]
    retries = [e for e in events if e.event_type == "tool_retry"]
    throttles = [e for e in events if e.event_type == "rate_limit" and e.status == "throttled"]
    failures = [e for e in events if e.status == "failed"]
    avg_latency = round(sum(e.duration_ms for e in calls) / len(calls), 2) if calls else 0.0
    total_outcomes = len(calls) + len(failures)
    success_rate_pct = round((len(calls) / total_outcomes) * 100, 2) if total_outcomes else 100.0
    return {
        "total_runs": db.query(RunORM).count(),
        "tool_calls": len(calls),
        "retries": len(retries),
        "throttles": len(throttles),
        "failures": len(failures),
        "success_rate_pct": success_rate_pct,
        "avg_tool_latency_ms": avg_latency,
        "rate_limit_buckets": limiter.snapshot(),
    }


def _serialize_run(db: Session, run: RunORM) -> dict[str, Any]:
    execs = (
        db.query(ToolExecutionORM)
        .filter(ToolExecutionORM.run_id == run.id)
        .order_by(ToolExecutionORM.step_index.asc())
        .all()
    )
    return {
        "id": run.id,
        "goal": run.goal,
        "dry_run": run.dry_run,
        "status": run.status,
        "step_count": run.step_count,
        "tokens_used": run.tokens_used,
        "plan": run.plan_json,
        "diff": run.diff_json,
        "executions": [
            {
                "step_index": x.step_index,
                "tool_name": x.tool_name,
                "action_digest": x.action_digest,
                "idempotency_key": x.idempotency_key,
                "status": x.status,
                "result": x.result_json,
                "attempt_count": x.attempt_count,
                "duration_ms": x.duration_ms,
            }
            for x in execs
        ],
    }
