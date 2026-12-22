"""Create and open the LedgerMind SQLite database.

Run this file to create the database:

    python -m ledgermind.database
"""

import sqlite3
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
SCHEMA_FILE = PROJECT_FOLDER / "sql" / "schema.sql"
DATABASE_FILE = PROJECT_FOLDER / "data" / "ledgermind.db"


def connect(database_file=DATABASE_FILE):
    """Open the database. The caller closes the connection when finished."""
    connection = sqlite3.connect(database_file)
    # Lets us read columns by name, such as row["total_cents"].
    connection.row_factory = sqlite3.Row
    # SQLite only checks links between tables when this is turned on.
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_database(database_file=DATABASE_FILE):
    """Create any missing tables. Running it again keeps existing data."""
    Path(database_file).parent.mkdir(parents=True, exist_ok=True)
    connection = connect(database_file)
    try:
        connection.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    finally:
        connection.close()


if __name__ == "__main__":
    create_database()
    print(f"Database ready: {DATABASE_FILE}")
