"""Hub SQLite database: schema, WAL setup, retention."""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

# Telemetry DB lives alongside the project, NOT in memory.db
TELEMETRY_DB = Path("D:/memory-pulse/telemetry.db")

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS heartbeats (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id   TEXT    NOT NULL,
    ts           REAL    NOT NULL,
    cpu_pct      REAL,
    ram_json     TEXT,
    disk_json    TEXT,
    gpu_json     TEXT,
    services_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_hb_machine_ts
    ON heartbeats(machine_id, ts);

CREATE TABLE IF NOT EXISTS hook_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id   TEXT    NOT NULL,
    ts           REAL    NOT NULL,
    hook_name    TEXT    NOT NULL,
    session_id   TEXT,
    success      INTEGER NOT NULL,
    duration_ms  REAL,
    error        TEXT
);

CREATE INDEX IF NOT EXISTS idx_he_machine_ts
    ON hook_events(machine_id, ts);
CREATE INDEX IF NOT EXISTS idx_he_session
    ON hook_events(session_id);
CREATE INDEX IF NOT EXISTS idx_he_hook_name
    ON hook_events(hook_name, ts);
"""

_RETENTION_DAYS = 30


def init_db(path: Path = TELEMETRY_DB) -> None:
    """Create tables, set WAL mode. Safe to call on every startup."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(_SCHEMA)
    conn.commit()
    conn.close()


@contextmanager
def get_conn(path: Path = TELEMETRY_DB):
    """Read-write connection context manager."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def get_ro_conn(path: Path = TELEMETRY_DB):
    """Read-only connection context manager (safe to use from TUI)."""
    uri = f"file:{path}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        yield conn
    except Exception:
        raise
    finally:
        conn.close()


def run_retention(path: Path = TELEMETRY_DB) -> tuple[int, int]:
    """Delete rows older than RETENTION_DAYS. Returns (hb_deleted, he_deleted)."""
    cutoff = time.time() - (_RETENTION_DAYS * 86400)
    with get_conn(path) as conn:
        hb = conn.execute(
            "DELETE FROM heartbeats WHERE ts < ?", (cutoff,)
        ).rowcount
        he = conn.execute(
            "DELETE FROM hook_events WHERE ts < ?", (cutoff,)
        ).rowcount
    # WAL checkpoint in a fresh connection after the write transaction commits
    try:
        chk = sqlite3.connect(str(path))
        chk.execute("PRAGMA wal_checkpoint(PASSIVE)")
        chk.close()
    except Exception:
        pass  # Non-critical — WAL auto-checkpoints anyway
    return hb, he


def db_exists(path: Path = TELEMETRY_DB) -> bool:
    return path.exists()
