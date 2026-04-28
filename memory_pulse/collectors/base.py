"""Base dataclass shared by all collectors."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class CollectorResult:
    """Result from one collector run.

    Stale semantics: if a collector fails, callers should keep the last good
    result, set stale=True, and show a yellow indicator in the TUI.
    """
    source: str
    timestamp: datetime
    healthy: bool
    data: dict[str, Any]
    error: str | None = None
    latency_ms: float = 0.0
    stale: bool = False         # True = this is cached from a prior successful run

    @classmethod
    def failure(
        cls,
        source: str,
        error: str,
        latency_ms: float = 0.0,
    ) -> "CollectorResult":
        """Construct a failed (unhealthy) result quickly."""
        return cls(
            source=source,
            timestamp=datetime.now(tz=timezone.utc),
            healthy=False,
            data={},
            error=error,
            latency_ms=latency_ms,
        )

    @classmethod
    def ok(
        cls,
        source: str,
        data: dict[str, Any],
        latency_ms: float = 0.0,
    ) -> "CollectorResult":
        """Construct a successful (healthy) result quickly."""
        return cls(
            source=source,
            timestamp=datetime.now(tz=timezone.utc),
            healthy=True,
            data=data,
            latency_ms=latency_ms,
        )

    def as_stale(self) -> "CollectorResult":
        """Return a copy of this result marked as stale."""
        import dataclasses
        return dataclasses.replace(self, stale=True)
