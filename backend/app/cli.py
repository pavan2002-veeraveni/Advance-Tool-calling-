import argparse
import json
from app.domain.rate_limiter import TokenBucketLimiter
from app.infrastructure.database import Base, SessionLocal, engine
from app.infrastructure.orm_models import TraceEventORM
from app.infrastructure.provider import DeterministicMockProvider
from app.services.orchestrator import RunOrchestrator
from app.tools.builtin_tools import REFUND_LEDGER, build_default_registry


def main() -> None:
    parser = argparse.ArgumentParser(description="Topic 11 Advanced Tools CLI")
    parser.add_argument("--goal", default="Process refund for customer CUST-1001")
    parser.add_argument("--dry-run", action="store_true", help="Plan and print diff without side effects")
    parser.add_argument("--approve", action="store_true", help="Explicitly approve side-effecting steps")
    parser.add_argument("--rate-limit-demo", action="store_true", help="Demonstrate token bucket throttling")
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    registry = build_default_registry()
    limiter = TokenBucketLimiter()
    orch = RunOrchestrator(registry=registry, limiter=limiter, provider=DeterministicMockProvider())

    if args.rate_limit_demo:
        contract = registry.get("issue_refund_credit")
        print(f"--- Rate Limit Demo (capacity={contract.rate_limit.capacity}) ---")
        for i in range(1, 5):
            allowed, retry_after, rem = limiter.acquire(contract.name, contract.rate_limit)
            print(f"Call {i}: allowed={allowed} remaining={rem} retry_after={retry_after}s")
        return

    run = orch.create_and_plan_run(db, goal=args.goal, dry_run=args.dry_run)
    if not args.dry_run:
        run = orch.execute_run(db, run.id)
        if run.status == "awaiting_approval" and args.approve:
            blocked = (
                db.query(TraceEventORM)
                .filter(TraceEventORM.run_id == run.id, TraceEventORM.event_type == "approval_check")
                .first()
            )
            orch.record_approval(
                db,
                run.id,
                blocked.payload_json["step_index"],
                blocked.payload_json["required_digest"],
                "approved",
                "cli_operator",
                "Approved via CLI flag",
            )
            run = orch.execute_run(db, run.id)

    traces = (
        db.query(TraceEventORM)
        .filter(TraceEventORM.run_id == run.id)
        .order_by(TraceEventORM.sequence.asc())
        .all()
    )
    output = {
        "run_id": run.id,
        "status": run.status,
        "dry_run": run.dry_run,
        "diff": run.diff_json,
        "refund_ledger_count": len(REFUND_LEDGER),
        "trace": [
            {"seq": t.sequence, "event": t.event_type, "tool": t.tool_or_provider, "status": t.status, "payload": t.payload_json}
            for t in traces
        ],
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
