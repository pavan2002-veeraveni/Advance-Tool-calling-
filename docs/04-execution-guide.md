# 04 — Execution, Deployment & CI/CD Guide

## 1. Prerequisites

- **Python**: `3.10+` (verified locally on Python `3.13.15`; Docker uses `python:3.11-slim`)
- **Node.js**: `20.19+` or `22+` (verified locally on Node `v24.13.0` / npm `11.21.3`; Docker & CI use `node:22-alpine` / Node `22`)
- **Docker & Docker Compose** *(optional, for containerized deployment)*: Docker Engine / Desktop running

## 2. Local Development (Without Docker)

### Backend Setup & Start

**Windows (PowerShell):**
```powershell
cd advanced-tools-app\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
alembic upgrade head
pytest -v
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Linux / macOS (Bash):**
```bash
cd advanced-tools-app/backend
python -m venv .venv
source .venv/bin/activate
pip install -e .
alembic upgrade head
pytest -v
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend Setup & Start

```bash
cd advanced-tools-app/frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

### Local URLs

- **Frontend Dashboard**: http://localhost:5173
- **Backend Health Check**: http://localhost:8000/api/v1/health
- **Interactive OpenAPI Docs**: http://localhost:8000/docs

### Frontend Production Build

```bash
cd advanced-tools-app/frontend
npx tsc --noEmit
npm run build
```

Outputs optimized static assets to `frontend/dist/`.

## 3. CLI & Reproducible Evidence Commands

Run from `advanced-tools-app/backend` with the virtual environment activated:

```bash
# Task 2 & Task 5: Full dry-run plan with diff (zero side effects)
python -m app.cli --dry-run

# Task 3 & Task 5: Execute, pause at approval gate, approve with digest, complete write
python -m app.cli --approve

# Task 4: Token-bucket rate limiter throttling demonstration (capacity=2)
python -m app.cli --rate-limit-demo

# Custom goal override
python -m app.cli --goal "Process refund for customer CUST-2002" --dry-run
```

### Secret Hygiene Check

```bash
grep -rnE "sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{35}" backend/ frontend/ \
  --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=dist --exclude-dir=__pycache__
```

## 4. Docker Compose Deployment (Production Targets)

Start the full 3-service stack (`db` → `backend` → `frontend`) inside `advanced-tools-app/`:

```bash
docker compose up --build -d
docker compose ps
```

Validate Compose configuration without starting containers:

```bash
docker compose config --quiet
```

Build individual images:

```bash
# Production backend (default target, non-root UID 10001)
docker build -t advanced-tools-backend ./backend

# Production frontend (default target, unprivileged Nginx on port 5173)
docker build --build-arg VITE_API_BASE_URL=http://localhost:8000/api/v1 -t advanced-tools-frontend ./frontend

# Optional hot-reload dev targets
docker build --target dev -t advanced-tools-backend:dev ./backend
docker build --target dev -t advanced-tools-frontend:dev ./frontend
```

Stop and clean up (add `-v` to also remove the `pgdata` volume):

```bash
docker compose down
```

## 5. CI/CD Pipeline (`.github/workflows/ci-cd.yml`)

A single end-to-end GitHub Actions workflow runs on every `push` to `main`, version tag (`v*.*.*`), `pull_request` to `main`, and manual `workflow_dispatch`:

1. **`secret-hygiene`**: Scans `backend/` and `frontend/` for hardcoded API keys using the regex from `README.md`.
2. **`backend-ci`**: Starts a live `postgres:16-alpine` service container, installs dependencies via `pip install -e .`, runs `compileall`, applies `alembic upgrade head`, runs `pytest -v` (all 19 tests), and executes `--dry-run`, `--approve`, and `--rate-limit-demo`.
3. **`frontend-ci`**: Runs `npm ci`, `npx tsc --noEmit`, `npm run build`, and uploads `frontend/dist` as a 7-day artifact.
4. **`docker-build-and-publish`**: Uses Docker Buildx with GHA caching to build both `production` images, boots `docker compose up -d --build --wait`, smoke-tests `/api/v1/health`, `/api/v1/tools`, dry-run `POST /api/v1/runs`, `/healthz`, and `/`, tears down cleanly (`always()`), and pushes SHA/branch/semver images to **GHCR** on `push` events.
5. **`deploy-production`**: Runs only on `main` / tag pushes inside the `production` GitHub Environment and invokes `DEPLOY_WEBHOOK_URL` when configured.

> **Repository Root Note**: If the outer directory (`topic11-advanced-tools-app/`) is pushed to GitHub instead of `advanced-tools-app/`, move `.github/workflows/ci-cd.yml` to the Git root and prefix job working directories with `advanced-tools-app/`.

## 6. Troubleshooting

| Issue | Resolution |
|---|---|
| `sqlite3.OperationalError: table runs already exists` on `alembic upgrade head` | The SQLite DB was initialized by `Base.metadata.create_all` before Alembic ran. Run `alembic stamp head` once (preserves data) or delete the local `.db` file and re-run `alembic upgrade head`. |
| `docker compose up` cannot connect to Docker daemon | Start Docker Desktop before running container builds. |
| Frontend displays `API Offline` | Confirm the backend is running on `http://localhost:8000` and matches `VITE_API_BASE_URL`. |
| HTTP `429 Rate limit exceeded` during rapid live writes | Expected behavior from the token bucket (`capacity=2`, `refill_rate_per_sec=0.5` on `issue_refund_credit`). Wait for the `Retry-After` interval (~2s). |
| TypeScript error mentioning parent `node_modules/@types` | Already resolved via `"typeRoots": ["./node_modules/@types"]` in `frontend/tsconfig.json`. |
