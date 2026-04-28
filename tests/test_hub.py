"""Tests for Phase 1.5 hub DB, models, and telemetry collector."""
from __future__ import annotations

import asyncio
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from memory_pulse.hub.db import init_db, get_conn, get_ro_conn, run_retention, db_exists
from memory_pulse.hub.models import HeartbeatRequest, HookEventRequest


# ── Hub DB ─────────────────────────────────────────────────────────────────────

class TestHubDb:
    def test_init_creates_tables(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "telemetry.db"
            init_db(db)
            assert db.exists()

            with get_ro_conn(db) as conn:
                tables = {
                    row[0] for row in
                    conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
            assert "heartbeats" in tables
            assert "hook_events" in tables

    def test_write_heartbeat(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "telemetry.db"
            init_db(db)
            with get_conn(db) as conn:
                conn.execute(
                    "INSERT INTO heartbeats (machine_id, ts, cpu_pct) VALUES (?,?,?)",
                    ("test-machine", time.time(), 42.5),
                )
            with get_ro_conn(db) as conn:
                row = conn.execute("SELECT * FROM heartbeats").fetchone()
            assert row["machine_id"] == "test-machine"
            assert row["cpu_pct"] == 42.5

    def test_write_hook_event(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "telemetry.db"
            init_db(db)
            with get_conn(db) as conn:
                conn.execute(
                    """INSERT INTO hook_events
                       (machine_id, ts, hook_name, session_id, success, duration_ms)
                       VALUES (?,?,?,?,?,?)""",
                    ("test-machine", time.time(), "stop_journal", "abc123", 1, 250.0),
                )
            with get_ro_conn(db) as conn:
                row = conn.execute("SELECT * FROM hook_events").fetchone()
            assert row["hook_name"] == "stop_journal"
            assert row["success"] == 1

    def test_retention_deletes_old_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "telemetry.db"
            init_db(db)
            old_ts = time.time() - (31 * 86400)  # 31 days ago
            recent_ts = time.time()

            with get_conn(db) as conn:
                conn.execute(
                    "INSERT INTO heartbeats (machine_id, ts) VALUES (?,?)",
                    ("m", old_ts),
                )
                conn.execute(
                    "INSERT INTO heartbeats (machine_id, ts) VALUES (?,?)",
                    ("m", recent_ts),
                )
                conn.execute(
                    "INSERT INTO hook_events (machine_id, ts, hook_name, success) VALUES (?,?,?,?)",
                    ("m", old_ts, "hook", 1),
                )

            hb_del, he_del = run_retention(db)
            assert hb_del == 1
            assert he_del == 1

            with get_ro_conn(db) as conn:
                remaining = conn.execute("SELECT COUNT(*) FROM heartbeats").fetchone()[0]
            assert remaining == 1  # only recent

    def test_db_exists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "telemetry.db"
            assert not db_exists(db)
            init_db(db)
            assert db_exists(db)


# ── Telemetry collector ────────────────────────────────────────────────────────

class TestTelemetryCollector:
    @pytest.mark.asyncio
    async def test_no_db_returns_ok_with_hub_unavailable(self):
        with patch("memory_pulse.collectors.telemetry.TELEMETRY_DB", Path("/nonexistent/telemetry.db")):
            with patch("memory_pulse.collectors.telemetry.db_exists", return_value=False):
                from memory_pulse.collectors import telemetry
                result = await telemetry.collect()

        assert result.healthy
        assert result.data["hub_available"] is False

    @pytest.mark.asyncio
    async def test_reads_hook_events(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "telemetry.db"
            init_db(db)

            # Insert some hook events
            recent_ts = time.time()
            with get_conn(db) as conn:
                for i in range(3):
                    conn.execute(
                        """INSERT INTO hook_events
                           (machine_id, ts, hook_name, success, duration_ms)
                           VALUES (?,?,?,?,?)""",
                        ("windows-pc", recent_ts, "stop_journal", 1, 100.0 + i),
                    )
                conn.execute(
                    """INSERT INTO hook_events
                       (machine_id, ts, hook_name, success, duration_ms, error)
                       VALUES (?,?,?,?,?,?)""",
                    ("windows-pc", recent_ts, "pre_compact", 0, 50.0, "test error"),
                )

            with (
                patch("memory_pulse.collectors.telemetry.TELEMETRY_DB", db),
                patch("memory_pulse.collectors.telemetry.db_exists", return_value=True),
                patch("memory_pulse.hub.db.TELEMETRY_DB", db),
            ):
                from memory_pulse.collectors import telemetry
                result = await telemetry.collect()

        assert result.healthy
        assert result.data["hub_available"] is True
        assert result.data["total_events"] == 4
        assert "stop_journal" in result.data["hook_summary"]
        summary = result.data["hook_summary"]["stop_journal"]
        assert summary["total_fires"] == 3
        assert summary["success_count"] == 3


# ── Hub models ─────────────────────────────────────────────────────────────────

class TestHubModels:
    def test_heartbeat_request(self):
        req = HeartbeatRequest(
            machine_id="windows-pc",
            cpu_pct=42.5,
            ram={"used_gb": 48.0, "total_gb": 128.0, "pct": 37.5},
        )
        assert req.machine_id == "windows-pc"
        assert req.cpu_pct == 42.5
        assert req.disk is None

    def test_hook_event_request(self):
        req = HookEventRequest(
            machine_id="windows-pc",
            hook_name="stop_journal",
            session_id="abc123",
            success=True,
            duration_ms=250.0,
        )
        assert req.success is True
        assert req.error is None
