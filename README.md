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

### Quick Start with `make`

Run `make` (or `make help`) from the repository root to list all targets for both workflows:

```bash
# Full Docker Compose (Option 1)
make up             # Build and start db, backend, and frontend
make seed-docker    # Seed synthetic demo cases inside the backend container
make check-docker   # Run all backend & frontend lint, build, test, and audit gates

# Hybrid Host Mode (Option 2)
make setup          # Create .env, start Postgres 17, install deps, migrate, and seed
make backend        # Start Django on http://localhost:8000 (Terminal 1)
make frontend       # Start Vite on http://localhost:5173 (Terminal 2)
make check          # Run all host lint, build, test (+ coverage), and audit gates
```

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

# Seed six idempotent synthetic cases (SYNTH-PAT-001 .. SYNTH-PAT-006)
docker compose exec backend python manage.py seed_cases

# Backend tests with coverage (178 tests; PostgreSQL 17 required)
docker compose exec backend pytest cases/tests/ --cov=cases --cov=config --cov-fail-under=80

# Backend lint and dependency audit
docker compose exec backend ruff check .
docker compose exec backend pip-audit

# Frontend build, lint, tests, and audit
docker compose exec frontend pnpm build
docker compose exec frontend pnpm lint
docker compose exec frontend pnpm test
docker compose exec frontend pnpm audit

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
   .venv/bin/python manage.py seed_cases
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

### Running tests and quality gates on the host

```bash
# Backend tests with coverage (ensure `docker compose up -d db` is running)
cd backend
set -a && source ../.env && set +a
.venv/bin/pytest cases/tests/ --cov=cases --cov=config --cov-fail-under=80

# Backend lint and dependency audit
.venv/bin/ruff check .
.venv/bin/pip-audit

# Frontend build, lint, tests, and audit
cd frontend
pnpm build
pnpm lint
pnpm test
pnpm audit
```

The backend suite runs **178 tests** (97.46% coverage) across fast pure unit tests and PostgreSQL 17 integration, API, and concurrency suites, alongside **14** frontend API-client unit tests.

---

## Workflow & API Reference

### Five-state workflow

The service enforces transitions in `cases/services.py` via `POST /api/cases/{id}/transitions/`. `PATCH` cannot change `status`.

| From | To | Note required |
| --- | --- | --- |
| `DRAFT` | `IN_REVIEW` | No |
| `IN_REVIEW` | `APPROVED` | No |
| `IN_REVIEW` | `REJECTED` | Yes (non-whitespace) |
| `REJECTED` | `IN_REVIEW` | No |
| `APPROVED` | `COMPLETED` | No |

Happy path: `DRAFT` → `IN_REVIEW` → `APPROVED` → `COMPLETED`. Review can reject to `REJECTED`; the author fixes metadata and resubmits to `IN_REVIEW`.

### Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health/` | API and database readiness |
| `GET` | `/api/cases/` | Paginated list with optional filters |
| `POST` | `/api/cases/` | Create a case in `DRAFT` |
| `GET` | `/api/cases/{id}/` | Detail, history, `allowed_next_statuses`, `is_editable` |
| `PATCH` | `/api/cases/{id}/` | Metadata edit when `DRAFT` or `REJECTED` |
| `POST` | `/api/cases/{id}/transitions/` | Apply one allowed workflow transition |

**List pagination** (`GET /api/cases/`): response shape is `{count, page, page_size, total_pages, next, previous, results}`. `next` and `previous` are **relative** URL paths (for example `/api/cases/?page=2`) so the Vite proxy never exposes internal Docker hostnames.

**Filters:** `?status=` and `?priority=` (validated enums). Invalid values return `400` with `INVALID_FILTER`.

**Error envelope:** `{error_code, detail, fields?}`. The API uses `400` for validation, read-only field violations, and empty `{}` patches (`EMPTY_UPDATE`). It uses `409` for state conflicts (`CASE_NOT_EDITABLE`, invalid transition) and stale `expected_version` (`VERSION_CONFLICT`).

Full request and response schemas: [`backend/openapi.yaml`](backend/openapi.yaml) (OpenAPI 3.1).

---

## Architecture, Key Assumptions & Trade-offs

Full Architecture Decision Records (**ADR-001** through **ADR-014**, including alternatives considered, trade-offs, and a production HIPAA/PHI hardening reference) live in [`docs/TECHNICAL_DECISIONS.md`](docs/TECHNICAL_DECISIONS.md). Key v1 highlights:

**Workflow and editing (ADR-008).** The service layer owns the state machine; Django Admin is read-only for history. `PATCH` allowlists `{title, summary, priority, assigned_to}` plus optional `expected_version` only in `DRAFT` or `REJECTED`. `patient_ref` and `status` are immutable after create. Status changes append `CaseTransition` rows inside `transaction.atomic()` with `select_for_update()`.

**Local v1 trust model (ADR-009).** v1 runs unauthenticated with synthetic non-Protected Health Information (PHI) data only. `actor`, `created_by`, and `assigned_to` are plain strings with no server-side identity proof. OpenID Connect (OIDC), role-based access control (RBAC), and four-eyes separation of duties are explicit production follow-ups.

**Identifiers and concurrency (ADR-010).** Cases use UUID primary keys. Human-readable `case_number` values come from PostgreSQL sequence `cases_case_number_seq` as `CASE-{seq:06d}`; rollbacks can leave gaps. Writers take row locks and bump `Case.version`. The API accepts optional `expected_version`; the React UI always sends it on updates and transitions.

**API contract (ADR-011).** Paginated lists use relative links and validated query filters. Errors normalize to one JSON shape without stack traces or internal paths in responses.

