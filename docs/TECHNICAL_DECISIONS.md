# Technical Decisions Log

This document records the major architecture and engineering decisions made for the Clinical Case Management service (ADR-001 through ADR-014), along with alternatives considered, trade-offs, and a production HIPAA/PHI hardening reference.

---

## ADR-001: Docker Compose and PostgreSQL 17 in Version 1

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Standardize on PostgreSQL 17 (`postgres:17-alpine`) via Docker Compose for all local development, demonstrations, and tests, with no SQLite fallback.

### Context
The requirements permit SQLite or PostgreSQL and require a live local demonstration plus local automated tests without cloud services. The backend workflow relies on `select_for_update()` inside `transaction.atomic()` to guard concurrent state transitions.

### Rationale
- **Concurrency and data integrity:** PostgreSQL enforces real row-level locks for `select_for_update()`. SQLite ignores `select_for_update()` and serializes writes at the database file level.
- **Database parity:** Running PostgreSQL 17 exclusively eliminates dialect, constraint, and locking differences between development, tests, and production.
- **Scale and future extensibility:** PostgreSQL handles high write concurrency, large audit tables, rich indexing (partial, composite, GIN/JSONB), partitioning, and read replicas without re-architecting persistence if the service grows beyond v1.
- **Django 5.2 compatibility:** PostgreSQL 17 is the newest major version explicitly targeted by Django 5.2 LTS (`django.db.backends.postgresql.features.DatabaseFeatures` checks up to `is_postgresql_17`), carries upstream support through November 2029, and avoids post-5.2 compatibility unknowns or PostgreSQL 18+ Docker volume layout changes.
- **Fast developer onboarding:** Docker Compose brings up the entire stack (`db`, `backend`, `frontend`) with one command (`docker compose up --build`) and pinned Python 3.14, Node, and PostgreSQL 17 versions, eliminating local setup friction and environment drift.

### Alternatives Considered
- **PostgreSQL 16:** Supported by Django 5.2, but older with shorter remaining upstream support than PostgreSQL 17.
- **PostgreSQL 18 or 19:** Newer releases, but released after Django 5.2.0 and outside Django 5.2's explicit feature matrix; PostgreSQL 18+ also changes the default Docker data mount path to `/var/lib/postgresql`.
- **SQLite only or SQLite fallback:** Avoids Docker for tests, but introduces two database engines to maintain and masks PostgreSQL-specific locking and constraint behavior.

### Trade-offs
- Adds container definitions (`docker-compose.yml`, two `Dockerfile`s, `.env.example`) to maintain.
- Slightly slower first cold build while base images download; mitigated by Docker layer caching and fast package managers (`uv` and `pnpm`).

---

## ADR-002: Backend Package Management — `uv` with Standard `requirements.txt` Files

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Use `uv` for local virtual environment creation and package installation (and inside the backend Docker image), reading from standard `requirements.txt` (runtime) and `requirements-dev.txt` (test, lint, and audit) files with exact `==` pins.

### Context
The backend targets Python 3.14+ and Django 5.2 LTS. Reviewers may inspect or run the repository with or without `uv` installed.

### Rationale
- **Efficiency:** `uv` resolves and installs packages an order of magnitude faster than `pip`, speeding up both local iteration and Docker image builds.
- **Standard-tool compatibility:** Keeping standard `requirements.txt` and `requirements-dev.txt` files ensures plain `pip install -r requirements-dev.txt` works identically for any engineer or Continuous Integration (CI) runner that does not use `uv`.
- **Clean dependency separation:** Splitting runtime pins (`requirements.txt`) from development tools (`requirements-dev.txt`) keeps production container images smaller and reduces attack surface.
- **Reproducibility:** Pinning every dependency with `==` guarantees deterministic builds across developer laptops, Docker containers, and reviewer machines.

### Alternatives Considered
- **Plain `pip`:** Universal, but noticeably slower during Docker rebuilds and virtual environment recreation.
- **`Poetry` or `Pipenv`:** Adds a separate lockfile format and requires reviewers to install another CLI tool unless exported back to `requirements.txt`.
- **`uv` with `pyproject.toml` + `uv.lock` only:** Excellent for teams standardized on `uv`, but adds friction for reviewers who expect standard `requirements.txt` files; tool configuration (`pytest`, `ruff`) lives cleanly in `pyproject.toml`.

