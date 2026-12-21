from __future__ import annotations

import sqlite3
from pathlib import Path


def connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


def initialize(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            recipients TEXT NOT NULL,
            subject TEXT NOT NULL,
            body_text TEXT NOT NULL,
            received_at TEXT NOT NULL,
            guardian_verdict TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'legacy'
        );
        CREATE TABLE IF NOT EXISTS rankings (
            message_id TEXT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            score REAL NOT NULL,
            features_json TEXT NOT NULL,
            reason TEXT NOT NULL,
            rank INTEGER NOT NULL UNIQUE,
            computed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sync_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS actions (
            id TEXT PRIMARY KEY,
            message_id TEXT REFERENCES messages(id),
            type TEXT NOT NULL,
            risk TEXT NOT NULL,
            status TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            guardian_verdict TEXT NOT NULL,
            approval_id TEXT,
            result_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT NOT NULL,
            actor TEXT NOT NULL,
            event TEXT NOT NULL,
            details_json TEXT NOT NULL
        );
        """
    )
    message_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(messages)")
    }
    if "source" not in message_columns:
        connection.execute(
            "ALTER TABLE messages ADD COLUMN source TEXT NOT NULL DEFAULT 'legacy'"
        )
    connection.commit()
