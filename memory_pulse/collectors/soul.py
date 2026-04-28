"""Collector: Soul-system files in ~/.claude/soul-system/"""
from __future__ import annotations

import time
from pathlib import Path

from memory_pulse.config import SOUL_DIR
from .base import CollectorResult

SOURCE = "soul"

_EXPECTED_FILES = [
    "identity.md",
    "values.md",
    "personality.md",
    "goals.md",
]


def _scan_soul_dir(soul_dir: Path) -> dict:
    """Scan soul-system directory for known files."""
    if not soul_dir.exists():
        return {
            "exists": False,
            "files": [],
            "total_files": 0,
            "total_bytes": 0,
            "missing": _EXPECTED_FILES,
        }

    found: list[dict] = []
    total_bytes = 0
    all_files = list(soul_dir.rglob("*"))
    for p in all_files:
        if p.is_file():
            try:
                size = p.stat().st_size
                total_bytes += size
                found.append({
                    "name": p.name,
                    "relative": str(p.relative_to(soul_dir)),
                    "size_bytes": size,
                })
            except OSError:
                pass

    present_names = {f["name"] for f in found}
    missing = [name for name in _EXPECTED_FILES if name not in present_names]

    return {
        "exists": True,
        "files": found,
        "total_files": len(found),
        "total_bytes": total_bytes,
        "missing": missing,
    }


async def collect() -> CollectorResult:
    t0 = time.monotonic()
    try:
        import asyncio
        data = await asyncio.get_event_loop().run_in_executor(
            None, _scan_soul_dir, SOUL_DIR
        )
        healthy = data["exists"] and len(data["missing"]) == 0
        return CollectorResult(
            source=SOURCE,
            timestamp=__import__("datetime").datetime.now(
                tz=__import__("datetime").timezone.utc
            ),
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
