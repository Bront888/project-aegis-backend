# Sprint 1 - Milestone 1

## Learned
- Created a FastAPI project.
- Understood virtual environments.
- Built my first API endpoint.
- Learned how .gitignore works.
- Made my first professional Git commit.

## Challenges
- Accidentally deleted .venv.
- Forgot to save .gitignore.
- Learned how to recover both.

## Reflection
Today I realized mistakes are recoverable if I debug them methodically.



# Sprint 2 - Building Real APIs

## Learned
- Built GET and POST API endpoints.
roject into a modular architecture using `APIRouter`.
- Separated responsibilities into dedicated files (`database.py`, `models.py`, `schemas.py`, `dependencies.py`, and `routers/`).

## Challenges
- Understanding the purpose of SQLAlchemy Sessions.
- Differentiating SQLAlchemy models from Pydantic schemas.
- Understanding why `db.add()` is only used for new objects.
- Learning the difference between `return` and `yield` in dependency injection.
- Refactoring a working application without breaking functionality.

## Reflection
This sprint shifted my mindset from writing endpoints to designing backend systems. I learned that good software isn't just about making features work—it's about organizing code so it remains maintainable, scalable, and easy for other engineers to understand. Building my first complete CRUD API backed by a real database and refactoring it into a modular architecture made Project Aegis feel like a professional software project rather than a learning exercise.

## Metrics
- Files created: 4
  - schemas.py
  - dependencies.py
  - routers/orders.py
  - routers/pharmacies.py
- Files modified: 3
  - main.py
  - database.py
  - models.py
- Endpoints completed: 5 (Full CRUD for Orders)
- Database models: 1 (Order)
- Routers: 2






# Sprint 3 - SQLAlchemy & Database Persistence

## Learned
- Installed and configured SQLAlchemy.
- Connected the application to a SQLite database.
- Created a database engine and understood its role.
- Learned the purpose of an ORM and why it is used.
- Created the `Order` model using SQLAlchemy.
- Learned how `Base.metadata.create_all(engine)` creates database tables.
- Understood the role of SQLAlchemy Sessions.
- Created the first database-backed API endpoint.
- Persisted medicine orders in the database instead of memory.
- Learned how `db.add()`, `db.commit()`, and `db.refresh()` work together.
- Queried the database using `.query()`, `.filter()`, `.all()`, and `.first()`.
- Implemented proper `404 Not Found` handling with `HTTPException`.
- Completed the full CRUD lifecycle for the `Order` resource.

## Challenges
- Understanding how ORM differs from writing raw SQL.
- Understanding the purpose of SQLAlchemy Sessions.
- Knowing when to use `db.add()` and when it isn't needed.
- Learning how SQLAlchemy tracks objects during a session.
- Understanding how CRUD operations translate into database actions.

## Reflection
This sprint was my first experience building a backend that stores real data instead of relying on in-memory Python lists. I learned that databases become the application's source of truth, while SQLAlchemy provides a clean way to interact with them using Python objects. Completing CRUD for the `Order` model gave me confidence that I can build data-driven APIs.

## Metrics
- Database models added: 1 (`Order`)
- CRUD endpoints completed: 5
- Database tables created: 1
- New technologies learned:
  - SQLAlchemy
  - SQLite
  - ORM
- Git milestones: SQLAlchemy integration and CRUD implementation




# Sprint 4 - Architecture & Database Integration

## Learned
- Connected FastAPI to a SQLite database using SQLAlchemy.
- Understood the purpose of an ORM and how it maps Python classes to database tables.
- Created the `Order` model and generated database tables with `Base.metadata.create_all()`.
- Learned how SQLAlchemy Sessions work and why they track objects.
- Built a complete CRUD API for orders:
  - POST `/orders`
  - GET `/orders`
  - GET `/orders/{order_id}`
  - PUT `/orders/{order_id}`
  - DELETE `/orders/{order_id}`
- Learned how SQLAlchemy queries work using `.query()`, `.filter()`, `.all()`, and `.first()`.
- Learned the difference between creating and updating database records.
- Introduced FastAPI Dependency Injection using `Depends()` and `get_db()`.
- Learned how Python's `yield` is used to manage database sessions safely.
- Refactored the project into a modular architecture using `APIRouter`.
- Separated responsibilities into dedicated files (`database.py`, `models.py`, `schemas.py`, `dependencies.py`, and `routers/`).

## Challenges
- Understanding the purpose of SQLAlchemy Sessions.
- Differentiating SQLAlchemy models from Pydantic schemas.
- Understanding why `db.add()` is only used for new objects.
- Learning the difference between `return` and `yield` in dependency injection.
- Refactoring a working application without breaking functionality.

## Reflection
This sprint shifted my mindset from writing endpoints to designing backend systems. I learned that good software isn't just about making features work—it's about organizing code so it remains maintainable, scalable, and easy for other engineers to understand. Building my first complete CRUD API backed by a real database and refactoring it into a modular architecture made Project Aegis feel like a professional software project rather than a learning exercise.




# Sprint 5 – Clean Architecture & API Response Contracts

## Objective

Refactor the backend into a cleaner architecture by separating routing, business logic, and database access while introducing proper API response models.

---