### Trade-offs
- Direct dependencies are pinned manually in `requirements.txt` / `requirements-dev.txt` rather than locked transitively by a lockfile, which is acceptable for a small, focused service.

---

## ADR-003: Frontend Package Management — `pnpm` with `corepack`

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Use `pnpm` (`11.5.1`), declared via the `"packageManager"` field in `frontend/package.json` and locked via `frontend/pnpm-lock.yaml`, enabled in Docker via Node's built-in `corepack`.

### Context
The frontend is a minimal Vite + React + TypeScript application. We want fast, reproducible installs without locking reviewers into non-standard project layouts.

### Rationale
- **Efficiency:** `pnpm` installs packages significantly faster than `npm` and links packages from a single content-addressable store, saving disk space and Docker build time.
- **Correctness (strict isolation):** Unlike `npm`'s hoisted flat `node_modules`, `pnpm` isolates dependencies so code cannot accidentally import undeclared transitive ("phantom") packages.
- **Standard-tool compatibility:** `pnpm` uses standard `package.json` semantics, and Node ships `corepack` out of the box—running `corepack enable` automatically activates the exact pinned `pnpm` version declared in `"packageManager"` with no manual install step.
- **Single lockfile hygiene:** Removed `package-lock.json` when adopting `pnpm-lock.yaml` so the repository never drifts between two lockfiles.

### Alternatives Considered
- **`npm`:** Zero setup because it bundles with Node, but slower installs, larger disk footprint, and hoisted `node_modules` that hide undeclared imports.
- **`yarn` (Berry / Plug'n'Play):** Fast, but Plug'n'Play introduces editor and tooling compatibility edge cases that add unnecessary risk for a timeboxed build.
- **`bun`:** Very fast, but replaces the Node runtime itself rather than remaining a drop-in Node package manager.

### Trade-offs
- Reviewers running the frontend outside Docker must run `corepack enable` once if `pnpm` is not already installed (automated via `make setup` and documented in `README.md`).

---

## ADR-004: Upgrade from `Django==5.2.17` to `Django==5.2.20` (5.2 LTS Security Patch)

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Pin `Django==5.2.20` instead of the `5.2.17` patch version listed in the project brief, and document the reason transparently in `README.md`.

### Context
Running `pip-audit` during initial dependency installation reported 0 vulnerabilities in every other Python and Node package, and 15 Common Vulnerabilities and Exposures (CVEs) in `Django==5.2.17`:
- Patched in `5.2.18`: `CVE-2026-77050`, `CVE-2026-84429`, `CVE-2026-87890`, `CVE-2026-87975`
- Patched in `5.2.19`: `CVE-2026-111211`, `CVE-2026-111362`, `CVE-2026-113593`, `CVE-2026-114582`
- Patched in `5.2.20`: `CVE-2026-115868`, `CVE-2026-119642`, `CVE-2026-124827`, `CVE-2026-125673`, `CVE-2026-127929`, `CVE-2026-132092`, `CVE-2026-132809`

### Rationale
- **Healthcare security posture:** Shipping a new service with 15 known framework vulnerabilities violates basic security hygiene, especially in a healthcare domain where clinical workflows and future Protected Health Information (PHI) require strict dependency patching.
- **Zero breaking risk:** `5.2.20` stays inside the exact same Django 5.2 Long-Term Support (LTS) series as `5.2.17`, containing only security and bug fixes with no breaking API changes.
- **Clean security gates:** Upgrading brings both `pip-audit` and `pnpm audit` to **0 known vulnerabilities** so automated vulnerability scanning acts as a real quality gate.
- **Auditable engineering judgment:** Auditing dependencies before writing code and adopting the patched LTS release avoids shipping known CVEs while staying strictly on Django 5.2 LTS.

### Alternatives Considered
- **Keep `Django==5.2.17` verbatim:** Matches the literal patch string in the brief, but leaves 15 known CVEs unpatched and breaks a clean `pip-audit` gate.
- **Jump to Django `6.x`:** Changes the major framework version beyond the Django 5.2 LTS constraint and risks compatibility differences with third-party packages.

### Trade-offs
- Differs by three patch versions (`5.2.17` -> `5.2.20`) from the literal version printed in the brief; mitigated by staying on Django 5.2 LTS and documenting the CVE audit clearly in `README.md`.

---

