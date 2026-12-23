from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import settings

engine_options = {}
if settings.database_url.startswith("postgresql"):
    # Keep /metrics dependency checks bounded when PostgreSQL is unavailable.
    engine_options["connect_args"] = {"connect_timeout": 1}
engine = create_engine(settings.database_url, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
