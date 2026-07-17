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




# Sprint 5 -