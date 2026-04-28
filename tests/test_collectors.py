"""Smoke tests for all collectors."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from memory_pulse.collectors.base import CollectorResult


# ── CollectorResult ────────────────────────────────────────────────────────────

class TestCollectorResult:
    def test_ok(self):
        r = CollectorResult.ok("test", {"x": 1}, latency_ms=5.0)
        assert r.healthy
        assert r.source == "test"
        assert r.data == {"x": 1}
        assert r.latency_ms == 5.0
        assert not r.stale
        assert r.error is None

    def test_failure(self):
        r = CollectorResult.failure("test", "boom")
        assert not r.healthy
        assert r.error == "boom"
        assert r.data == {}

    def test_as_stale(self):
        r = CollectorResult.ok("test", {"x": 1})
        stale = r.as_stale()
        assert stale.stale
        assert stale.data == r.data  # data preserved
        assert stale.source == r.source


# ── MemoryWeb collector ────────────────────────────────────────────────────────

class TestMemorywebCollector:
    @pytest.mark.asyncio
    async def test_success(self):
        mock_body = {
            "services": [
                {"name": "postgres", "healthy": True, "detail": None},
                {"name": "pgvector", "healthy": True, "detail": None},
                {"name": "redis", "healthy": False, "detail": "not running"},
                {"name": "ollama", "healthy": True, "detail": None},
                {"name": "celery", "healthy": True, "detail": None},
            ],
            "stats": {"sources": 700, "conversations": 820, "messages": 0,
                      "segments": 0, "memories": 1147, "embeddings": 1225,
                      "tombstoned_memories": 2},
            "pipeline_health": {"done": 847, "pending": 0, "running": 0, "failed": 3, "total": 850},
            "version": "0.1.0",
        }

        import httpx
        mock_resp = MagicMock()
        mock_resp.json.return_value = mock_body
        mock_resp.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_resp)
            MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

            from memory_pulse.collectors import memoryweb
            result = await memoryweb.collect()

        assert result.source == "memoryweb"
        assert result.data["all_healthy"] is False  # redis unhealthy
        assert len(result.data["services"]) == 5
        assert result.data["stats"]["memories"] == 1147

    @pytest.mark.asyncio
    async def test_connection_refused(self):
        import httpx
        with patch("httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=httpx.ConnectError("refused"))
            MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

            from memory_pulse.collectors import memoryweb
            result = await memoryweb.collect()

        assert not result.healthy
        assert "refused" in result.error.lower() or "Connection" in result.error


# ── Journal collector ──────────────────────────────────────────────────────────

class TestJournalCollector:
    def _make_db(self, path: Path) -> None:
        conn = sqlite3.connect(str(path))
        conn.execute(
            "CREATE TABLE journal (id INTEGER PRIMARY KEY, session_id TEXT, "
            "timestamp TEXT, content TEXT)"
        )
        conn.execute(
            "CREATE TABLE knowledge (id INTEGER PRIMARY KEY, content TEXT)"
        )
        for i in range(5):
            conn.execute(
                "INSERT INTO journal (session_id, timestamp, content) VALUES (?,?,?)",
                (f"sess{i % 2}", "2026-03-07T10:00:00", f"entry {i}"),
            )
        conn.execute("INSERT INTO knowledge (content) VALUES (?)", ("fact 1",))
        conn.commit()
        conn.close()

    @pytest.mark.asyncio
    async def test_reads_db(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "memory.db"
            self._make_db(db)

            with patch("memory_pulse.collectors.journal.JOURNAL_DB", db):
                from memory_pulse.collectors import journal
                result = await journal.collect()

        assert result.healthy
        assert result.data["entries"] == 5
        assert result.data["sessions_in_journal"] == 2
        assert result.data["knowledge"] == 1

    @pytest.mark.asyncio
    async def test_missing_db(self):
        with patch("memory_pulse.collectors.journal.JOURNAL_DB", Path("/nonexistent/memory.db")):
            from memory_pulse.collectors import journal
            result = await journal.collect()

        assert not result.healthy
        assert "not found" in result.error.lower()


# ── Hooks collector ────────────────────────────────────────────────────────────

class TestHooksCollector:
    def _make_log(self, path: Path, entries: list[tuple[str, str, str]]) -> None:
        """Write fake hook_errors.log entries."""
        lines = []
        for ts, hook, msg in entries:
            lines.append(f"[{ts}] [{hook}] {msg}")
        path.write_text("\n".join(lines), encoding="utf-8")

    @pytest.mark.asyncio
    async def test_parses_log(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = Path(tmpdir) / "hook_errors.log"
            self._make_log(log, [
                ("2026-03-06 10:00:00", "pre_compact", "some old error"),
                ("2026-03-07 15:00:00", "stop_journal", "new error after fix"),
                ("2026-03-08 09:00:00", "mw_post", "another new error"),
            ])

            with patch("memory_pulse.collectors.hooks.HOOK_LOG", log):
                from memory_pulse.collectors import hooks
                result = await hooks.collect()

        assert result.data["total"] == 3
        assert result.data["since_fix"] == 2
        assert result.data["by_hook"]["pre_compact"] == 1
        assert result.data["by_hook_since_fix"].get("pre_compact", 0) == 0
        assert result.data["by_hook_since_fix"]["stop_journal"] == 1

    @pytest.mark.asyncio
    async def test_missing_log(self):
        with patch("memory_pulse.collectors.hooks.HOOK_LOG", Path("/nonexistent/hook.log")):
            from memory_pulse.collectors import hooks
            result = await hooks.collect()

        # Missing log → no errors → healthy
        assert result.data["total"] == 0
        assert result.data["since_fix"] == 0
        assert not result.data["log_exists"]


# ── Sessions collector ─────────────────────────────────────────────────────────

class TestSessionsCollector:
    def _make_jsonl(self, path: Path, ts: str) -> None:
        """Write a fake JSONL with one entry."""
        path.write_text(
            json.dumps({"timestamp": ts, "type": "message", "role": "user"}) + "\n"
            + json.dumps({"timestamp": ts, "type": "message", "role": "assistant"}) + "\n",
            encoding="utf-8",
        )

    @pytest.mark.asyncio
    async def test_scans_sessions(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            projects_dir = Path(tmpdir) / "projects"
            offsets_dir = Path(tmpdir) / "offsets"
            projects_dir.mkdir()
            offsets_dir.mkdir()

            # Two sessions after baseline
            sess1 = projects_dir / "aaa111.jsonl"
            sess2 = projects_dir / "bbb222.jsonl"
            self._make_jsonl(sess1, "2026-03-08T10:00:00+00:00")
            self._make_jsonl(sess2, "2026-03-09T11:00:00+00:00")
            # One old session before baseline — should be excluded
            old_sess = projects_dir / "ccc333.jsonl"
            self._make_jsonl(old_sess, "2026-03-06T08:00:00+00:00")

            # One offset file for sess1
            (offsets_dir / "aaa111").write_text("1024")

            with (
                patch("memory_pulse.collectors.sessions.PROJECTS_DIR", projects_dir),
                patch("memory_pulse.collectors.sessions.OFFSETS_DIR", offsets_dir),
                patch("memory_pulse.collectors.sessions.JOURNAL_DB", Path("/nonexistent/memory.db")),
                patch("memory_pulse.collectors.sessions._get_ingested_paths", AsyncMock(return_value=set())),
            ):
                from memory_pulse.collectors import sessions
                result = await sessions.collect()

        assert result.healthy
        assert result.data["total_sessions"] == 2  # only post-baseline
        assert result.data["tracked_count"] == 1   # only aaa111 has offset
        assert result.data["journaled_count"] == 0  # no DB
        assert result.data["ingested_count"] == 0


# ── Disk collector ─────────────────────────────────────────────────────────────

class TestDiskCollector:
    @pytest.mark.asyncio
    async def test_disk_ok(self):
        mock_usage = MagicMock()
        mock_usage.total = 100 * (1024 ** 3)
        mock_usage.used = 50 * (1024 ** 3)
        mock_usage.free = 50 * (1024 ** 3)
        mock_usage.percent = 50.0

        mock_mem = MagicMock()
        mock_mem.total = 128 * (1024 ** 3)
        mock_mem.used = 48 * (1024 ** 3)
        mock_mem.percent = 37.5

        with (
            patch("psutil.disk_usage", return_value=mock_usage),
            patch("psutil.virtual_memory", return_value=mock_mem),
            patch("memory_pulse.collectors.disk.gpu_stats", return_value=None),
            patch("memory_pulse.collectors.disk.DIR_SIZE_TARGETS", {}),
            patch("memory_pulse.collectors.disk.DISK_DRIVES", ["C:/"]),
        ):
            from memory_pulse.collectors import disk
            result = await disk.collect()

        assert result.healthy
        assert result.data["disks"][0]["pct"] == 50.0
        assert result.data["disks"][0]["status"] == "ok"
        assert result.data["ram"]["pct"] == 37.5

    @pytest.mark.asyncio
    async def test_gpu_stats_no_nvidia_smi(self):
        """gpu_stats() returns None when nvidia-smi is not found."""
        import subprocess
        with patch("subprocess.run", side_effect=FileNotFoundError):
            from memory_pulse.collectors.disk import gpu_stats
            result = gpu_stats()
        assert result is None

    @pytest.mark.asyncio
    async def test_disk_critical_threshold(self):
        mock_usage = MagicMock()
        mock_usage.total = 100 * (1024 ** 3)
        mock_usage.used = 93 * (1024 ** 3)
        mock_usage.free = 7 * (1024 ** 3)
        mock_usage.percent = 93.0

        mock_mem = MagicMock()
        mock_mem.total = 128 * (1024 ** 3)
        mock_mem.used = 48 * (1024 ** 3)
        mock_mem.percent = 37.5

        with (
            patch("psutil.disk_usage", return_value=mock_usage),
            patch("psutil.virtual_memory", return_value=mock_mem),
            patch("memory_pulse.collectors.disk.gpu_stats", return_value=None),
            patch("memory_pulse.collectors.disk.DIR_SIZE_TARGETS", {}),
            patch("memory_pulse.collectors.disk.DISK_DRIVES", ["C:/"]),
        ):
            from memory_pulse.collectors import disk
            result = await disk.collect()

        assert not result.healthy  # critical → unhealthy
        assert result.data["disks"][0]["status"] == "critical"


# ── Soul collector ─────────────────────────────────────────────────────────────

class TestSoulCollector:
    @pytest.mark.asyncio
    async def test_missing_dir(self):
        with patch("memory_pulse.collectors.soul.SOUL_DIR", Path("/nonexistent/soul-system")):
            from memory_pulse.collectors import soul
            result = await soul.collect()

        assert not result.healthy
        assert not result.data["exists"]

    @pytest.mark.asyncio
    async def test_with_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            soul_dir = Path(tmpdir)
            for name in ["identity.md", "values.md", "personality.md", "goals.md"]:
                (soul_dir / name).write_text(f"# {name}", encoding="utf-8")

            with patch("memory_pulse.collectors.soul.SOUL_DIR", soul_dir):
                from memory_pulse.collectors import soul
                result = await soul.collect()

        assert result.healthy
        assert result.data["exists"]
        assert result.data["total_files"] == 4
        assert result.data["missing"] == []