## ADR-005: Workflow State Machine, Service Boundary, and Append-Only History

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Enforce all case transitions inside `cases/services.py` using one central `ALLOWED_TRANSITIONS` mapping, expose transitions through `POST /api/cases/{id}/transitions/` (keeping `status` read-only on case updates), persist `Case.status` and append-only `CaseTransition` records in one `transaction.atomic()` block with `select_for_update()`, and return `allowed_next_statuses` from the detail API.

### Rationale
- **Single source of truth:** Views, serializers, Django Admin, and the React UI never duplicate transition rules.
- **Data integrity:** Combining row locking (`select_for_update()`) with atomic writes guarantees current status and progression history cannot diverge, even under concurrent requests or mid-write failures.
- **Auditability:** Append-only `CaseTransition` rows record who changed each case, when it happened, and why (requiring a non-empty note on `REJECTED`), mirroring clinical compliance expectations.

### Alternatives Considered
- **Allowing `PATCH /api/cases/{id}/` to mutate `status`:** Blurs metadata edits with workflow transitions and makes actor/note capture awkward.
- **Event-sourced status (computing current status from transitions on read):** Eliminates the `status` column, but slows status-filtered list queries (`GET /api/cases/?status=IN_REVIEW`) and complicates indexing.

### Trade-offs
- Requires a disciplined service layer (`create_case`, `update_case`, `transition_case`) so no view, serializer, or admin screen mutates `Case.status` directly.

---

## ADR-006: Dual Local Execution Modes (Full Compose vs. Hybrid Host) and Cloud Deployment Path

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Support two documented local workflows from one configuration—**Full Docker Compose** (`db` + `backend` + `frontend`) and **Hybrid Host Mode** (PostgreSQL 17 in Docker via `docker compose up -d db`, with Django and Vite running natively on the host). Both modes run against PostgreSQL 17. Document the cloud production topology separately so local Compose is never mistaken for a production database pattern.

### Rationale
- **Full Docker Compose** optimizes for first-time onboarding, reviewer evaluation, and live demonstrations: one command (`make up` or `docker compose up --build`) starts an identical Linux + Python 3.14 + Node + PostgreSQL 17 stack with zero host setup.
- **Hybrid Host Mode** optimizes for day-to-day engineering velocity: native macOS/Linux filesystem speed for `pytest` and Vite Hot Module Replacement (HMR), direct IDE debugger attachment, and real PostgreSQL 17 semantics over `localhost:5432`.
- **Cloud production clarity:** In production, the stateless Django API container runs on a managed container platform (for example, AWS ECS Fargate or Google Cloud Run) behind Transport Layer Security (TLS), the React Single-Page Application (SPA) ships as static assets on a Content Delivery Network (CDN), and PostgreSQL 17 runs on a managed cloud database (for example, AWS RDS Multi-AZ with encryption at rest, point-in-time recovery, and a Business Associate Agreement (BAA)) rather than inside an application container.

### Trade-offs
- Maintaining clear documentation and environment defaults (`DATABASE_URL`, `VITE_API_TARGET`, CORS) for both local modes adds minor setup complexity, offset by faster onboarding and faster daily iteration.

---

## ADR-007: Frontend Build Tooling — Vite with React and TypeScript

- **Date:** 2026-12-17
- **Status:** Accepted

### Decision
Use Vite as the frontend build tool and development server for the React + TypeScript Single-Page Application (SPA).

### Context
The application requires a functional React + TypeScript interface talking to a Django REST Framework API, with visual polish secondary to backend engineering quality within a focused 2–4 hour timebox.

### Rationale
- **Minimal, right-sized architecture:** The backend is already Django REST Framework. Vite produces a clean, static React SPA without introducing a second Node server layer (SSR or BFF) that would duplicate routing, deployment, and auth complexity.
- **Fast local iteration:** Vite serves native ES modules during development with near-instant startup and HMR in both Full Docker Compose and Hybrid Host Mode.
- **First-class TypeScript and proxy support:** TypeScript works out of the box, and Vite's built-in `server.proxy` forwards `/api` requests cleanly to either `http://backend:8000` (inside Docker Compose) or `http://localhost:8000` (in Hybrid Host Mode) via `VITE_API_TARGET`.
- **Simple cloud deployment:** `pnpm build` outputs static assets ready for object storage and a CDN, with no long-running Node runtime to patch or scale in production.

