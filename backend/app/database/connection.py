"""Build SQLite engines and transaction-capable session factories."""

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def create_database(database_url: str) -> tuple[Engine, sessionmaker[Session]]:
    """Enable foreign keys on every connection and share in-memory test databases."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        raise ValueError("The CLMS prototype requires a SQLite database URL.")

    pool_options = {}
    if url.database in (None, "", ":memory:"):
        pool_options["poolclass"] = StaticPool
    engine = create_engine(url, connect_args={"check_same_thread": False}, **pool_options)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine, sessionmaker(engine, expire_on_commit=False)
