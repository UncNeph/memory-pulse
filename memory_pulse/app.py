"""MemoryPulse Textual application."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, ScrollableContainer
from textual.widgets import Footer, Static

from memory_pulse import __version__
from memory_pulse.config import REFRESH_INTERVAL_S, COLLECTOR_TIMEOUT_S
from memory_pulse.collectors.base import CollectorResult
from memory_pulse.widgets.header_bar import HeaderBar
from memory_pulse.widgets.service_panel import ServicePanel
from memory_pulse.widgets.journal_panel import JournalPanel
from memory_pulse.widgets.hook_panel import HookPanel
from memory_pulse.widgets.session_panel import SessionPanel
from memory_pulse.widgets.disk_panel import DiskPanel

# Lazy-import collectors so startup is fast
import memory_pulse.collectors.memoryweb as _col_mw
import memory_pulse.collectors.journal as _col_journal
import memory_pulse.collectors.hooks as _col_hooks
import memory_pulse.collectors.sessions as _col_sessions
import memory_pulse.collectors.soul as _col_soul
import memory_pulse.collectors.disk as _col_disk
import memory_pulse.collectors.telemetry as _col_telemetry


class MemoryPulseApp(App):
    """TUI for monitoring the distributed memory health system."""

    CSS_PATH = Path(__file__).parent / "theme.tcss"
    TITLE = f"MemoryPulse v{__version__}"
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("d", "toggle_dark", "Theme"),
    ]

    def __init__(self) -> None:
        super().__init__()
        # Cached last-good results — used for stale display
        self._cache: dict[str, CollectorResult] = {}

    # ── Layout ────────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield HeaderBar(id="header")
        yield ScrollableContainer(
            Horizontal(
                ServicePanel(id="panel-service"),
                JournalPanel(id="panel-journal"),
                HookPanel(id="panel-hook"),
                id="top-row",
            ),
            SessionPanel(id="panel-session"),
            DiskPanel(id="panel-disk"),
            id="main-scroll",
        )
        yield Footer()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def on_mount(self) -> None:
        self.set_interval(REFRESH_INTERVAL_S, self._auto_refresh)
        self.run_worker(self._collect_all(), exclusive=False, name="initial-collect")

    # ── Refresh logic ─────────────────────────────────────────────────────────

    def action_refresh(self) -> None:
        """Manual refresh — key R."""
        self.run_worker(self._collect_all(), exclusive=False, name="manual-collect")

    def _auto_refresh(self) -> None:
        self.run_worker(self._collect_all(), exclusive=False, name="auto-collect")

    async def _collect_all(self) -> None:
        """Run all collectors concurrently with timeouts. Update widgets."""
        results = await asyncio.gather(
            self._safe_collect("memoryweb", _col_mw.collect),
            self._safe_collect("journal", _col_journal.collect),
            self._safe_collect("hooks", _col_hooks.collect),
            self._safe_collect("sessions", _col_sessions.collect),
            self._safe_collect("soul", _col_soul.collect),
            self._safe_collect("disk", _col_disk.collect),
            self._safe_collect("telemetry", _col_telemetry.collect),
        )
        mw_r, journal_r, hooks_r, sessions_r, _soul_r, disk_r, telemetry_r = results

        # Update widgets
        self.query_one("#panel-service", ServicePanel).update_data(mw_r)
        self.query_one("#panel-journal", JournalPanel).update_data(journal_r)
        hook_panel = self.query_one("#panel-hook", HookPanel)
        hook_panel.update_telemetry(telemetry_r)
        hook_panel.update_data(hooks_r)
        self.query_one("#panel-session", SessionPanel).update_data(sessions_r)
        self.query_one("#panel-disk", DiskPanel).update_data(disk_r)
        self.query_one("#header", HeaderBar).update_data(disk_r)

    async def _safe_collect(
        self, source: str, coro_fn
    ) -> CollectorResult:
        """Run a collector with timeout. On failure, return stale cache or error result."""
        try:
            result = await asyncio.wait_for(coro_fn(), timeout=COLLECTOR_TIMEOUT_S)
            if result.healthy or result.data:
                self._cache[source] = result
            elif source in self._cache:
                # Collector ran but returned unhealthy — still cache it
                self._cache[source] = result
            return result
        except asyncio.TimeoutError:
            cached = self._cache.get(source)
            if cached:
                return cached.as_stale()
            return CollectorResult.failure(source, f"Timed out after {COLLECTOR_TIMEOUT_S}s")
        except Exception as exc:
            cached = self._cache.get(source)
            if cached:
                return cached.as_stale()
            return CollectorResult.failure(source, str(exc))

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_toggle_dark(self) -> None:
        self.dark = not self.dark
