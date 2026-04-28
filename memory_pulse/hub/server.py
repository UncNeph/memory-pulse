"""Hub FastAPI server — port 8200.

Start:
    cd /d/memory-pulse && .venv/Scripts/python -m uvicorn memory_pulse.hub.server:app --port 8200

Or:
    .venv/Scripts/python -m memory_pulse.hub
"""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from memory_pulse.hub.db import TELEMETRY_DB, get_conn, get_ro_conn, init_db, run_retention
from memory_pulse.hub.models import (
    HeartbeatRequest,
    HealthResponse,
    HookEventOut,
    HookEventRequest,
    HookSummary,
    MachineStatus,
)

_STALE_THRESHOLD_S = 90  # machine considered offline after 90s with no heartbeat
_STARTUP_TS = time.time()


# ── Lifespan ───────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await asyncio.to_thread(init_db, TELEMETRY_DB)
    # Schedule daily retention cleanup
    asyncio.create_task(_retention_loop())
    yield
    # Shutdown (nothing needed)


async def _retention_loop() -> None:
    """Run retention cleanup every 6 hours."""
    while True:
        await asyncio.sleep(6 * 3600)
        hb, he = await asyncio.to_thread(run_retention, TELEMETRY_DB)
        if hb or he:
            print(f"[retention] deleted {hb} heartbeats, {he} hook_events")


# ── App ────────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="MemoryPulse Hub",
    version="1.5.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health ─────────────────────────────────────────────────────────────────────

@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(uptime_s=time.time() - _STARTUP_TS)


# ── Heartbeats ─────────────────────────────────────────────────────────────────

@app.post("/api/heartbeat", status_code=204)
async def heartbeat(req: HeartbeatRequest) -> None:
    """Accept a machine heartbeat. Returns 204 on success."""
    def _insert(req: HeartbeatRequest) -> None:
        with get_conn(TELEMETRY_DB) as conn:
            conn.execute(
                """INSERT INTO heartbeats
                   (machine_id, ts, cpu_pct, ram_json, disk_json, gpu_json, services_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    req.machine_id,
                    time.time(),
                    req.cpu_pct,
                    json.dumps(req.ram) if req.ram else None,
                    json.dumps(req.disk) if req.disk else None,
                    json.dumps(req.gpu) if req.gpu else None,
                    json.dumps(req.services) if req.services else None,
                ),
            )

    await asyncio.to_thread(_insert, req)


@app.get("/api/machines", response_model=list[MachineStatus])
async def get_machines() -> list[MachineStatus]:
    """Return all machines with their latest heartbeat."""
    def _query() -> list[dict[str, Any]]:
        with get_ro_conn(TELEMETRY_DB) as conn:
            rows = conn.execute(
                """SELECT machine_id,
                          MAX(ts) as last_seen_ts,
                          cpu_pct, ram_json, disk_json, gpu_json, services_json
                   FROM heartbeats
                   GROUP BY machine_id
                   ORDER BY last_seen_ts DESC"""
            ).fetchall()
            return [dict(r) for r in rows]

    rows = await asyncio.to_thread(_query)
    now = time.time()
    result = []
    for r in rows:
        last = r["last_seen_ts"]
        result.append(
            MachineStatus(
                machine_id=r["machine_id"],
                last_seen_ts=last,
                last_seen_ago_s=now - last,
                cpu_pct=r.get("cpu_pct"),
                ram=json.loads(r["ram_json"]) if r.get("ram_json") else None,
                disk=json.loads(r["disk_json"]) if r.get("disk_json") else None,
                gpu=json.loads(r["gpu_json"]) if r.get("gpu_json") else None,
                services=json.loads(r["services_json"]) if r.get("services_json") else None,
                is_stale=(now - last) > _STALE_THRESHOLD_S,
            )
        )
    return result


# ── Hook telemetry ─────────────────────────────────────────────────────────────

@app.post("/api/telemetry/hook", status_code=204)
async def record_hook_event(req: HookEventRequest) -> None:
    """Record a hook execution event. Returns 204 on success."""
    def _insert(req: HookEventRequest) -> None:
        with get_conn(TELEMETRY_DB) as conn:
            conn.execute(
                """INSERT INTO hook_events
                   (machine_id, ts, hook_name, session_id, success, duration_ms, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    req.machine_id,
                    time.time(),
                    req.hook_name,
                    req.session_id,
                    1 if req.success else 0,
                    req.duration_ms,
                    req.error,
                ),
            )

    await asyncio.to_thread(_insert, req)


@app.get("/api/telemetry/events", response_model=list[HookEventOut])
async def get_hook_events(
    machine_id: str | None = Query(None),
    hook_name: str | None = Query(None),
    limit: int = Query(100, ge=1, le=1000),
) -> list[HookEventOut]:
    """Return recent hook events, optionally filtered."""
    def _query() -> list[dict]:
        conditions = []
        params: list[Any] = []
        if machine_id:
            conditions.append("machine_id = ?")
            params.append(machine_id)
        if hook_name:
            conditions.append("hook_name = ?")
            params.append(hook_name)
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        params.append(limit)

        with get_ro_conn(TELEMETRY_DB) as conn:
            rows = conn.execute(
                f"SELECT * FROM hook_events {where} ORDER BY ts DESC LIMIT ?",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    rows = await asyncio.to_thread(_query)
    return [
        HookEventOut(
            id=r["id"],
            machine_id=r["machine_id"],
            ts=r["ts"],
            hook_name=r["hook_name"],
            session_id=r.get("session_id"),
            success=bool(r["success"]),
            duration_ms=r.get("duration_ms"),
            error=r.get("error"),
        )
        for r in rows
    ]


@app.get("/api/telemetry/summary", response_model=list[HookSummary])
async def get_hook_summary(
    machine_id: str | None = Query(None),
    since_ts: float | None = Query(None, description="Unix timestamp lower bound"),
) -> list[HookSummary]:
    """Per-hook summary: last fired, success/failure counts."""
    def _query() -> list[dict]:
        conditions = []
        params: list[Any] = []
        if machine_id:
            conditions.append("machine_id = ?")
            params.append(machine_id)
        if since_ts:
            conditions.append("ts >= ?")
            params.append(since_ts)
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        with get_ro_conn(TELEMETRY_DB) as conn:
            rows = conn.execute(
                f"""SELECT
                      hook_name,
                      MAX(ts) as last_fired_ts,
                      COUNT(*) as total_fires,
                      SUM(success) as success_count,
                      SUM(1 - success) as failure_count,
                      MAX(CASE WHEN success = 0 THEN error END) as last_error
                    FROM hook_events
                    {where}
                    GROUP BY hook_name
                    ORDER BY last_fired_ts DESC""",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    rows = await asyncio.to_thread(_query)
    return [
        HookSummary(
            hook_name=r["hook_name"],
            last_fired_ts=r.get("last_fired_ts"),
            total_fires=r["total_fires"],
            success_count=r["success_count"] or 0,
            failure_count=r["failure_count"] or 0,
            last_error=r.get("last_error"),
        )
        for r in rows
    ]
