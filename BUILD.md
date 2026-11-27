# OSBRONT Backend Build Document

> **Purpose:** Canonical build context for Project Aegis / OSBRONT backend development.
>
> This document is intended to give future development sessions, AI agents, and contributors a reliable snapshot of what has been built, the architectural decisions that must be preserved, the current roadmap position, and what should happen next.

## 1. Project Identity

**Internal project codename:** Project Aegis  
**Public/company name:** OSBRONT  
**Tagline:** Every Life Within Reach.

**Mission:** Make Africa the world's most connected healthcare ecosystem, ensuring no African is denied healthcare because of where they live.

OSBRONT is a healthcare platform intended to connect patients, pharmacies/pharmacists, couriers, payments, prescriptions, care workflows, and eventually advanced logistics and AI capabilities.

---

## 2. Development Rules

These rules are architectural constraints for ongoing development:

1. Inspect the existing implementation before changing architecture.
2. Do not restart completed sprints.
3. Implement capabilities incrementally.
4. Preserve existing API contracts unless a deliberate migration is required.
5. Do not introduce temporary branches for feature work.
6. Backend development is performed on the `main` branch.
7. Mobile development is performed on `ci/firebase-field-testing`.
8. Do not trigger Firebase builds unless explicitly requested.
9. Backend and mobile capabilities should be integrated only after each side is tested.
10. Tests are part of the feature, not an afterthought.
11. Do not hide failures by weakening or deleting tests.
12. Maintain strict separation between authentication, authorization, domain logic, persistence, and HTTP routing.

---

## 3. Technology Stack

### Backend

- Python 3.12
- FastAPI
- SQLAlchemy 2.x
- Alembic
- Pydantic 2.x
- SQLite for development/testing
- Supabase/PostgreSQL target for production
- JWT authentication via `python-jose`
- Passlib/bcrypt password hashing
- pytest
- httpx

### Deployment

The backend has previously been deployed to Render.

Production database work is intended to use Supabase/PostgreSQL.

---

## 4. Backend Architecture

The backend follows a layered FastAPI architecture:

```text
HTTP Router
    ↓
Authentication / Authorization
    ↓
CRUD / Domain Operations
    ↓
SQLAlchemy Models
    ↓
Database
```

Primary areas:

```text
app/
├── main.py
├── crud.py
├── security.py
├── order_state.py
├── models/
├── schemas/
├── routers/
├── payments/
└── migrations/
```

### Router rule

The current API does **not** use an `/api/v1` prefix.

Existing contracts use paths such as:

```text
/users/...
/orders/...
/pharmacies/...
/prescriptions/...
/payments/...
```

Do not add a global API prefix without an explicit migration plan.

### Application registration

`app/main.py` explicitly imports router objects and registers them with `app.include_router(...)`.

This explicit registration was introduced to make application startup/router registration deterministic.

---

## 5. Authentication & Authorization

Authentication uses JWT access tokens.

JWT claims include the authenticated user's identity and role.

Current roles:

- patient
- pharmacist
- courier
- admin

The backend distinguishes:

**Authentication**
- Who is this user?

**Authorization**
- What is this user allowed to do?

Important security dependencies include role-specific dependencies and verified-professional dependencies.

Examples:

```text
require_patient()
require_pharmacist()
require_verified_pharmacist()
require_courier()
require_verified_courier()
require_admin()
```

A missing resource should generally remain distinguishable from an authorization failure.

For example:

- missing route/resource → 404
- authenticated but forbidden → 403
- unauthenticated/invalid authentication → 401

Do not collapse these semantics without a deliberate reason.

---

## 6. Core Domain

### Users

Users support the major platform roles.

### Pharmacies

Pharmacies are first-class entities and are associated with pharmacist operations.

### Pharmacists

Pharmacists have dedicated profiles and verification state.

Pharmacist operational access is gated by verification where required.

### Couriers

Couriers work for OSBRONT rather than being attached to a pharmacy.

Courier profiles include verification and operational information.

### Orders

Orders are patient-owned and pharmacy-aware.

Important order properties include:

- patient ownership
- pharmacy ownership
- courier assignment
- medicine name
- quantity
- prescription requirement
- lifecycle status

---

## 7. Order State Machine

The order state machine is load-bearing business logic.

Current lifecycle:

```text
pending
   ├──→ processing
   └──→ rejected

processing
   └──→ ready_for_delivery

ready_for_delivery
   └──→ out_for_delivery

out_for_delivery
   └──→ delivered

delivered → terminal
rejected  → terminal
```

