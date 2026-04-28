"""Collector: Read telemetry.db (read-only) for hub-reported hook events.

Only active if telemetry.db exists (i.e., hub has been started at least once).
Returns empty/ok if DB doesn't exist — hub is optional.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from memory_pulse.hub.db import TELEMETRY_DB, db_exists, get_ro_conn
from memory_pulse.config import BASELINE_DATE
from .base import CollectorResult

SOURCE = "telemetry"

_KNOWN_HOOKS = ["pre_compact", "stop_journal", "mw_post", "soul_hook"]


def _read_telemetry() -> dict:
    if not db_exists():
        return {"hub_available": False}

    baseline_ts = BASELINE_DATE.timestamp()

    with get_ro_conn(TELEMETRY_DB) as conn:
        # Per-hook summary since baseline
        rows = conn.execute(
            """SELECT
                 hook_name,
                 MAX(ts) as last_fired_ts,
                 COUNT(*) as total_fires,
                 SUM(success) as success_count,
                 SUM(1 - success) as failure_count,
                 MAX(CASE WHEN success = 0 THEN error END) as last_error
               FROM hook_events
               WHERE ts >= ?
               GROUP BY hook_name
               ORDER BY last_fired_ts DESC""",
            (baseline_ts,),
        ).fetchall()
        hook_summary = {r["hook_name"]: dict(r) for r in rows}

        # Most recent event per hook (any time)
        recent_rows = conn.execute(
            """SELECT hook_name, MAX(ts) as last_ts, success
               FROM hook_events
               GROUP BY hook_name""",
        ).fetchall()
        last_fired = {r["hook_name"]: r["last_ts"] for r in recent_rows}

        # Latest machine heartbeat
        hb_row = conn.execute(
            """SELECT machine_id, MAX(ts) as last_ts
               FROM heartbeats
               GROUP BY machine_id
               ORDER BY last_ts DESC
               LIMIT 1"""
        ).fetchone()
        latest_heartbeat = dict(hb_row) if hb_row else None

        # Total events in DB
        total_events = conn.execute("SELECT COUNT(*) FROM hook_events").fetchone()[0]

    return {
        "hub_available": True,
        "hook_summary": hook_summary,     # {hook_name: {total_fires, success_count, ...}}
        "last_fired": last_fired,          # {hook_name: unix_ts}
        "latest_heartbeat": latest_heartbeat,
        "total_events": total_events,
    }


async def collect() -> CollectorResult:
    t0 = time.monotonic()
    try:
        import asyncio
        data = await asyncio.get_event_loop().run_in_executor(None, _read_telemetry)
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
