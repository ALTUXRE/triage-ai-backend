from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
import os

# Format: postgresql://[username]:[password]@localhost/[database_name]
SQLALCHEMY_DATABASE_URL = "postgresql://postgres:postgres123@localhost/Triage_db3"

engine = create_engine(SQLALCHEMY_DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()