Invalid transitions must be rejected.

Do not directly mutate order state in new features when a transition should pass through the state machine.

---

## 8. Prescription & Medication Safety

Prescription functionality is implemented.

The system supports:

- prescription records
- prescription-required orders
- pharmacist prescription review
- approval/rejection
- prescription audit information
- order processing protection when an approved prescription is required

Important business rule:

A prescription-required order cannot move from `pending` to `processing` until an approved prescription exists.

---

## 9. Pharmacist Operations

The pharmacist backend currently supports the operational workflow required by the mobile pharmacist experience.

Implemented capabilities include:

- pharmacist dashboard data
- pharmacist order listing
- pharmacist order detail
- pharmacist order review
- prescription lookup by order
- prescription review
- prescription-aware processing
- preparation completion
- ready-for-delivery transition

### Ready-for-delivery endpoint

```http
POST /orders/{order_id}/ready
```

This endpoint requires a verified pharmacist.

It is valid only when:

```text
order.status == processing
```

Successful transition:

```text
processing → ready_for_delivery
```

A pending order must not be marked ready and should produce the established conflict response.

---

## 10. Courier Operations

Courier delivery operations are implemented.

Implemented capabilities include:

- courier ownership of orders
- courier assignment
- verified courier authorization
- delivery start
- delivery completion
- ownership enforcement
- valid state transition enforcement

Delivery lifecycle:

```text
ready_for_delivery
        ↓
out_for_delivery
        ↓
delivered
```

A courier must not operate on another courier's assigned order.

Unverified couriers must not perform protected delivery operations.

---

## 11. Payments & Finance

Backend Sprint 9 — Payments & Finance — is in progress.

The payment domain is being built independently of any specific payment provider so that provider integration does not dictate core financial business logic.

The payment system already includes substantial work around:

- payment domain structures
- payment records
- reconciliation
- payment ledger concepts
- administrative reconciliation
- concurrency-sensitive payment handling
- reconciliation schemas/responses

Concurrency and financial correctness are load-bearing requirements.

Do not replace domain-level payment logic with provider-specific shortcuts.

---

## M5.10 — Courier Earnings Finance Slice

The courier financial foundation is now implemented as the first mobile-facing slice of S9 Payments & Finance.

Architecture decisions:

- courier balances are ledger-derived; no authoritative balance fields are stored on CourierProfile;
- a successful delivery creates exactly one CourierEarning linked to the order and courier;
- each earning creates one corresponding CourierLedgerEntry credit;
- earning amount is stored as integer kobo with NGN currency;
- the initial fixed earning policy is data-backed and seeded at ₦500 per completed delivery;
- the earning policy can be changed by replacing the active policy record;
- courier finance endpoints are restricted to verified couriers and scoped to the authenticated courier;
- withdrawal execution is intentionally deferred to the S9 withdrawal capability.

Implemented endpoints:

GET /courier/earnings
GET /courier/earnings/history

The complete-delivery transaction now creates the earning and ledger credit together with the delivered order state change.

Verification coverage includes:

- one earning per completed delivery;
- duplicate completion protection;
- configurable earning policy;
- courier ownership scoping;
- verified-courier authorization;
- earnings history API.

## 12. Completed Backend Sprints

### S1 — Backend Foundation
Complete.

Includes:
- FastAPI foundation
- environment
- first endpoint
- Git/GitHub
- project structure
- initial debugging

### S2 — Core API
Complete.

Includes:
- routers
- schemas
- CRUD
- users
- orders
- pharmacies
- dependency injection

### S3 — Database & Order Ownership
Complete.

Includes:
- SQLAlchemy
- SQLite
- Alembic
- patient ownership
- pharmacy-aware orders
- migrations
- admin pharmacy management

### S4 — Authorization & RBAC
Complete.

Includes:
- JWT authentication
- role authorization
- ownership enforcement
- 401/403/404 semantics
- isolated test database

### S5 — Order State Machine
Complete.

Includes:
- lifecycle states
- transition validation
- transition endpoints
- order immutability after processing begins
- pharmacy immutability
- ownership enforcement
- HTTP-level state-machine tests

### S6 — Pharmacy & Pharmacist System
Complete.

Includes:
- pharmacist profiles
- pharmacy relationships
- pharmacist verification foundations
- pharmacist-specific authorization

### S7 — Courier & Delivery System
Complete.

Includes:
- courier profiles
- courier verification
- courier ownership
- delivery assignment
- start delivery
- complete delivery
- delivery authorization