### Alternatives Considered
- **Next.js:** Powerful for public SEO-driven apps or full-stack TypeScript services, but adds SSR/App Router complexity and a Node production server when Django already owns the API and data layer.
- **Create React App (CRA):** Deprecated and unmaintained, with slow builds and dated tooling.
- **Custom Webpack:** Flexible, but requires manual configuration overhead that adds no value for a focused operational SPA.

### Trade-offs
- Client-side SPA rendering provides no server-side HTML rendering or SEO, which is unnecessary for an internal clinical operations tool behind authentication in production.

---

## ADR-008: 5-State Workflow and Locked Metadata Editing (`PATCH`)

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Keep the five workflow states (`DRAFT`, `IN_REVIEW`, `REJECTED`, `APPROVED`, `COMPLETED`). Allow `PATCH /api/cases/{id}/` only for allowlisted metadata fields `{title, summary, priority, assigned_to}` plus optional `expected_version`, and only while `Case.status` is `DRAFT` or `REJECTED`. Return `409 CASE_NOT_EDITABLE` when status is `IN_REVIEW`, `APPROVED`, or `COMPLETED`. Reject `status`, `patient_ref`, and every non-allowlisted key with `400`. Reject empty `{}` patches with `400 EMPTY_UPDATE`. Record workflow status progression only in `CaseTransition`; metadata edits increment `Case.version` and `updated_at`. Defer field-level metadata change audit to v2.

### Context
The workflow requires structured transitions and editable case metadata before submission or after rejection, while preventing clients from bypassing transitions or mutating immutable identifiers.

### Rationale
- **Clear separation:** Workflow moves through `POST /api/cases/{id}/transitions/`; metadata edits stay on `PATCH` with an explicit allowlist.
- **Clinical guardrails:** Locking metadata after submission prevents silent changes while a case sits in review or after approval.
- **Predictable errors:** `409 CASE_NOT_EDITABLE` signals a state conflict; `400` signals invalid input rather than a competing writer.
- **Audit clarity:** `CaseTransition` rows capture status changes with actor and note; bumping `version` on metadata edits supports optimistic concurrency without mixing history semantics.

### Alternatives Considered
- **Allow `PATCH` on `status`:** Duplicates transition rules in serializers and drops required actor/note capture on rejection.
- **Block all `PATCH` after create:** Forces recreate-or-transition-only flows and blocks legitimate fixes in `REJECTED`.
- **Field-level audit on every metadata edit in v1:** Strong compliance story, but exceeds the v1 timebox.

### Trade-offs
- Metadata edits do not appear in `CaseTransition` history until v2 field-level auditing ships.
- Clients must read `is_editable` from the detail API instead of inferring editability from status alone.

---

## ADR-009: Unauthenticated Local v1 and Deferral of Separation of Duties Until Authentication/RBAC

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Ship local v1 without authentication: set `DEFAULT_AUTHENTICATION_CLASSES = []` and `DEFAULT_PERMISSION_CLASSES` to `rest_framework.permissions.AllowAny`. Store `created_by`, `assigned_to`, and transition `actor` as plain strings with no server-side proof of identity. Use synthetic non-PHI data only in demonstrations and tests. Do not enforce a spoofable string check such as `actor != created_by`. Defer OpenID Connect (OIDC)/single sign-on (SSO), role-based access control (RBAC), and four-eyes separation of duties until production authentication lands.

### Context
The local v1 scope uses synthetic data and a tight delivery window. Production healthcare workflows require authenticated identity, server-side authorization, and separation of duties, while v1 focuses on workflow correctness without building an identity platform.

### Rationale
- **Timebox fit:** Plain-string actors preserve API shape and UI flows without OIDC integration, token middleware, or permission matrices.
- **Honest threat model:** Unauthenticated APIs accept any `actor` string; documenting that fact avoids false confidence from spoofable string checks.
- **Safe demonstration data:** Synthetic `patient_ref` values and titles avoid real PHI in logs, screenshots, and local databases.
- **Clean upgrade path:** Service inputs already carry `created_by`, `assigned_to`, and `actor` so RBAC can replace string trust at the boundary later.

### Alternatives Considered
- **HTTP Basic or static API keys in v1:** Adds credential management without modeling clinical roles or separation of duties.
- **Enforce `actor != created_by` as a string rule:** Trivially bypassed without authentication and implies security that does not exist.
- **Full OIDC + RBAC in v1:** Correct for production, but incompatible with the focused v1 timebox.

