from collections.abc import Generator

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings


class Base(DeclarativeBase):
    pass


engine_options: dict[str, object] = {}
if settings.database_url.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
    if settings.database_url.endswith(":memory:"):
        engine_options["poolclass"] = StaticPool

engine = create_engine(settings.database_url, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema_compatibility(database_engine: Engine = engine) -> None:
    if database_engine.dialect.name != "sqlite":
        return

    with database_engine.begin() as connection:
        if "chat_messages" not in inspect(connection).get_table_names():
            return
        column_names = {
            column["name"]
            for column in inspect(connection).get_columns("chat_messages")
        }
        if "sources_json" not in column_names:
            connection.exec_driver_sql(
                "ALTER TABLE chat_messages ADD COLUMN sources_json TEXT"
            )
