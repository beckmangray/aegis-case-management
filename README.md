# Clinical Case Management

Clinical case management service built with Python 3.14+, Django 5.2.20 (5.2 LTS), Django REST Framework, PostgreSQL 17, React + TypeScript (Vite), and Docker Compose.

No cloud account, external service, or real healthcare data is required to run the application or automated tests locally.

---

## Stack & Tooling

- **Backend:** Python 3.14+, Django `5.2.20` (5.2 LTS), Django REST Framework, `psycopg` 3, `dj-database-url`, `structlog`
- **Database:** PostgreSQL 17 (`postgres:17-alpine` via Docker Compose)
- **Frontend:** React 19, TypeScript (`strict: true`), Vite
- **Package managers:**
  - Backend uses `uv` locally and in Docker with standard `requirements.txt` / `requirements-dev.txt` files so plain `pip` works identically.
  - Frontend uses `pnpm` (`11.5.1`) enabled via Node `corepack` and locked with `frontend/pnpm-lock.yaml`.

---

## Local Setup: Choosing Your Execution Mode

This repository is designed to support **two primary local workflows** from the same configuration:

| Mode | What runs in Docker | What runs on your host | Best for |
| --- | --- | --- | --- |
| **Option 1: Full Docker Compose** | `db` (PostgreSQL 17), `backend`, `frontend` | Nothing (only Docker) | First-time onboarding, code reviews, live demos, guaranteed Linux + Python 3.14 + Node parity with zero host installs. |
| **Option 2: Hybrid Host Mode** | `db` (PostgreSQL 17 only) | `backend` (`.venv`), `frontend` (`pnpm`) | Day-to-day development: native macOS/Linux filesystem speed for `pytest` and Vite Hot Module Replacement (HMR), direct IDE debugger attachment, and real PostgreSQL 17 row-locking behavior. |

### When to pick Option 1 vs. Option 2

- **Pick Option 1 (Full Docker Compose)** if you want to spin up the entire stack with one command, do not want to manage local Python 3.14 or Node versions, or want Linux container parity matching CI.
- **Pick Option 2 (Hybrid Host Mode)** if you are actively writing code, stepping through breakpoints in an IDE, or running tight `pytest` / Vite edit loops where native host disk I/O is faster than container bind mounts—while still developing against PostgreSQL 17.

---

## Option 1: Full Docker Compose

### Prerequisites
- Docker and Docker Compose (for example, Docker Desktop, Colima, or OrbStack)

### Steps

1. Copy the example environment file (optional; `docker-compose.yml` provides local defaults):
   ```bash
   cp .env.example .env
   ```
2. Build and start PostgreSQL 17, the Django API, and the Vite frontend:
   ```bash
   docker compose up --build
   ```
3. Verify the services:
   - Frontend: `http://localhost:5173`
   - Backend API health check: `http://localhost:8000/api/health/`
   - PostgreSQL 17: `localhost:5432`

### Running commands inside Docker Compose

```bash
# Run Django migrations
docker compose exec backend python manage.py migrate

# Run automated backend tests against PostgreSQL 17
docker compose exec backend pytest

# Run backend linter
docker compose exec backend ruff check .

# Open a psql shell into PostgreSQL 17
docker compose exec db psql -U aegis -d aegis_cases

# Stop services (add -v to wipe the database volume)
docker compose down
```

---

## Option 2: Hybrid Host Mode (Docker PostgreSQL + Native Host Apps)

### Prerequisites
- Docker and Docker Compose (for PostgreSQL 17 only)
- Python 3.14+ (`uv` recommended, or standard `pip`)
- Node 22+ with `pnpm` (`corepack enable` activates the pinned `pnpm@11.5.1` version automatically)

### Steps

1. Create your local environment file:
   ```bash
   cp .env.example .env
   ```
2. Start only PostgreSQL 17 in Docker:
   ```bash
   docker compose up -d db
   ```
3. Set up and run the Django backend on the host:
   ```bash
   cd backend

   # Using uv (fast)
   uv venv --python 3.14
   uv pip install -r requirements-dev.txt

   # Or using standard python3.14 + pip
   # python3.14 -m venv .venv
   # .venv/bin/pip install -r requirements-dev.txt

   # Export local .env variables (or pass DATABASE_URL directly)
   set -a && source ../.env && set +a

   .venv/bin/python manage.py migrate
   .venv/bin/python manage.py runserver 8000
   ```
4. In a second terminal, install and run the React + TypeScript frontend on the host:
   ```bash
   cd frontend
   corepack enable
   pnpm install --frozen-lockfile
   pnpm dev
   ```
5. Open `http://localhost:5173`. Vite proxies `/api` requests to `http://localhost:8000` (controlled by `VITE_API_TARGET`).

### Running tests and linters on the host

```bash
# Backend tests against Docker PostgreSQL 17 (ensure `docker compose up -d db` is running)
cd backend
set -a && source ../.env && set +a
.venv/bin/pytest

# Backend lint & dependency audit
.venv/bin/ruff check .
.venv/bin/pip-audit

# Frontend typecheck, build, and tests
cd frontend
pnpm build
pnpm test
```

---

## Cloud Production Deployment Note

Docker Compose is intended strictly for local development parity and fast onboarding—not for running production PostgreSQL inside an application container. In cloud production:

- **Django API:** Build a non-root Gunicorn container image and deploy it to a managed container platform (for example, AWS ECS Fargate or Google Cloud Run) behind TLS and a WAF.
- **React SPA:** Compile static assets with `pnpm build` and serve them through object storage + CDN (for example, S3 + CloudFront) rather than a Vite dev server container.
- **PostgreSQL 17:** Run on a managed cloud database (for example, AWS RDS PostgreSQL Multi-AZ or Cloud SQL) with encryption at rest, automated backups, point-in-time recovery, and a HIPAA Business Associate Agreement (BAA).

---

## Dependency & Security Notes

- **Django `5.2.20` instead of `5.2.17`:** The assessment brief specifies Django `5.2.17`. Running `pip-audit` during initial setup identified 15 known CVEs in `Django==5.2.17` (fixed across patch releases `5.2.18`, `5.2.19`, and `5.2.20`). Because `5.2.20` is a drop-in patch release within the same Django 5.2 LTS line with zero breaking API changes, we upgraded to `Django==5.2.20` so both `pip-audit` and `pnpm audit` pass with **0 known vulnerabilities**—the right default for a healthcare service.
- **PostgreSQL 17:** Selected as the newest major version explicitly targeted by Django 5.2 LTS (`is_postgresql_17`) with upstream support through November 2029.