### Trade-offs
- Any local user can supply any `actor` string until authentication ships.
- Separation of duties and read-access audit logging remain documented production priorities, not v1 enforcements.

---

## ADR-010: UUID Primary Keys, Sequence-Backed `case_number`, and Hybrid Concurrency Control

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Use `UUIDField` primary keys on `Case` and `CaseTransition`. Generate human-readable `case_number` values as `CASE-{seq:06d}` from PostgreSQL sequence `cases_case_number_seq`, accepting expected gaps when transactions roll back before commit. Combine pessimistic row locks (`select_for_update()`) with optimistic concurrency via `Case.version`. Accept optional `expected_version` on mutating API calls: when omitted, serialized last-write-wins under the row lock; when supplied and mismatched, return `409 VERSION_CONFLICT`. The React UI always sends `expected_version` on `update_case` and `transition_case`. Run every mutating service in uniform order: lock row -> map missing row to `404` -> check `expected_version` when provided -> enforce state/transition rules -> persist.

### Context
Public integer primary keys leak volume and enable enumeration. Operations staff still need stable, readable case numbers. Concurrent tabs and parallel API clients can race on the same case without corrupting workflow state.

### Rationale
- **Non-enumerable identifiers:** UUID primary keys avoid sequential guessing on `/api/cases/{id}/`.
- **Operational readability:** Sequence-backed `case_number` values stay short and unique without embedding business rules in the primary key.
- **Defense in depth:** Row locks serialize writers per case; `version` catches stale UI state and supports optional strict checks in scripts.
- **Deterministic failure ordering:** A single check sequence makes tests and incident triage predictable.

### Alternatives Considered
- **Integer primary keys with `CASE-{id}` display:** Simpler, but exposes creation order and enables enumeration.
- **UUID-only display identifiers:** Removes sequences, but hurts support workflows that expect numeric case numbers.
- **Optimistic locking only (no `select_for_update()`):** Risks lost updates under concurrent transitions without careful retry logic.
- **Require `expected_version` on every mutation:** Safer for API clients, but adds friction for quick `curl` demonstrations.

### Trade-offs
- PostgreSQL sequence consumption can skip values after rollback; tests assert format and uniqueness rather than contiguous numbers.
- Optional `expected_version` permits last-write-wins when callers omit it; the React UI guarantees conflict detection on every edit and transition.

---

## ADR-011: Paginated API with Relative Links, Validated Filters, Strict `400`/`409` Semantics, and OpenAPI 3.1 Contract

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Paginate `GET /api/cases/` with `CasePagination`, returning `{count, page, page_size, total_pages, next, previous, results}` where `next` and `previous` are relative paths (for example `"/api/cases/?page=2"`) plus explicit `page` and `page_size` fields so Docker Compose proxies never leak `http://backend:8000`. Validate query filters `?status=`, `?priority=`, and `?page_size=`; invalid values return `400 INVALID_FILTER`. Normalize every Django REST Framework and Django exception into `{error_code, detail, fields?}` without echoing clinical free text, stack traces, or internal paths. Use `400` for validation and input errors and `409` for state and version conflicts; do not mix `422 Unprocessable Entity` with `400`. Document all actual HTTP statuses (`200`, `201`, `400`, `404`, `405`, `409`, `415`, `500`, `503`) in `backend/openapi.yaml` (OpenAPI 3.1).

### Context
The React SPA runs behind the Vite dev proxy in Docker Compose. Default DRF pagination emits absolute backend URLs that browsers cannot resolve. Reviewers and API consumers expect an explicit contract and consistent error JSON across every endpoint.

### Rationale
- **Proxy-safe navigation:** Relative `next`/`previous` links let the UI paginate with `page` and `page_size` only.
- **Early rejection:** Validated filters return `400` before the database runs list queries.
- **Safe errors:** A single envelope prevents accidental PHI echo through validation messages (including `ChoiceField` invalid-choice responses).
- **Explicit contract:** Checked-in OpenAPI 3.1 matches implemented behavior, including conflict semantics.

### Alternatives Considered
- **Absolute pagination URLs:** Default framework behavior; breaks behind Compose networking.
- **`422` for domain validation errors:** Common in some frameworks, but splits client validation handling without practical benefit in a DRF service.
- **Cursor pagination in v1:** Better for very large lists, but heavier than page-number controls for an initial operations UI.