## Completed

### CRUD Layer
- Created a dedicated `crud.py` module.
- Moved all database operations out of the routers.
- Implemented reusable CRUD functions for:
  - Create Order
  - Get All Orders
  - Get Single Order
  - Update Order
  - Delete Order

### Dependency Injection
- Created a reusable `get_db()` dependency.
- Replaced manual `SessionLocal()` creation with `Depends(get_db)`.
- Centralized database session management.

### Router Refactoring
- Simplified the order routes to delegate database operations to the CRUD layer.
- Routers now focus on:
  - Receiving requests
  - Calling CRUD functions
  - Returning responses
  - Handling HTTP exceptions

### Response Schemas
Created dedicated response schemas using Pydantic.

- `OrderResponse`
- `MessageResponse`

Configured ORM compatibility with:

```python
model_config = ConfigDict(from_attributes=True)
```

### Response Models
Added `response_model` to endpoints.

Examples:

- `response_model=OrderResponse`
- `response_model=list[OrderResponse]`
- `response_model=MessageResponse`

Benefits:
- Automatic response validation
- Response filtering
- Improved OpenAPI/Swagger documentation
- Explicit API contracts

### Error Handling
Maintained consistent `404 Not Found` handling for missing resources.

### Debugging
Resolved a parameter-order bug in `crud.delete_order()`.

Error encountered:

```text
AttributeError: 'int' object has no attribute 'query'
```

Root cause:
- The CRUD function parameters were declared in a different order from how they were passed by the router, causing the database session and `order_id` to be swapped.

Lesson learned:
- Ensure function signatures match how arguments are passed.
- Read the last lines of a traceback first—they usually point directly to the root cause.

---

## Architecture

```
HTTP Request
      │
      ▼
Router
      │
      ▼
CRUD Layer
      │
      ▼
SQLAlchemy Models
      │
      ▼
Database
      │
      ▼
Response Schema
      │
      ▼
HTTP Response
```

---

## Lessons Learned

- Routers should coordinate requests, not perform database operations.
- CRUD functions should remain independent of FastAPI.
- Dependency Injection makes database session management reusable.
- Request schemas validate incoming data.
- Response schemas define the API contract.
- Database models represent persistent storage.
- Only expose fields that clients are intended to see.
- Systematic debugging using tracebacks is faster than guessing.

---

## Outcome

Project Aegis now has a clean, layered backend architecture with:

- Reusable CRUD operations
- Dependency Injection
- Clear separation of concerns
- Dedicated request and response schemas
- Well-defined API contracts

The backend is now ready for Sprint 6: Authentication.




# DEVLOG

## Sprint 6 – Authentication Foundation

**Date:** 2026-07-21

### Objective

Build the foundation of Project Aegis authentication by implementing secure user registration using password hashing, reusable security utilities, and layered architecture.

---

### Completed

#### User Model

Created a SQLAlchemy `User` model with the following fields:

- `id`
- `full_name`
- `email` (unique)
- `phone_number` (unique)
- `hashed_password`
- `role`

#### Request & Response Schemas

Created:

- `UserCreate`
- `UserResponse`

Learned the importance of separating:

- Database models
- Request schemas
- Response schemas

Ensured sensitive fields like `hashed_password` are never returned to the client.

#### Security Module

Created `app/security.py` with reusable functions:

- `hash_password()`
- `verify_password()`

Configured Passlib with bcrypt.

#### User Registration

Implemented `POST /register`.

Registration flow:

1. Receive request.
2. Validate input.
3. Check for duplicate email.
4. Hash password.
5. Create user.
6. Save to database.
7. Return safe response.

#### Duplicate Email Protection

Added duplicate email detection before inserting into the database. Returns `409 Conflict` when an email is already registered.

#### Password Security

Implemented bcrypt password hashing. Verified that:

- Plain-text passwords are never stored.
- Password hashes differ even when users choose the same password.
- Password hashes are excluded from API responses.

---

### Architecture Improvements

Continued separation of concerns. Current structure:

```
Router
    │
    ▼
CRUD
    │
    ▼
Security
    │
    ▼
Database
```

Responsibilities:

| Layer | Responsibility |
|-------|-----------------|
| Router | HTTP layer |
| CRUD | Database operations |
| Security | Password hashing & verification |
| Schemas | Validation |
| Models | Database structure |

---

### Debugging Experience

Resolved multiple real-world issues, including:

- Passlib/bcrypt compatibility problem.
- Python package version mismatch.
- Incorrect CRUD logic for duplicate email detection.
- Router calling the wrong CRUD function.
- Parameter mismatch between router and CRUD.
- Debugging database queries using temporary logging.

Learned to debug by reading tracebacks instead of guessing.

---

### Key Lessons Learned

- Passwords should never be stored directly.
- Hash passwords before persistence.
- Use bcrypt for secure password hashing.
- Salt makes identical passwords produce different hashes.
- Request schemas and response schemas have different responsibilities.
- Keep HTTP logic out of the CRUD layer.
- Design the algorithm before writing code.
- Dependency versions matter as much as application code.

---

### Status

✅ **Secure user registration completed.**

**Next milestone:**

- User login
- Password verification
- JWT authentication
- Protected endpoints