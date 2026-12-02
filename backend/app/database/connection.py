from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.core.config import settings


@lru_cache
def engine():
    database = create_engine(settings().db_url(), pool_pre_ping=True)
    if database.dialect.name == "sqlite":

        @event.listens_for(database, "connect")
        def configure_sqlite(connection, _record):
            connection.execute("PRAGMA busy_timeout=5000")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")

        @event.listens_for(database, "begin")
        def begin_sqlite(connection):
            operation = (
                "BEGIN IMMEDIATE" if connection.get_execution_options().get("write") else "BEGIN"
            )
            connection.exec_driver_sql(operation)

        @event.listens_for(database, "connect")
        def disable_legacy_transactions(connection, _record):
            connection.isolation_level = None

    return database


def get_db() -> Iterator[Session]:
    with Session(engine(), expire_on_commit=False) as session:
        yield session


def get_write_db() -> Iterator[Session]:
    with Session(engine().execution_options(write=True), expire_on_commit=False) as session:
        yield session
