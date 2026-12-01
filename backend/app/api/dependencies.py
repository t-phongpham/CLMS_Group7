"""FastAPI dependencies to be reused by S4 routers."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from app.services import BackendServices


def get_db(request: Request) -> Iterator[Session]:
    """Provide a request-scoped session. Callers own explicit write transactions."""
    with request.app.state.sessions() as session:
        yield session


def get_services(request: Request) -> BackendServices:
    """Return the application's shared domain services."""
    return request.app.state.services
