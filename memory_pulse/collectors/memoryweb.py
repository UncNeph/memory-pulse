"""Collector: MemoryWeb API (GET /api/status)."""
from __future__ import annotations

import time
from typing import Any

import httpx

from memory_pulse.config import MEMORYWEB_URL, COLLECTOR_TIMEOUT_S
from .base import CollectorResult

SOURCE = "memoryweb"


async def collect() -> CollectorResult:
    """Fetch GET /api/status and return a CollectorResult."""
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=COLLECTOR_TIMEOUT_S) as client:
            resp = await client.get(f"{MEMORYWEB_URL}/api/status")
            resp.raise_for_status()
            body: dict[str, Any] = resp.json()

        latency_ms = (time.monotonic() - t0) * 1000

        services: list[dict] = body.get("services", [])
        stats: dict = body.get("stats", {})
        pipeline: dict | None = body.get("pipeline_health")
        version: str = body.get("version", "?")

        # Determine overall health: all 5 services healthy
        all_healthy = all(s.get("healthy", False) for s in services)

        return CollectorResult.ok(
            source=SOURCE,
            latency_ms=latency_ms,
            data={
                "services": services,         # list of {name, healthy, detail}
                "stats": stats,               # {sources, conversations, ..., embeddings}
                "pipeline_health": pipeline,  # {done, pending, running, failed, total} | None
                "version": version,
                "all_healthy": all_healthy,
            },
        )

    except httpx.ConnectError as exc:
        return CollectorResult.failure(
            SOURCE, f"Connection refused: {exc}", (time.monotonic() - t0) * 1000
        )
    except httpx.TimeoutException:
        return CollectorResult.failure(
            SOURCE, "Timeout", (time.monotonic() - t0) * 1000
        )
    except Exception as exc:
        return CollectorResult.failure(
            SOURCE, str(exc), (time.monotonic() - t0) * 1000
        )


# ── Standalone test ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import asyncio, json

    result = asyncio.run(collect())
    print(f"healthy={result.healthy}  latency={result.latency_ms:.1f}ms  stale={result.stale}")
    if result.error:
        print(f"error: {result.error}")
    else:
        print(json.dumps(result.data, indent=2, default=str))