### S8 — Prescription & Medication Safety
Complete.

Includes:
- prescription model
- prescription-required orders
- pharmacist review
- approval/rejection
- audit trail
- medication safety state machine
- protected order processing

### S9 — Payments & Finance
In progress.

---

## 13. Mobile Integration Roadmap

The backend is developed alongside the Flutter mobile application.

Mobile milestones currently completed:

```text
M1 — Flutter Foundation            ✅
M2 — Authentication & Session      ✅
M3 — Patient Core Experience       ✅
M4 — Pharmacist Experience         🔄
```

M4 current sub-capabilities:

```text
M4.1 Pharmacist foundation                 ✅
M4.2 Pharmacist dashboard                  ✅
M4.3 Pharmacist orders                     ✅
M4.4 Pharmacist order review               ✅
M4.5 Prescription review                   ✅
M4.6 Prescription processing gate          ✅
M4.7 Ready-for-delivery workflow           🔄
```

The intended development rhythm is:

```text
Backend capability
       ↓
Mobile capability
       ↓
Integration
       ↓
Tests
       ↓
Checkpoint
       ↓
Next capability
```

---

## 14. Current Development Checkpoint

**Current capability:** M4.7 — Pharmacist Ready-for-Delivery Workflow.

The backend implementation exists.

The mobile implementation exists.

The remaining checkpoint is to ensure the backend test/runtime environment correctly loads all registered routers and that the M4.7 tests pass.

At the latest checkpoint the backend suite reported:

```text
2 failed, 97 passed, 2 warnings
```

The failures were:

```text
test_verified_pharmacist_can_mark_processing_order_ready
Expected 200
Received 404

test_pharmacist_cannot_mark_pending_order_ready
Expected 409
Received 404
```

The repository already contains:

```text
POST /orders/{order_id}/ready
```

and `app/main.py` explicitly registers the orders router.

Therefore, future work should first resolve the application/test loading problem rather than redesigning the ready-for-delivery feature.

### Immediate next step

Inspect the test/application loading path and fix why the FastAPI runtime used by the test suite is not exposing the registered routers.

Do not:
- add `/api/v1`
- change the expected 200/409 behavior
- weaken the tests
- redesign routing
- create a temporary branch

After the issue is fixed:

1. Run the backend test suite.
2. Confirm M4.7 is clean.
3. Commit/checkpoint the result.
4. Continue to the next roadmap capability.

---

## 15. Testing Standards

Every capability should have appropriate coverage at the relevant layers:

### Unit/domain tests
Validate business rules and state transitions.

### Repository/API tests
Validate API calls, response mapping, and persistence behavior.

### HTTP tests
Validate:
- authentication
- authorization
- ownership
- status codes
- state transitions

### Regression rule

A new feature must not silently break existing capabilities.

Do not modify tests simply to make implementation pass unless the test itself contradicts the established product contract.

---

## 16. Known Development Environment

Backend local development uses a Python virtual environment.

Typical commands:

```powershell
.venv\Scripts\Activate.ps1
pytest
```

The user runs backend tests locally and reports the results.

The user does not want repetitive diagnostic command chains. Prefer inspecting the repository and making the smallest correct fix.

---

### Run with Docker (added 27 Nov 2026)

Docker runs the backend the same way on any machine: Python 3.12.7 (the version Render uses) and PostgreSQL 17 (the version Supabase uses). It is for local development only; Render still builds natively and does not use these files.

**Files:** `Dockerfile` (the API, runs as a non-root user, health check on `/health`), `docker-compose.yml` (`db` = PostgreSQL 17, `api` = the backend, `test` = the test suite), `.dockerignore`, `.env.example`, and `.github/workflows/docker-tests.yml` (GitHub runs the container tests on every push to `launch/nov`).

**First run**

```powershell
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
# Edit .env: change SECRET_KEY, POSTGRES_PASSWORD and ADMIN_PASSWORD.
docker compose up --build     # first build takes a few minutes
```

- API: http://127.0.0.1:8000 (health: http://127.0.0.1:8000/health, docs: http://127.0.0.1:8000/docs).
- Migrations and the admin seed run on every start, exactly as on Render (`start.sh`).
- Stop: `Ctrl+C`, or `docker compose down`. Your data stays in the `pgdata` volume. `docker compose down -v` deletes it (fresh database).

**Tests**

```powershell
docker compose run --rm test
```

The `test` service ignores your `.env`, has no network access and uses a throwaway SQLite file, so tests cannot touch your local data or any real service.