### Trade-offs
- Hand-maintained `openapi.yaml` requires discipline to keep in sync with handlers and tests.
- Page-number pagination performs worse than keyset cursors at very large table sizes.

---

## ADR-012: On-Demand Idempotent Synthetic Seed Command

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Provide `python manage.py seed_cases` that creates six synthetic cases keyed deterministically on `(patient_ref, title)` pairs using `SYNTH-PAT-001` through `SYNTH-PAT-006`, never on `case_number`. Route every insert, metadata update, and transition through `create_case`, `update_case`, and `transition_case`. Skip rows that already match the target seed state; resume partial runs without touching user-created cases or colliding with non-seed data.

### Context
Demonstrations and manual exploration need realistic workflow coverage across all five statuses without manual clicking, while automated tests must remain isolated from seed data.

### Rationale
- **Idempotency:** Deterministic natural keys make repeated runs a no-op for completed seed rows.
- **Single rule path:** Calling services preserves the same invariants as production HTTP API traffic.
- **Isolation from user data:** Keying on `(patient_ref, title)` avoids assumptions about sequence-backed `case_number` values assigned to arbitrary cases.

### Alternatives Considered
- **Fixture JSON loaded with raw ORM creates:** Faster to author, but bypasses transition guards and duplicates business logic.
- **Keying on `case_number`:** Breaks when sequences diverge or users create cases between seed runs.
- **Automatic seed on migrate:** Surprises engineers and tests that expect an empty database after migrations.

### Trade-offs
- Seed titles and patient refs are stable constants that must stay aligned with idempotency tests.
- Workflow changes require updating the seed command alongside `ALLOWED_TRANSITIONS`.

---

## ADR-013: Lean Zero-Extra-Dependency React + TypeScript Frontend

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Restrict frontend runtime dependencies to `react` and `react-dom` only. Implement a strictly typed `fetch` client, runtime JSON parsers, plain CSS styling, and Vitest unit tests focused on the API client (URL encoding, `expected_version` on writes, structured `400`/`409` parsing).

### Context
Backend architecture, workflow integrity, and automated backend testing are the primary evaluation criteria, and dependency audits (`pnpm audit`) must pass with zero vulnerabilities within a focused timebox.

### Rationale
- **Small attack surface:** Fewer packages reduce supply-chain risk and audit noise.
- **Transparent networking:** A typed `fetch` wrapper mirrors the OpenAPI contract without hiding error handling inside a heavy client library.
- **Fast iteration:** Plain CSS and minimal tooling keep visual polish proportionate to the operational v1 goal.
- **Meaningful tests:** API-client unit tests catch contract regressions quickly without brittle full-browser suites.

### Alternatives Considered
- **TanStack Query, Axios, or RTK Query:** Ergonomic for larger SPAs, but add dependencies and abstraction for a two-pane v1 console.
- **Component libraries (MUI, Ant Design, Chakra):** Speed styling, but add bundle weight and audit surface.

### Trade-offs
- More manual loading and error state handling in components than a dedicated server-state library provides.
- Visual design stays functional and clean rather than heavily themed.

---

## ADR-014: Deterministic Audit Ordering, Multi-Layer Immutability, Logger-Level PHI Redaction, and Production HIPAA/PHI Hardening

- **Date:** 2026-12-18
- **Status:** Accepted

### Decision
Order transition history with a per-case monotonic `CaseTransition.sequence` field, `UniqueConstraint(fields=["case", "sequence"])`, and `Meta.ordering = ["sequence"]` so timelines never depend on `uuid4` tie-breaking. Enforce append-only history in application code: instance `save()`/`delete()` guards, `CaseTransitionQuerySet` overrides blocking `update`, `delete`, `bulk_update`, and `bulk_create(update_conflicts=True)`, plus `Meta.base_manager_name = "objects"` so managers cannot bypass queryset guards; register read-only Django Admin for both `Case` and `CaseTransition`. Document honestly that true production immutability also requires PostgreSQL `REVOKE UPDATE, DELETE` on `cases_casetransition` and an append-only trigger. Install a `redact_sensitive_fields` structlog processor in `config/logging.py` stripping `title`, `summary`, `note`, `patient_ref`, `actor`, `created_by`, `assigned_to`, and request bodies from every log event. Log failures once at the API exception-handler boundary without log-and-reraise.

### Context
Clinical audit trails must present transitions in deterministic order and resist tampering through admin or bulk ORM calls. Even synthetic v1 data should enforce safe logging habits before real PHI arrives.

