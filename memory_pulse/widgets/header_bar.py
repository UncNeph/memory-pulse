"""Header bar widget: hostname, GPU, RAM, refresh countdown."""
from __future__ import annotations

import socket
from datetime import datetime, timezone

from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from memory_pulse.collectors.base import CollectorResult
from memory_pulse.config import REFRESH_INTERVAL_S


def _fmt_gpu(gpus: list[dict] | None) -> str:
    if not gpus:
        return "GPU: N/A"
    g = gpus[0]
    return (
        f"{g['name'].replace('NVIDIA GeForce ', '')}  "
        f"{g['vram_used_gb']:.0f}/{g['vram_total_gb']:.0f}GB  "
        f"{g['temp_c']}°C"
    )


def _fmt_ram(ram: dict) -> str:
    return f"RAM {ram['used_gb']:.0f}/{ram['total_gb']:.0f}GB"


class HeaderBar(Widget):
    """One-row header showing system stats and refresh timer."""

    DEFAULT_CSS = """
    HeaderBar {
        height: 1;
        background: $accent;
        color: $text;
    }
    """

    countdown: reactive[int] = reactive(REFRESH_INTERVAL_S)

    def compose(self) -> ComposeResult:
        yield Static("", id="header-text")

    def on_mount(self) -> None:
        self._disk_result: CollectorResult | None = None
        self._refresh_at: datetime = datetime.now(tz=timezone.utc)
        self.set_interval(1, self._tick)

    def _tick(self) -> None:
        now = datetime.now(tz=timezone.utc)
        elapsed = (now - self._refresh_at).total_seconds()
        remaining = max(0, REFRESH_INTERVAL_S - int(elapsed))
        self.countdown = remaining
        self._render_header()

    def update_data(self, disk_result: CollectorResult) -> None:
        self._disk_result = disk_result
        self._refresh_at = datetime.now(tz=timezone.utc)
        self._render_header()

    def _render_header(self) -> None:
        hostname = socket.gethostname()
        parts = [f"[bold]MEMORYPULSE[/bold]", f"[dim]{hostname}[/dim]"]

        if self._disk_result and self._disk_result.data:
            d = self._disk_result.data
            if d.get("gpus"):
                parts.append(_fmt_gpu(d["gpus"]))
            else:
                parts.append("GPU: N/A")
            if d.get("ram"):
                parts.append(_fmt_ram(d["ram"]))

        stale_marker = " [yellow]~STALE[/yellow]" if (
            self._disk_result and self._disk_result.stale
        ) else ""
        parts.append(f"↻ {self.countdown}s{stale_marker}")

        text = "  ─  ".join(parts)
        self.query_one("#header-text", Static).update(text)
