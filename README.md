# Topic 11 — Build and Integrate Function Calling: Advanced Tools

Full-stack reference implementation demonstrating production-minded tool execution:
- **Task 1 — Tool Contract**: JSON Schema input/output validation, `side_effect` flag, per-call timeout, idempotency policy, and allowlist enforcement.
- **Task 2 — Dry Run**: `--dry-run` CLI flag and UI/API mode execute the full plan and validation path without mutating durable state, producing a proposed diff.
- **Task 3 — Approval Gate**: Side-effecting writes require explicit human approval bound to the canonical SHA-256 action/argument digest.
- **Task 4 — Rate Limits**: Per-tool thread-safe token-bucket limiter with configurable capacity/refill and `Retry-After` responses.
- **Task 5 — Chained Tools**: Deterministic 3-step dependent chain (`lookup_customer_account` -> `calculate_refund_quote` -> `issue_refund_credit`) with visible data flow.
- **Guardrails**: Step limit, per-call timeout, bounded exponential backoff retries, token budget, output validation/quarantine, secret redaction, and env-only credentials.

## Quick Start (Local, No Docker)

### 1. Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e .
pytest -v
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` for the UI and `http://localhost:8000/docs` for OpenAPI docs.

## Quick Start (Docker Compose)
```bash
docker compose up --build
```

## CLI & Reproducible Evidence Commands
```bash
cd backend
python -m app.cli --dry-run
python -m app.cli --approve
python -m app.cli --rate-limit-demo
```

## Secret Hygiene Check
```bash
grep -rnE "sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{35}" backend/ frontend/
```

## Documentation & Saved Evidence
- Full engineering documentation: [docs/README.md](docs/README.md) (system design, codebase reference, implementation details, execution guide, testing & results)
- Saved evidence artifacts: `evidence/` (`tool_contract_demo.txt`, `dry_run_demo.txt`, `approval_demo.txt`, `rate_limit_demo.txt`, `guardrails_and_metrics.txt`, `secret_hygiene.txt`)
