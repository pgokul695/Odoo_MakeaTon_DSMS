from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings

engine = create_engine(
    settings.database_url,
    hide_parameters=True,
    connect_args={"options": "-c timezone=UTC"},
)


def database():
    with Session(engine, expire_on_commit=False) as session:
        yield session
        session.commit()


DB = Annotated[Session, Depends(database, scope="function")]
