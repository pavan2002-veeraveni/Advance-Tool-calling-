from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from app.infrastructure.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RunORM(Base):
    __tablename__ = "runs"

    id = Column(String(64), primary_key=True)
    goal = Column(Text, nullable=False)
    dry_run = Column(Boolean, default=False, nullable=False)
    status = Column(String(32), nullable=False)
    step_count = Column(Integer, default=0, nullable=False)
    tokens_used = Column(Integer, default=0, nullable=False)
    plan_json = Column(JSON, nullable=False, default=list)
    diff_json = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class ToolExecutionORM(Base):
    __tablename__ = "tool_executions"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_tool_executions_idempotency_key"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(64), ForeignKey("runs.id"), nullable=False, index=True)
    step_index = Column(Integer, nullable=False)
    tool_name = Column(String(128), nullable=False)
    tool_version = Column(String(32), nullable=False)
    action_digest = Column(String(64), nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    arguments_json = Column(JSON, nullable=False)
    status = Column(String(32), nullable=False)
    result_json = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    attempt_count = Column(Integer, default=0, nullable=False)
    duration_ms = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ApprovalORM(Base):
    __tablename__ = "approvals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(64), ForeignKey("runs.id"), nullable=False, index=True)
    step_index = Column(Integer, nullable=False)
    action_digest = Column(String(64), nullable=False, index=True)
    decision = Column(String(16), nullable=False)
    actor = Column(String(128), nullable=False)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class TraceEventORM(Base):
    __tablename__ = "trace_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(64), ForeignKey("runs.id"), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    event_type = Column(String(64), nullable=False)
    tool_or_provider = Column(String(128), nullable=False)
    status = Column(String(32), nullable=False)
    attempt = Column(Integer, default=1, nullable=False)
    duration_ms = Column(Float, default=0.0, nullable=False)
    payload_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
