from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from . import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
make_db = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    with make_db() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]
