"""Collector: Session capture pipeline (3-stage: Tracked, Journaled, Ingested)."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from memory_pulse.config import (
    PROJECTS_DIR,
    OFFSETS_DIR,
    JOURNAL_DB,
    MEMORYWEB_URL,
    BASELINE_DATE,
    COLLECTOR_TIMEOUT_S,
)
from .base import CollectorResult

SOURCE = "sessions"


def get_session_start(jsonl_path: Path) -> datetime | None:
    """Read first line of JSONL, extract timestamp. Fast — reads <1KB."""
    try:
        with open(jsonl_path, "r", encoding="utf-8", errors="replace") as f:
            first_line = f.readline()
        entry = json.loads(first_line)
        ts_str = entry.get("timestamp")
        if ts_str:
            dt = datetime.fromisoformat(ts_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
    except Exception:
        pass
    # Fallback: file creation time (Windows ctime = creation time)
    try:
        return datetime.fromtimestamp(jsonl_path.stat().st_ctime, tz=timezone.utc)
    except Exception:
        return None


def _find_jsonl_files(projects_dir: Path) -> list[Path]:
    """Glob for .jsonl session files in ~/.claude/projects/C--Users-techai/"""
    if not projects_dir.exists():
        return []
    return list(projects_dir.glob("*.jsonl"))


def _get_offset_session_ids(offsets_dir: Path) -> set[str]:
    """Return set of session IDs that have an offset file."""
    if not offsets_dir.exists():
        return set()
    return {p.stem for p in offsets_dir.iterdir() if p.is_file()}


def _get_offset_value(offsets_dir: Path, session_id: str) -> int | None:
    """Read numeric offset from offset file."""
    offset_file = offsets_dir / session_id
    try:
        return int(offset_file.read_text().strip())
    except Exception:
        return None


def _get_journaled_sessions(db_path: Path) -> dict[str, int]:
    """Return {session_id: row_count} for sessions in journal table."""
    if not db_path.exists():
        return {}
    result: dict[str, int] = {}
    try:
        uri = f"file:{db_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT session_id, COUNT(*) FROM journal GROUP BY session_id"
            )
            for row in cur.fetchall():
                result[row[0]] = row[1]
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
    except Exception:
        pass
    return result


async def _get_ingested_paths(mw_url: str) -> set[str]:
    """Query MemoryWeb for source paths to check ingestion."""
    try:
        import httpx
        async with httpx.AsyncClient(timeout=COLLECTOR_TIMEOUT_S) as client:
            resp = await client.get(f"{mw_url}/api/sources", params={"limit": 1000})
            if resp.status_code != 200:
                return set()
            body = resp.json()
            # sources may be list or {items: list}
            items = body if isinstance(body, list) else body.get("items", body.get("sources", []))
            return {str(src.get("path", "")) for src in items if src.get("path")}
    except Exception:
        return set()


def _session_id_from_path(jsonl_path: Path) -> str:
    """Extract session ID (stem without extension) from JSONL path."""
    return jsonl_path.stem


def _get_file_info(jsonl_path: Path) -> dict[str, Any]:
    """Return size and message count estimate for a JSONL file."""
    try:
        stat = jsonl_path.stat()
        size_bytes = stat.st_size
        # Count lines as proxy for message count
        with open(jsonl_path, "r", encoding="utf-8", errors="replace") as f:
            msg_count = sum(1 for _ in f)
        return {"size_bytes": size_bytes, "msg_count": msg_count}
    except Exception:
        return {"size_bytes": 0, "msg_count": 0}


async def collect() -> CollectorResult:
    t0 = time.monotonic()
    try:
        import asyncio
        loop = asyncio.get_event_loop()

        # 1. Find all JSONL files
        all_jsonl = await loop.run_in_executor(None, _find_jsonl_files, PROJECTS_DIR)

        # 2. Filter to post-baseline sessions
        session_starts: dict[str, datetime | None] = {}
        for p in all_jsonl:
            sid = _session_id_from_path(p)
            start = get_session_start(p)
            session_starts[sid] = start

        post_baseline = {
            sid: p
            for p, sid in [(_p, _session_id_from_path(_p)) for _p in all_jsonl]
            if (session_starts.get(sid) or datetime.min.replace(tzinfo=timezone.utc)) >= BASELINE_DATE
        }

        total_sessions = len(post_baseline)

        # 3. Stage 1 — Tracked (has offset file)
        tracked_ids = await loop.run_in_executor(None, _get_offset_session_ids, OFFSETS_DIR)
        tracked_count = sum(1 for sid in post_baseline if sid in tracked_ids)

        # 4. Stage 2 — Journaled (rows in journal table)
        journaled_map = await loop.run_in_executor(None, _get_journaled_sessions, JOURNAL_DB)
        journaled_count = sum(1 for sid in post_baseline if sid in journaled_map)

        # 5. Stage 3 — Ingested (MemoryWeb has source record)
        ingested_paths = await _get_ingested_paths(MEMORYWEB_URL)
        ingested_count = sum(
            1 for sid, p in post_baseline.items()
            if str(p) in ingested_paths or p.name in ingested_paths
        )

        # 6. Build per-session table
        sessions_table: list[dict[str, Any]] = []
        for sid, jsonl_path in sorted(
            post_baseline.items(),
            key=lambda kv: session_starts.get(kv[0]) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )[:20]:  # Most recent 20
            file_info = await loop.run_in_executor(None, _get_file_info, jsonl_path)
            offset_val = await loop.run_in_executor(None, _get_offset_value, OFFSETS_DIR, sid)
            sessions_table.append({
                "session_id": sid[:8],
                "full_id": sid,
                "started": session_starts.get(sid),
                "msg_count": file_info["msg_count"],
                "size_bytes": file_info["size_bytes"],
                "journaled_rows": journaled_map.get(sid, 0),
                "is_journaled": sid in journaled_map,
                "is_ingested": (
                    str(jsonl_path) in ingested_paths or jsonl_path.name in ingested_paths
                ),
                "has_offset": sid in tracked_ids,
                "offset_value": offset_val,
            })

        data = {
            "total_sessions": total_sessions,
            "tracked_count": tracked_count,
            "journaled_count": journaled_count,
            "ingested_count": ingested_count,
            "sessions": sessions_table,
        }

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
        d = result.data
        print(f"Sessions since baseline: {d['total_sessions']}")
        print(
            f"  Tracked:   {d['tracked_count']}/{d['total_sessions']}"
            f"  Journaled: {d['journaled_count']}/{d['total_sessions']}"
            f"  Ingested:  {d['ingested_count']}/{d['total_sessions']}"
        )
        for s in d["sessions"][:5]:
            print(
                f"  {s['session_id']}  msgs={s['msg_count']}  "
                f"journaled={'●' if s['is_journaled'] else '○'}  "
                f"ingested={'●' if s['is_ingested'] else '○'}"
            )
