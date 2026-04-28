"""Pydantic models for Hub API request/response."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# ── Inbound ────────────────────────────────────────────────────────────────────

class HeartbeatRequest(BaseModel):
    machine_id: str
    cpu_pct: float | None = None
    ram: dict[str, Any] | None = None        # {used_gb, total_gb, pct}
    disk: list[dict[str, Any]] | None = None # [{drive, pct, free_bytes, status}]
    gpu: list[dict[str, Any]] | None = None  # [{index, name, vram_used_gb, ...}]
    services: dict[str, bool] | None = None  # {"memoryweb": True, ...}


class HookEventRequest(BaseModel):
    machine_id: str
    hook_name: str
    session_id: str | None = None
    success: bool
    duration_ms: float = 0.0
    error: str | None = None


# ── Outbound ───────────────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str = "ok"
    uptime_s: float
    version: str = "1.5.0"


class MachineStatus(BaseModel):
    machine_id: str
    last_seen_ts: float
    last_seen_ago_s: float
    cpu_pct: float | None
    ram: dict[str, Any] | None
    disk: list[dict[str, Any]] | None
    gpu: list[dict[str, Any]] | None
    services: dict[str, bool] | None
    is_stale: bool  # True if last heartbeat > 90s ago


class HookEventOut(BaseModel):
    id: int
    machine_id: str
    ts: float
    hook_name: str
    session_id: str | None
    success: bool
    duration_ms: float | None
    error: str | None


class HookSummary(BaseModel):
    """Per-hook summary: last fired, success rate since baseline."""
    hook_name: str
    last_fired_ts: float | None
    total_fires: int
    success_count: int
    failure_count: int
    last_error: str | None
