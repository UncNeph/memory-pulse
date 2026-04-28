"""Collector: hook_errors.log parser."""
from __future__ import annotations

import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from memory_pulse.config import HOOK_LOG, BASELINE_DATE
from .base import CollectorResult

SOURCE = "hooks"

# Timestamp pattern in hook_errors.log  e.g. [2026-03-07 14:22:11]
_TS_RE = re.compile(r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")
# Hook name pattern after timestamp  e.g.  [stop_journal]  or  [pre_compact]
_HOOK_RE = re.compile(r"\[([a-zA-Z_]+)\]")


class _ParsedEntry(NamedTuple):
    ts: datetime
    hook: str
    message: str


def _parse_log(log_path: Path) -> list[_ParsedEntry]:
    """Parse hook_errors.log into structured entries. Fast line scan."""
    entries: list[_ParsedEntry] = []
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.rstrip()
                if not line:
                    continue

                ts_match = _TS_RE.search(line)
                if not ts_match:
                    continue
                try:
                    ts = datetime.strptime(
                        ts_match.group(1), "%Y-%m-%d %H:%M:%S"
                    ).replace(tzinfo=timezone.utc)
                except ValueError:
                    continue

                # Find hook name — second bracketed token after timestamp
                after_ts = line[ts_match.end():]
                hook_match = _HOOK_RE.search(after_ts)
                hook = hook_match.group(1) if hook_match else "unknown"

                # Rest is message
                msg_start = hook_match.end() if hook_match else 0
                message = after_ts[msg_start:].strip(" :")

                entries.append(_ParsedEntry(ts=ts, hook=hook, message=message))
    except FileNotFoundError:
        pass
    return entries


def _compute_stats(entries: list[_ParsedEntry]) -> dict:
    total = len(entries)
    since_fix = sum(1 for e in entries if e.ts >= BASELINE_DATE)

    by_hook: dict[str, int] = defaultdict(int)
    by_hook_since_fix: dict[str, int] = defaultdict(int)
    for e in entries:
        by_hook[e.hook] += 1
        if e.ts >= BASELINE_DATE:
            by_hook_since_fix[e.hook] += 1

    latest_ts: datetime | None = entries[-1].ts if entries else None

    return {
        "total": total,
        "since_fix": since_fix,
        "by_hook": dict(by_hook),
        "by_hook_since_fix": dict(by_hook_since_fix),
        "latest_ts": latest_ts,
        "log_exists": True,
    }


async def collect() -> CollectorResult:
    t0 = time.monotonic()

    if not HOOK_LOG.exists():
        return CollectorResult.ok(
            source=SOURCE,
            data={
                "total": 0,
                "since_fix": 0,
                "by_hook": {},
                "by_hook_since_fix": {},
                "latest_ts": None,
                "log_exists": False,
            },
            latency_ms=(time.monotonic() - t0) * 1000,
        )

    try:
        import asyncio
        entries = await asyncio.get_event_loop().run_in_executor(
            None, _parse_log, HOOK_LOG
        )
        data = _compute_stats(entries)
        # Healthy = zero errors since the fix date
        healthy = data["since_fix"] == 0
        return CollectorResult(
            source=SOURCE,
            timestamp=__import__("datetime").datetime.now(tz=timezone.utc),
            healthy=healthy,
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
