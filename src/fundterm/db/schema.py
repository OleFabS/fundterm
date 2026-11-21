from importlib.resources import files
from typing import Any

VERSION = 2


def migrate(connection: Any) -> int:
    connection.execute("BEGIN TRANSACTION")
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = connection.execute("SELECT version FROM schema_version").fetchone()
        current = row[0] if row else 0
        if current > VERSION:
            raise RuntimeError("Database was created by a newer fundterm version")
        migrations = files("fundterm.db").joinpath("migrations")
        for number in range(current + 1, VERSION + 1):
            connection.execute(migrations.joinpath(f"{number:03}.sql").read_text())
        connection.execute("DELETE FROM schema_version")
        connection.execute("INSERT INTO schema_version VALUES (?)", [VERSION])
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    return VERSION
