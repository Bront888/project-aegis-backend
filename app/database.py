from sqlalchemy import create_engine
from app.models import Base
from sqlalchemy.orm import sessionmaker

DATABASE_URL = "sqlite:///aegis.db"

engine = create_engine(DATABASE_URL)

Base.metadata.create_all(engine)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)

print("Database Initialized successfully.")
print(Base.metadata.tables.keys())