from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.core.config import Settings


class Database:
    def __init__(self, settings: Settings):
        self.engine = create_engine(settings.database_url, connect_args={"timeout": 10})
        event.listen(self.engine, "connect", configure_sqlite)

    @contextmanager
    def read(self):
        with Session(self.engine, expire_on_commit=False) as session:
            yield session

    @contextmanager
    def write(self):
        with self.read() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            yield session
            session.commit()


def configure_sqlite(connection, _record):
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()