### Rationale
- **Deterministic history:** Monotonic `sequence` values align API, UI timeline, and database ordering even under same-microsecond writes.
- **Layered immutability:** ORM and Admin guards stop accidental application-level edits; database privileges and triggers provide the production backstop.
- **Logging hygiene:** Redaction in the logger pipeline prevents accidental PHI leakage even if a future call site passes sensitive fields.
- **Single failure log:** One boundary log preserves stack traces for operators without duplicating events or leaking sensitive payloads.

### Alternatives Considered
- **Order history by `created_at` and `id`:** Clock skew and same-microsecond writes with random `uuid4` IDs produce non-deterministic tie-breaking.
- **Database immutability only (no ORM guards):** Stronger in production, but Django Admin and shell sessions could still attempt mutations during development.
- **Log full request bodies for debugging:** Easier troubleshooting, but incompatible with healthcare logging expectations.

### Trade-offs
- Application-level immutability does not stop a privileged database role; PostgreSQL privilege hardening remains required for production.
- Read-access audit logging and field-level metadata change history remain deferred to v2+.

---

## Production HIPAA/PHI and RBAC Hardening Reference

Use this checklist when evolving the local v1 service into a regulated healthcare production environment.

| Area | Production target | v1 local status |
| --- | --- | --- |
| Authentication | OIDC/SSO with short-lived tokens and verified user identity | Unauthenticated (`ADR-009`) |
| Authorization | RBAC with clinical roles; four-eyes separation of duties on approve/complete | Plain-string `actor` only |
| Read access audit | Immutable audit event for every PHI-bearing read with user, case, and purpose | Deferred to v2 |
| Field-level metadata audit | Record before/after on `PATCH` fields | Deferred to v2 (`ADR-008`) |
| Transition immutability | PostgreSQL `REVOKE UPDATE, DELETE` plus append-only trigger on `cases_casetransition` | ORM + read-only Admin (`ADR-014`) |
| Logging | Centralized JSON logs with logger-level redaction, retention, and access controls | Logger redaction processor active (`config/logging.py`) |
| Data protection | Encryption at rest (managed KMS keys), TLS everywhere, minimum-necessary collection, BAA | Synthetic non-PHI data only |
| Deployment | Non-root containers, pinned CI scans, secrets manager, managed PostgreSQL Multi-AZ | Local Docker Compose + cloud note (`ADR-006`) |

Priority order after v1: (1) OIDC/RBAC and four-eyes separation of duties, (2) read-access and field-level audit logging, (3) database-level history immutability, (4) full-text search and custom sorting, (5) production container and CI hardening.

---

## When We Deploy to Cloud: Compute Strategy (ECS Fargate vs. ECS on EC2)

When promoting the containerized Django API (`Gunicorn`) from local Docker Compose to AWS ECS, **ECS Fargate (Graviton/ARM64)** is the recommended v1 launch type over **ECS on EC2**, with a clean, zero-rewrite path to EC2 capacity providers later if compute scale justifies it.

### Why ECS Fargate for v1
- **Smaller HIPAA compliance surface:** Under the AWS shared responsibility model, AWS manages underlying host OS/AMI patching, container runtime hardening, and host rotation on Fargate (HIPAA-eligible under an AWS BAA). ECS on EC2 shifts host patching, instance rotation, and host-level audit evidence onto the engineering team.
- **Stronger task isolation:** Every Fargate task runs in its own isolated microVM kernel boundary rather than sharing an EC2 host kernel across containers—a stronger default once real PHI enters the API.
- **No EC2 capacity management or bin-packing:** Tasks scale directly on Application Load Balancer (ALB) request count or latency without managing EC2 Auto Scaling Groups, capacity providers, or rolling-deploy instance headroom.
- **Zero lock-in:** Both launch types use the same stateless Django container image and ECS task definition model; moving services to ECS on EC2 (or mixing both via ECS capacity providers) is an infrastructure change, not an application rewrite.

### Cost Comparison (Ballpark AWS `us-east-1`, Linux On-Demand)

