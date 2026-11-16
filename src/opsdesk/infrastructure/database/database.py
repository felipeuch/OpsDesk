import sqlite3
from pathlib import Path
from datetime import datetime


DATABASE_DIR = Path(
    r"C:\ProgramData\OpsDesk\database"
)

DATABASE_PATH = DATABASE_DIR / "opsdesk.db"


def get_connection():
    DATABASE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    connection = sqlite3.connect(
        DATABASE_PATH
    )

    connection.row_factory = sqlite3.Row

    return connection


def column_exists(
    connection,
    table_name: str,
    column_name: str,
):
    cursor = connection.execute(
        f"PRAGMA table_info({table_name})"
    )

    columns = [
        row["name"]
        for row in cursor.fetchall()
    ]

    return column_name in columns


def initialize_database():
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS executions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                module_id TEXT NOT NULL,
                module_name TEXT NOT NULL,

                started_at TEXT NOT NULL,
                finished_at TEXT,

                status TEXT NOT NULL,

                username TEXT,

                total INTEGER DEFAULT 0,
                processed INTEGER DEFAULT 0,
                errors INTEGER DEFAULT 0,
                skipped INTEGER DEFAULT 0,

                duration_seconds REAL DEFAULT 0,

                message TEXT,

                log_path TEXT
            )
            """
        )

        # Migración para instalaciones que ya
        # tenían la tabla executions creada.
        if not column_exists(
            connection,
            "executions",
            "log_path",
        ):
            connection.execute(
                """
                ALTER TABLE executions
                ADD COLUMN log_path TEXT
                """
            )

        connection.commit()


def save_execution(
    module_id: str,
    module_name: str,
    started_at: datetime,
    finished_at: datetime,
    status: str,
    username: str | None,
    total: int,
    processed: int,
    errors: int,
    skipped: int,
    message: str = "",
    log_path: str | None = None,
):
    duration = (
        finished_at - started_at
    ).total_seconds()

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO executions (
                module_id,
                module_name,
                started_at,
                finished_at,
                status,
                username,
                total,
                processed,
                errors,
                skipped,
                duration_seconds,
                message,
                log_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                module_id,
                module_name,
                started_at.isoformat(),
                finished_at.isoformat(),
                status,
                username,
                total,
                processed,
                errors,
                skipped,
                duration,
                message,
                log_path,
            ),
        )

        connection.commit()

        return cursor.lastrowid


def get_executions():
    with get_connection() as connection:
        cursor = connection.execute(
            """
            SELECT *
            FROM executions
            ORDER BY id DESC
            """
        )

        return cursor.fetchall()