**Synthetic seed data (ADR-012).** `manage.py seed_cases` is idempotent on `(patient_ref, title)` for `SYNTH-PAT-001` through `SYNTH-PAT-006`. It routes through the same services as the HTTP API.

**Frontend scope (ADR-013).** The Single-Page Application (SPA) keeps runtime deps to `react` and `react-dom`. A typed `fetch` client implements the contract; Vitest covers client behavior.

**Audit trail and logging (ADR-014).** Each transition gets a monotonic `CaseTransition.sequence` per case. The ORM blocks queryset and instance updates to history rows. `config/logging.py` redacts PHI-shaped field names in structlog events. Production still needs database-level `REVOKE` and append-only triggers on `cases_casetransition`.

---

## Unfinished Work & Next Steps

Prioritized for production beyond the assessment build:

1. **OIDC/SSO + RBAC + four-eyes separation of duties** — Authenticate users; enforce who may submit, approve, or complete a case; block same-actor approve paths where policy requires it.
2. **Field-level metadata audit and HIPAA read-access audit logs** — Record before/after on `PATCH` fields; log every PHI-bearing read with user, case, and purpose.
3. **PostgreSQL immutability on `cases_casetransition`** — `REVOKE UPDATE, DELETE` on the history table plus an append-only trigger as the backstop to ORM guards.
4. **Full-text search and custom sorting** — Index titles and summaries; support operational sort orders beyond default list pagination.
5. **Production container and CI hardening** — Non-root images, pinned vulnerability scans in pipeline, secrets manager integration, and readiness probes aligned with managed PostgreSQL.

---

## Cloud Production Deployment Note

Docker Compose is intended strictly for local development parity and fast onboarding—not for running production PostgreSQL inside an application container. When we deploy to cloud production:

- **Django API:** Build a non-root Gunicorn container image and deploy it to **AWS ECS Fargate (Graviton/ARM64)** (or Google Cloud Run) behind TLS and a WAF.
- **React SPA:** Compile static assets with `pnpm build` and serve them through object storage + CDN (for example, S3 + CloudFront) rather than a Vite dev server container.
- **PostgreSQL 17:** Run on a managed cloud database (for example, AWS RDS PostgreSQL Multi-AZ or Cloud SQL) with encryption at rest, automated backups, point-in-time recovery, and a HIPAA Business Associate Agreement (BAA).

### Why ECS Fargate over ECS on EC2 for v1
- **Security & HIPAA surface:** Fargate removes EC2 host OS/AMI patching, container runtime hardening, and host fleet compliance overhead while isolating each task in its own microVM kernel boundary.
- **Cost reality at v1 vs. scale:** Although Fargate's raw per-vCPU rate is ~20–35% higher than EC2, a small Multi-AZ v1 service (2 tasks at `0.5 vCPU / 1 GB`) runs roughly **~$29–$36/mo** on Fargate—the same or cheaper than two Multi-AZ EC2 instances plus EBS and deploy headroom, with zero host-management TCO.
- **Revisit trigger (zero app rewrite):** Once steady-state ECS compute grows into thousands of dollars per month with predictable utilization (or requires GPUs/host-level access), migrating to ECS on EC2 or mixed capacity providers saves ~25–45% on compute without changing application code. Full comparison in [`docs/TECHNICAL_DECISIONS.md`](docs/TECHNICAL_DECISIONS.md#when-we-deploy-to-cloud-compute-strategy-ecs-fargate-vs-ecs-on-ec2).

---

## Engineering Workflow: Independent Adversarial QA Loop

To avoid single-author (and single-model) blind spots, we separated implementation from verification with an **independent multi-agent QA loop**:

1. **Build & baseline verification:** Implemented the Django/PostgreSQL service, React SPA, and automated gates (`make check`: `ruff`, `eslint`, `tsc`, `pytest --cov`, `vitest`, `pip-audit`, `pnpm audit`).
2. **Independent QA & live browser audit:** Ran a separate reviewer agent (Grok) with no shared implementation context against the full codebase, test coverage report, and a live browser walkthrough covering all six clinical workflow paths (create, edit, reject with note, edit in `REJECTED`, resubmit, approve, and complete).
3. **Closed-loop hardening:** Converted every actionable finding into targeted fixes and automated regression tests—eliminating a post-commit `get_case()` read race and extra queries by prefetching inside `transaction.atomic()`, adding explicit `update_fields`, enforcing strict JSON typing and `UNKNOWN_FIELD` vs. `READ_ONLY_FIELD` error priority, tightening PostgreSQL indexes and `CheckConstraint`s (`0002_refine_indexes_and_constraints`), adding recursive log redaction and fail-closed non-local config, and guarding React list/detail fetches with `AbortController` and accessible form labels. This raised coverage to **178 backend tests (97.46%)** and **14 frontend tests** with zero lint or vulnerability findings.

---

## Dependency & Security Notes

- **Django `5.2.20` instead of `5.2.17`:** The assessment brief specifies Django `5.2.17`. Running `pip-audit` during initial setup identified 15 known CVEs in `Django==5.2.17` (fixed across patch releases `5.2.18`, `5.2.19`, and `5.2.20`). Because `5.2.20` is a drop-in patch release within the same Django 5.2 LTS line with zero breaking API changes, we upgraded to `Django==5.2.20` so both `pip-audit` and `pnpm audit` pass with **0 known vulnerabilities**—the right default for a healthcare service.
- **PostgreSQL 17:** Selected as the newest major version explicitly targeted by Django 5.2 LTS (`is_postgresql_17`) with upstream support through November 2029.