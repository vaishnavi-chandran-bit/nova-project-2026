"""Thin SQLite wrapper (one short-lived connection per call)."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


class Database:
    def __init__(self, path="nova.db"):
        self.path = str(path)
        with self.connect() as conn:
            conn.executescript(SCHEMA.read_text())

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def clear(self):
        """Delete all rows and restart id counters (used by the demo reset)."""
        with self.connect() as conn:
            for table in ("assignments", "emergencies", "resources"):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")
