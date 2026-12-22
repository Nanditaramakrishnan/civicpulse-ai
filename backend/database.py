from collections.abc import Iterator

from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import Settings, get_settings

settings = get_settings()


def build_database_url(s: Settings) -> URL:
    return URL.create(
        drivername="postgresql+psycopg",
        username=s.db_user,
        password=s.db_password,
        host=s.db_host,
        port=s.db_port,
        database=s.db_name,
        query={"sslmode": s.db_sslmode} if s.db_sslmode else {},
    )


DATABASE_URL = build_database_url(settings)

# pool_pre_ping drops dead connections (e.g. after a managed DB restarts).
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Deterministic constraint names so Alembic can always drop/alter them.
# pk/fk/ix patterns match the names Postgres generated for the first migrations.
NAMING_CONVENTION = {
    "pk": "%(table_name)s_pkey",
    "fk": "%(table_name)s_%(column_0_name)s_fkey",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(column_0_label)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