**Rules**

- `.env` is never committed and never copied into the image (`.gitignore`, `.dockerignore`). The image contains no secrets; every setting comes in at run time.
- Paystack **test** keys only (`sk_test_...`). The server refuses a live key unless `APP_ENV=production`, in Docker too.
- The database (5432) and API (8000) listen on `127.0.0.1` only, so other devices on your network cannot reach them.
- Never put a production `DATABASE_URL` in your local `.env`; Compose sets the local one anyway.

**Windows notes**

- Install Docker Desktop with the **WSL 2** backend. Windows 10 22H2 or later, or Windows 11.
- Turn on virtualization in the BIOS/UEFI (Intel VT-x or AMD-V/SVM) if Docker Desktop says it is off.
- RAM: 8 GB minimum, 16 GB recommended. Disk: keep about 10 GB free for images and the database.
- Faster file access: clone the repo inside WSL (for example `~/code` in Ubuntu) rather than under `C:\`.
- `.gitattributes` keeps `start.sh` in Unix line endings. If the API still exits with `/bin/sh^M` or "no such file", run `git config --global core.autocrlf input`, delete the folder and clone again.

---

## 17. Backend Roadmap — Next Major Capabilities

After the current M4.7 integration checkpoint:

### M4 — Pharmacist Experience
Finish remaining pharmacist operational capabilities.

### M5 — Courier Experience
Build the dedicated courier mobile experience against the existing courier backend.

### Integration 1
Integrate patient, pharmacist, and courier workflows.

### S9 / M6 — Payments
Complete backend payment/finance domain and connect mobile payments.

### S10 / M7 — Medicine Catalog & Inventory
Medicine catalog, pharmacy inventory, availability, and ordering integration.

### S11 / M8 — Tracking & Notifications
Order tracking, status notifications, and user-facing delivery state.

### S12 / M9 — Dispatch & Advanced Courier Experience
Advanced dispatch and logistics.

### S13 / M10 — Patient Care
Expand care functionality.

### S14 / M11 — Production Infrastructure
Production-grade mobile/backend infrastructure.

### S15 / M12 — Security & Compliance
Healthcare security, privacy, regulatory and compliance hardening.

### S16 / M13 — API Hardening
Reliability, error handling, resilience, performance and API stability.

### S17 / M14 — AI Layer
OSBRONT AI capabilities.

### S18 / M15 — Analytics
Operational and product analytics interfaces.

### S19 / M16 — Localization & Multi-Country
Multi-country African expansion.

### S20 / M17 — Advanced Delivery
Advanced logistics and delivery experience.

### S21 / M18 — Launch
Final integration and OSBRONT launch.

---

## 18. Architectural Principles

### Security first
Healthcare and financial operations must be protected by explicit authorization and ownership checks.

### Domain correctness
Business rules belong in the domain/CRUD/service layer rather than being duplicated across routers.

### State-machine integrity
Order status changes must respect the defined transition graph.

### Verification integrity
Professional verification must be enforced server-side, not trusted solely to the mobile client.

### Provider independence
Financial domain logic must remain independent of payment providers where practical.

### Testability
Dependencies should be injectable where that materially improves deterministic tests.

### Backward compatibility
Existing mobile clients depend on established endpoint paths and response structures.

### Incremental evolution
Build the smallest complete capability, verify it, then proceed.

---

## 19. AI/Agent Context

When an AI agent is asked to continue OSBRONT backend development, it should:

1. Read this file first.
2. Inspect the current repository state.
3. Identify the current roadmap checkpoint.
4. Preserve completed architecture.
5. Inspect the relevant backend/mobile contract before editing.
6. Implement only the requested capability.
7. Add or update tests.
8. Report exactly what changed.
9. Never claim verification that was not actually performed.

This document is a **build-context document**, not a replacement for source code, tests, migrations, or the development log.

When implementation differs from this document, inspect the repository and update this document rather than blindly trusting stale text.

---

## 20. Source of Truth Hierarchy

When information conflicts, use this order:

1. Current source code
2. Current automated tests
3. Current database migrations/schema
4. Current API contracts
5. This BUILD.md
6. DEVLOG.md
7. Historical conversation/context

The build document should be updated whenever a major architectural or roadmap milestone changes.

---

**Last documented checkpoint:** M4.7 — Pharmacist Ready-for-Delivery Workflow  
**Backend branch:** `main`  
**Mobile branch:** `ci/firebase-field-testing`
