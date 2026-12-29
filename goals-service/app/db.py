from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from . import config
from .models import Base

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
make_db = sessionmaker(engine)


def create_tables() -> None:
    with engine.begin() as connection:
        # Кілька копій сервісу стартують разом. Без блокування дві з них могли б
        # одночасно створювати ту саму таблицю, і одна впала б з помилкою.
        connection.execute(text("SELECT pg_advisory_xact_lock(1)"))
        Base.metadata.create_all(connection)


def get_db() -> Iterator[Session]:
    with make_db() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]
