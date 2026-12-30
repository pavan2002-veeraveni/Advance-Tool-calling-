import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import routes as api_routes
from app.domain.rate_limiter import TokenBucketLimiter
from app.infrastructure.database import Base, get_db
from app.main import app
from app.services.orchestrator import RunOrchestrator
from app.tools.builtin_tools import REFUND_LEDGER, TRANSIENT_FAIL_COUNTER


@pytest.fixture
def client(tmp_path):
    REFUND_LEDGER.clear()
    TRANSIENT_FAIL_COUNTER.clear()
    db_file = tmp_path / "api_unit.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    fresh_limiter = TokenBucketLimiter()
    orig_limiter = api_routes.limiter
    orig_orch = api_routes.orchestrator
    api_routes.limiter = fresh_limiter
    api_routes.orchestrator = RunOrchestrator(
        registry=api_routes.registry, limiter=fresh_limiter, provider=api_routes.provider
    )
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as tc:
        yield tc

    app.dependency_overrides.clear()
    api_routes.limiter = orig_limiter
    api_routes.orchestrator = orig_orch


@pytest.mark.parametrize("bad_goal", ["", "ab", "x" * 2001])
def test_create_run_validates_goal_length(client, bad_goal):
    res = client.post("/api/v1/runs", json={"goal": bad_goal})
    assert res.status_code == 422
    assert isinstance(res.json()["detail"], list)


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"step_index": -1, "action_digest": "abc"},
        {"step_index": 2, "action_digest": ""},
        {"step_index": 2, "action_digest": "abc", "actor": ""},
    ],
)
def test_approve_validates_request_bounds(client, bad_payload):
    created = client.post("/api/v1/runs", json={"goal": "Process refund for CUST-1001", "dry_run": False})
    run_id = created.json()["id"]
    res = client.post(f"/api/v1/runs/{run_id}/approve", json=bad_payload)
    assert res.status_code == 422


def test_reject_then_execute_returns_403_and_reapprove_returns_400(client):
    created = client.post("/api/v1/runs", json={"goal": "Process refund for CUST-1001", "dry_run": False})
    run_id = created.json()["id"]
    client.post(f"/api/v1/runs/{run_id}/execute")
    trace = client.get(f"/api/v1/runs/{run_id}/trace").json()
    digest = next(e for e in trace if e["event_type"] == "approval_check")["payload"]["required_digest"]

    rej = client.post(
        f"/api/v1/runs/{run_id}/reject",
        json={"step_index": 2, "action_digest": digest, "note": "denied by qa"},
    )
    assert rej.status_code == 200 and rej.json()["status"] == "rejected"

    exec_after_reject = client.post(f"/api/v1/runs/{run_id}/execute")
    assert exec_after_reject.status_code == 403

    reapprove = client.post(
        f"/api/v1/runs/{run_id}/approve",
        json={"step_index": 2, "action_digest": digest},
    )
    assert reapprove.status_code == 400


def test_corrupt_output_and_timeout_return_422(client):
    for goal in ("Process refund for CUST-1001 corrupt", "Process refund for CUST-2002 timeout"):
        created = client.post("/api/v1/runs", json={"goal": goal, "dry_run": False})
        run_id = created.json()["id"]
        client.post(f"/api/v1/runs/{run_id}/execute")
        trace = client.get(f"/api/v1/runs/{run_id}/trace").json()
        digest = next(e for e in trace if e["event_type"] == "approval_check")["payload"]["required_digest"]
        client.post(f"/api/v1/runs/{run_id}/approve", json={"step_index": 2, "action_digest": digest})
        res = client.post(f"/api/v1/runs/{run_id}/execute")
        assert res.status_code == 422


def test_cors_does_not_combine_wildcard_with_credentials(client):
    res = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-credentials") != "true"
