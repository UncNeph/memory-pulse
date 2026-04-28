"""Collector: SQLite memory.db (read-only journal stats)."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from memory_pulse.config import JOURNAL_DB
from .base import CollectorResult

SOURCE = "journal"


def _query_journal(db_path: Path) -> dict:
    """Open memory.db read-only and pull stats. Returns dict."""
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()

        # Total journal entries
        try:
            cur.execute("SELECT COUNT(*) FROM journal")
            entries = cur.fetchone()[0]
        except sqlite3.OperationalError:
            entries = 0

        # Distinct session IDs in journal
        try:
            cur.execute("SELECT COUNT(DISTINCT session_id) FROM journal")
            sessions_in_journal = cur.fetchone()[0]
        except sqlite3.OperationalError:
            sessions_in_journal = 0

        # Knowledge/memory rows
        try:
            cur.execute("SELECT COUNT(*) FROM knowledge")
            knowledge = cur.fetchone()[0]
        except sqlite3.OperationalError:
            knowledge = 0

        # Last entry timestamp
        try:
            cur.execute(
                "SELECT timestamp FROM journal ORDER BY rowid DESC LIMIT 1"
            )
            row = cur.fetchone()
            last_entry_ts = row[0] if row else None
        except sqlite3.OperationalError:
            last_entry_ts = None

        # DB file size
        db_size_bytes = db_path.stat().st_size if db_path.exists() else 0

        return {
            "entries": entries,
            "sessions_in_journal": sessions_in_journal,
            "knowledge": knowledge,
            "last_entry_ts": last_entry_ts,
            "db_size_bytes": db_size_bytes,
        }
    finally:
        conn.close()


async def collect() -> CollectorResult:
    t0 = time.monotonic()

    if not JOURNAL_DB.exists():
        return CollectorResult.failure(
            SOURCE,
            f"DB not found: {JOURNAL_DB}",
            (time.monotonic() - t0) * 1000,
        )

    try:
        import asyncio
        data = await asyncio.get_event_loop().run_in_executor(
            None, _query_journal, JOURNAL_DB
        )
        return CollectorResult.ok(
            source=SOURCE,
            data=data,
            latency_ms=(time.monotonic() - t0) * 1000,
        )
    except Exception as exc:
        return CollectorResult.failure(
            SOURCE, str(exc), (time.monotonic() - t0) * 1000
        )


# ── Standalone test ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import asyncio, json

    result = asyncio.run(collect())
    print(f"healthy={result.healthy}  latency={result.latency_ms:.1f}ms")
    if result.error:
        print(f"error: {result.error}")
    else:
        print(json.dumps(result.data, indent=2, default=str))
