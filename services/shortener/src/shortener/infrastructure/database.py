import os

from sqlalchemy.engine import (
    URL,
    make_url,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def database_url() -> URL:
    url = make_url(os.environ["DATABASE_URL"])
    if url.drivername not in {"postgresql", "postgresql+asyncpg"}:
        raise ValueError("DATABASE_URL must use postgresql or postgresql+asyncpg")
    return url.set(drivername="postgresql+asyncpg")