| Scale / Workload | ECS Fargate | ECS on EC2 | Practical takeaway |
| --- | --- | --- | --- |
| **Small v1 service** (2 Multi-AZ HA tasks, `0.5 vCPU / 1 GB` each) | **~$36/mo** x86 (**~$29/mo** Graviton/ARM64) | **~$34–$65+/mo** (2 instances for Multi-AZ HA, e.g., `t3.small`–`t3.medium`, plus EBS volumes and OS/deploy headroom) | Same price or cheaper on Fargate; zero host TCO. |
| **Bursty / business-hours ops traffic** (scales down nights/weekends) | Pay only for active task CPU/RAM | Pay for idle EC2 capacity unless aggressively scaling ASGs | Fargate often beats EC2 on effective spend. |
| **Large steady-state fleet** (e.g., 40 vCPU / 80 GB 24/7) | **~$1,440/mo** On-Demand (**~$850–$1,050/mo** Graviton + Compute Savings Plans) | **~25–45% cheaper** on pure compute when tightly bin-packed (~75–80% utilization) with Savings Plans / RIs | EC2 wins on unit compute once spend reaches thousands/mo. |

### Total Cost of Ownership (TCO) & Revisit Trigger
- **v1 bill drivers:** For an initial clinical operations service, **RDS PostgreSQL Multi-AZ, NAT Gateways, ALB, and WAF** dominate monthly AWS spend—and cost the same on Fargate or EC2.
- **Engineering TCO:** Even a few hours per month maintaining EC2 AMI patching pipelines, host vulnerability agents, and HIPAA host evidence outweighs small compute discounts at low traffic.
- **When to revisit ECS on EC2:** Re-evaluate once steady-state ECS compute reaches **thousands of dollars per month** with predictable utilization (or if workloads require GPUs, privileged host agents, or large local NVMe scratch storage).

---

## Quality Engineering: Independent Adversarial QA Loop

After reaching a green baseline build (`162` backend tests, `9` frontend tests, all linters and dependency audits passing), we ran a **decoupled verification pass** using an independent reviewer agent (Grok) tasked with auditing the codebase, coverage gaps, database schema, and live UI flows end to end—separating the builder context from the evaluator context.

### Concrete Defect Classes Caught & Locked Down

| Layer | Finding Surfaced by Independent QA | Resolution & Regression Lock |
| --- | --- | --- |
| **Concurrency & SQL** | Post-commit `get_case()` outside `transaction.atomic()` opened a stale-read race window and added 2 queries per write; `save()` rewrote unchanged columns. | Prefetch ordered transitions inside `transaction.atomic()` under the row lock; pass explicit `update_fields` on `update_case` and `transition_case`; verified via service tests. |
| **API Validation** | DRF `CharField`/`IntegerField` silently coerced non-string/string JSON types; dict insertion order misclassified typo keys as `READ_ONLY_FIELD` and masked `STATUS_READ_ONLY`. | Added strict pre-DRF JSON type checks, deterministic key priority (`STATUS_READ_ONLY` → `PATIENT_REF_IMMUTABLE` → `READ_ONLY_FIELD` → `UNKNOWN_FIELD`), and trimmed unreachable guards (`serializers.py` → 97% coverage). |
| **Schema & Indexes** | Redundant single-column indexes alongside composite/unique indexes, unused `(case, created_at)` index, missing ordering index, and enum/length rules enforced only in Python. | Added forward migration `0002_refine_indexes_and_constraints` dropping redundant/unused indexes, adding `(-created_at, -case_number)`, and enforcing PostgreSQL `CheckConstraint`s for enums and max lengths. |
| **Ops & HIPAA Hygiene** | Top-level-only log redaction, `exc_info=True` risk on unhandled API errors, fail-open non-local `SECRET_KEY`/`DEBUG`, unused `python-json-logger`, and `seed_cases` crash if a seeded case was progressed. | Made `redact_sensitive_fields` recursive across nested structures, logged exception class + `trace_id` without frame locals, failed closed outside `APP_ENV=local`, removed the unused dependency, and made `seed_cases` warn-and-skip diverged seeded cases. |
| **Frontend UX & Races** | Uncancelled list/detail fetches caused stale-response races and duplicate fetches on create; error and empty states rendered together; ambiguous `"Priority"` comboboxes and raw `snake_case` field errors. | Added `AbortController` guards and single-effect `listRefreshKey` coordination, separated error vs. empty rendering, mapped friendly field labels, disambiguated ARIA labels, added `noValidate` + error clearing on edit, and disabled no-op metadata saves. |

Every fix was locked with automated tests, bringing the verified suite to **178 backend tests (97.46% coverage)** and **14 frontend tests** with `0` lint or security-audit issues.

