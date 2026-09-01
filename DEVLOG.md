PROJECT AEGIS — DEVELOPMENT LOG

Project Overview
├── Mission
├── Vision
├── Architecture
└── Technology Stack

Sprint 1 — Backend Foundation
├── Environment setup
├── FastAPI
├── Virtual environment
├── First endpoint
├── Git/GitHub
├── .gitignore
├── Initial debugging
└── Lessons learned

Sprint 2 — Core API
├── Routers
├── Pydantic schemas
├── CRUD
├── Orders
├── Pharmacies
├── Users
├── Dependency injection
└── API structure

Sprint 3 — Database & Order Ownership
├── SQLAlchemy
├── SQLite
├── Alembic
├── Database migrations
├── patient_id
├── Pharmacy-aware orders
├── Patient ownership
├── Admin pharmacy management
└── Migration debugging

Sprint 4 — Authorization & RBAC
├── Authentication vs authorization
├── Role dependencies
├── Patient/Courier/Admin
├── Admin order visibility
├── Resource ownership
├── 401 / 403 / 404 behavior
├── API-level tests
├── Isolated test database
├── 13 tests
└── Dependency technical debt

Sprint 5 — Order State Machine
├── Order lifecycle states
├── Valid state transitions
├── Invalid transition protection
├── Dedicated transition endpoint
├── Order immutability
├── Pharmacy immutability
├── Ownership enforcement
├── HTTP-level transition tests
├── 28 tests
└── Pharmacist/Courier transition authorization deferred

Architecture Evolution
├── Router
├── Security
├── CRUD
├── SQLAlchemy
└── Database

Key Lessons
├── Backend architecture
├── Database design
├── Authentication
├── Authorization
└── Testing


## Sprint 6.5 — Courier & Delivery Operations

**Status:** ✅ Complete  
**Date:** September 1, 2026

### Objective

Extend the Aegis order lifecycle with secure courier delivery operations, including courier ownership, delivery assignment, pickup/start-delivery, and delivery completion.

### Implemented

- Added `courier_id` to the `Order` model.
- Added a foreign key from `orders.courier_id` to `users.id`.
- Created an Alembic migration for courier ownership.
- Added SQLite-compatible batch migration handling.
- Added courier assignment functionality.
- Added verified courier authorization for delivery operations.
- Added `require_verified_courier()` security dependency.
- Added courier start-delivery operation.
- Added courier delivery completion operation.
- Enforced courier ownership of assigned orders.
- Prevented one courier from operating on another courier's delivery.
- Prevented unverified couriers from performing delivery operations.
- Prevented patients and pharmacists from performing courier delivery operations.
- Enforced valid order state transitions.
- Preserved `delivered` as a terminal order state.

### Courier Delivery Lifecycle

```text
READY_FOR_DELIVERY
        │
        │ Verified courier assigned
        ▼
OUT_FOR_DELIVERY
        │
        │ Assigned courier completes delivery
        ▼
DELIVERED 🔒
