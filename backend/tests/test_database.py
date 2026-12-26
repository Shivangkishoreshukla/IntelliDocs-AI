from sqlalchemy import create_engine, inspect

from app.database.database import ensure_schema_compatibility


def test_existing_chat_table_gets_sources_column(tmp_path) -> None:
    database_engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    try:
        with database_engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE chat_messages (id INTEGER PRIMARY KEY)"
            )

        ensure_schema_compatibility(database_engine)

        columns = {
            column["name"]
            for column in inspect(database_engine).get_columns("chat_messages")
        }
        assert "sources_json" in columns
    finally:
        database_engine.dispose()
