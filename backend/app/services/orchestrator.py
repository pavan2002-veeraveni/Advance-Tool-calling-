import concurrent.futures
import time
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.contracts import (
    ApprovalRequiredError,
    RateLimitExceededError,
    ToolContractError,
    ToolRegistry,
    ToolTimeoutError,
    TransientToolError,
    compute_action_digest,
)
from app.domain.rate_limiter import TokenBucketLimiter
from app.domain.redaction import redact_payload
from app.infrastructure.orm_models import ApprovalORM, RunORM, ToolExecutionORM, TraceEventORM
from app.infrastructure.provider import DeterministicMockProvider


class BudgetExceededError(Exception):
    pass


class StepLimitExceededError(Exception):
    pass


class RunOrchestrator:
    def __init__(
        self,
        registry: ToolRegistry,
        limiter: TokenBucketLimiter,
        provider: DeterministicMockProvider,
        sleeper=time.sleep,
    ) -> None:
        self.registry = registry
        self.limiter = limiter
        self.provider = provider
        self.sleeper = sleeper

    def _trace(
        self,
        db: Session,
        run_id: str,
        event_type: str,
        tool_or_provider: str,
        status: str,
        payload: dict[str, Any],
        attempt: int = 1,
        duration_ms: float = 0.0,
    ) -> None:
        seq = db.query(TraceEventORM).filter(TraceEventORM.run_id == run_id).count() + 1
        db.add(
            TraceEventORM(
                run_id=run_id,
                sequence=seq,
                event_type=event_type,
                tool_or_provider=tool_or_provider,
                status=status,
                attempt=attempt,
                duration_ms=round(duration_ms, 2),
                payload_json=redact_payload(payload),
            )
        )
        db.flush()

    def _resolve_args(
        self, step: dict[str, Any], prior_outputs: dict[int, dict[str, Any]]
    ) -> dict[str, Any]:
        resolved = dict(step.get("arguments", {}))
        for arg_name, ref in step.get("input_bindings", {}).items():
            if isinstance(ref, str) and ref.startswith("$step_"):
                step_part, field_name = ref.split(".", 1)
                source_idx = int(step_part.replace("$step_", ""))
                if source_idx not in prior_outputs:
                    raise ToolContractError(f"Missing upstream output for {ref}")
                resolved[arg_name] = prior_outputs[source_idx][field_name]
        return resolved

    def create_and_plan_run(
        self,
        db: Session,
        goal: str,
        dry_run: bool = False,
        idempotency_prefix: str | None = None,
    ) -> RunORM:
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        est_tokens = self.provider.estimate_tokens(goal)
        run = RunORM(
            id=run_id,
            goal=goal,
            dry_run=dry_run,
            status="planned",
            step_count=0,
            tokens_used=est_tokens,
            plan_json=[],
            diff_json=[],
        )
        db.add(run)
        db.flush()

        if est_tokens > settings.token_budget_per_run:
            run.status = "failed"
            run.finished_at = datetime.now(timezone.utc)
            self._trace(
                db,
                run_id,
                "budget_check",
                "budget_guard",
                "rejected",
                {"estimated_tokens": est_tokens, "budget": settings.token_budget_per_run},
            )
            db.commit()
            raise BudgetExceededError(
                f"Input exceeds token budget ({est_tokens} > {settings.token_budget_per_run})"
            )

        t0 = time.perf_counter()
        raw_plan, tokens_used = self.provider.plan(goal)
        dur = (time.perf_counter() - t0) * 1000
        run.tokens_used = tokens_used

        self._trace(
            db,
            run_id,
            "model_plan",
            "mock_provider",
            "ok",
            {"steps_proposed": len(raw_plan), "tokens_used": tokens_used},
            duration_ms=dur,
        )

        if len(raw_plan) > settings.max_steps_per_run:
            run.status = "failed"
            run.finished_at = datetime.now(timezone.utc)
            self._trace(
                db,
                run_id,
                "step_limit_check",
                "step_guard",
                "rejected",
                {"proposed_steps": len(raw_plan), "max_steps": settings.max_steps_per_run},
            )
            db.commit()
            raise StepLimitExceededError(
                f"Plan exceeds max steps ({len(raw_plan)} > {settings.max_steps_per_run})"
            )

        validated_plan: list[dict[str, Any]] = []
        has_side_effect = False
        for step in raw_plan:
            contract = self.registry.get(step["tool_name"])
            if contract.side_effect:
                has_side_effect = True
            enriched = {
                **step,
                "side_effect": contract.side_effect,
                "timeout_sec": contract.timeout_sec,
                "idempotency_key": f"{idempotency_prefix or run_id}:step_{step['step_index']}:{contract.name}",
            }
            validated_plan.append(enriched)

        run.plan_json = validated_plan
        run.step_count = len(validated_plan)

        if dry_run:
            run.status = "ready"
            db.commit()
            return self.execute_run(db, run_id)

        run.status = "awaiting_approval" if has_side_effect else "ready"
        db.commit()
        return run

    def record_approval(
        self,
        db: Session,
        run_id: str,
        step_index: int,
        action_digest: str,
        decision: str,
        actor: str,
        note: str | None = None,
    ) -> ApprovalORM:
        if decision not in {"approved", "rejected"}:
            raise ValueError(f"Invalid approval decision '{decision}'. Must be 'approved' or 'rejected'.")
        run = db.get(RunORM, run_id)
        if not run:
            raise ValueError("Run not found")
        if run.status in {"succeeded", "denied"}:
            raise ValueError(f"Cannot record approval for run in terminal status '{run.status}'.")

        approval = ApprovalORM(
            run_id=run_id,
            step_index=step_index,
            action_digest=action_digest,
            decision=decision,
            actor=actor,
            note=note,
        )
        db.add(approval)
        self._trace(
            db,
            run_id,
            "approval_decision",
            "approval_gate",
            decision,
            {"step_index": step_index, "action_digest": action_digest, "actor": actor, "note": note},
        )
        if decision == "rejected":
            run.status = "denied"
            run.finished_at = datetime.now(timezone.utc)
        else:
            run.status = "ready"
        db.commit()
        return approval

    def _invoke_with_timeout(self, fn, args: dict[str, Any], timeout_sec: float) -> Any:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(fn, **args)
        try:
            return future.result(timeout=timeout_sec)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            pool.shutdown(wait=False, cancel_futures=True)
            raise ToolTimeoutError(f"Tool timed out after {timeout_sec}s") from exc
        finally:
            pool.shutdown(wait=False)

    def execute_run(self, db: Session, run_id: str) -> RunORM:
        run = db.get(RunORM, run_id)
        if not run:
            raise ValueError("Run not found")
        if run.status in {"denied"}:
            raise ApprovalRequiredError("Run was denied and cannot execute.")
        if run.dry_run and run.status == "succeeded":
            return run

        run.status = "running"
        db.flush()

        prior_outputs: dict[int, dict[str, Any]] = {}
        diffs: list[dict[str, Any]] = []

        for step in run.plan_json:
            idx = step["step_index"]
            tool_name = step["tool_name"]
            contract = self.registry.get(tool_name)
            args = self._resolve_args(step, prior_outputs)
            contract.validate_input(args)
            digest = compute_action_digest(tool_name, args)
            idem_key = step["idempotency_key"]

            if run.dry_run and contract.side_effect:
                diff_entry = {
                    "step_index": idx,
                    "tool_name": tool_name,
                    "action_digest": digest,
                    "effect": "SKIPPED_DRY_RUN",
                    "proposed_args": args,
                }
                diffs.append(diff_entry)
                self._trace(db, run_id, "dry_run_skip", tool_name, "skipped_dry_run", diff_entry)
                db.add(
                    ToolExecutionORM(
                        run_id=run_id,
                        step_index=idx,
                        tool_name=tool_name,
                        tool_version=contract.version,
                        action_digest=digest,
                        idempotency_key=f"dry:{run_id}:step_{idx}:{tool_name}",
                        arguments_json=redact_payload(args),
                        status="skipped_dry_run",
                        result_json={"dry_run_diff": diff_entry},
                        attempt_count=0,
                    )
                )
                continue

            if run.dry_run:
                existing_dry = (
                    db.query(ToolExecutionORM)
                    .filter(
                        ToolExecutionORM.idempotency_key == f"dry:{run_id}:step_{idx}:{tool_name}",
                        ToolExecutionORM.status == "succeeded",
                    )
                    .first()
                )
                if existing_dry:
                    prior_outputs[idx] = existing_dry.result_json
                    continue

            if contract.side_effect and not run.dry_run:
                approved = (
                    db.query(ApprovalORM)
                    .filter(
                        ApprovalORM.run_id == run_id,
                        ApprovalORM.step_index == idx,
                        ApprovalORM.action_digest == digest,
                        ApprovalORM.decision == "approved",
                    )
                    .first()
                )
                if not approved:
                    run.status = "awaiting_approval"
                    self._trace(
                        db,
                        run_id,
                        "approval_check",
                        tool_name,
                        "blocked",
                        {"step_index": idx, "required_digest": digest, "args": args},
                    )
                    db.commit()
                    return run

            if not run.dry_run:
                existing = (
                    db.query(ToolExecutionORM)
                    .filter(
                        ToolExecutionORM.idempotency_key == idem_key,
                        ToolExecutionORM.status == "succeeded",
                    )
                    .first()
                )
                if existing:
                    if contract.idempotency_required:
                        self._trace(
                            db,
                            run_id,
                            "idempotency_hit",
                            tool_name,
                            "replayed",
                            {"idempotency_key": idem_key, "original_run_id": existing.run_id},
                        )
                    prior_outputs[idx] = existing.result_json
                    continue

            allowed, retry_after, remaining = self.limiter.acquire(tool_name, contract.rate_limit)
            if not allowed:
                self._trace(
                    db,
                    run_id,
                    "rate_limit",
                    tool_name,
                    "throttled",
                    {"retry_after_sec": retry_after, "remaining_tokens": remaining},
                )
                run.status = "failed"
                run.finished_at = datetime.now(timezone.utc)
                db.commit()
                raise RateLimitExceededError(tool_name, retry_after)

            self._trace(
                db,
                run_id,
                "rate_limit",
                tool_name,
                "allowed",
                {"remaining_tokens": remaining},
            )

            attempt = 0
            last_error: Exception | None = None
            t_start = time.perf_counter()
            validated_output: dict[str, Any] | None = None

            while attempt < settings.max_retry_attempts:
                attempt += 1
                try:
                    raw_out = self._invoke_with_timeout(contract.fn, args, contract.timeout_sec)
                    validated_output = contract.validate_output(raw_out)
                    break
                except TransientToolError as exc:
                    last_error = exc
                    backoff = settings.retry_base_delay_sec * (2 ** (attempt - 1))
                    if attempt < settings.max_retry_attempts:
                        self._trace(
                            db,
                            run_id,
                            "tool_retry",
                            tool_name,
                            "retrying",
                            {"error": str(exc), "backoff_sec": backoff},
                            attempt=attempt,
                        )
                        self.sleeper(backoff)
                    else:
                        self._trace(
                            db,
                            run_id,
                            "tool_error",
                            tool_name,
                            "failed",
                            {"error": f"Retries exhausted after {attempt} attempts: {exc}"},
                            attempt=attempt,
                        )
                except (ToolTimeoutError, ToolContractError, Exception) as exc:
                    last_error = exc
                    event = "tool_timeout" if isinstance(exc, ToolTimeoutError) else "tool_error"
                    self._trace(
                        db,
                        run_id,
                        event,
                        tool_name,
                        "failed",
                        {"error": str(exc)},
                        attempt=attempt,
                    )
                    break

            dur_ms = (time.perf_counter() - t_start) * 1000
            if validated_output is None:
                run.status = "failed"
                run.finished_at = datetime.now(timezone.utc)
                db.commit()
                raise last_error or RuntimeError("Tool execution failed")

            prior_outputs[idx] = validated_output
            self._trace(
                db,
                run_id,
                "tool_call",
                tool_name,
                "succeeded",
                {
                    "input_bindings": step.get("input_bindings", {}),
                    "args": args,
                    "output": validated_output,
                },
                attempt=attempt,
                duration_ms=dur_ms,
            )
            exec_idem_key = f"dry:{run_id}:step_{idx}:{tool_name}" if run.dry_run else idem_key
            db.add(
                ToolExecutionORM(
                    run_id=run_id,
                    step_index=idx,
                    tool_name=tool_name,
                    tool_version=contract.version,
                    action_digest=digest,
                    idempotency_key=exec_idem_key,
                    arguments_json=redact_payload(args),
                    status="succeeded",
                    result_json=redact_payload(validated_output),
                    attempt_count=attempt,
                    duration_ms=round(dur_ms, 2),
                )
            )

        run.diff_json = diffs
        run.status = "succeeded"
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return run
