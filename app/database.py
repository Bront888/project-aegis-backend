from app.config import DATABASE_URL
from sqlalchemy import create_engine
from app.models import Base
from sqlalchemy.orm import sessionmaker


engine = create_engine(DATABASE_URL)


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)
