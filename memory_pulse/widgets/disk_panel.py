"""Disk usage panel — C:/D: bars + directory sizes."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from memory_pulse.collectors.base import CollectorResult
from memory_pulse.config import DISK_WARN_PCT, DISK_CRIT_PCT


def _bar(pct: float, width: int = 20) -> str:
    filled = int(pct / 100 * width)
    bar = "█" * filled + "░" * (width - filled)
    if pct >= DISK_CRIT_PCT:
        return f"[red]{bar}[/red]"
    if pct >= DISK_WARN_PCT:
        return f"[yellow]{bar}[/yellow]"
    return f"[green]{bar}[/green]"


def _fmt_bytes(b: int) -> str:
    if b < 0:
        return "N/A"
    if b < 1024:
        return f"{b} B"
    if b < 1024 ** 2:
        return f"{b / 1024:.0f} KB"
    if b < 1024 ** 3:
        return f"{b / 1024 ** 2:.1f} MB"
    return f"{b / 1024 ** 3:.2f} TB"


def _fmt_gb(b: int) -> str:
    if b < 0:
        return "N/A"
    gb = b / (1024 ** 3)
    if gb < 1:
        return f"{b / (1024 ** 2):.0f} MB free"
    return f"{gb:.1f} GB free"


class DiskPanel(Widget):
    """Shows C: and D: disk bars + key directory sizes."""

    DEFAULT_CSS = """
    DiskPanel {
        border: round $accent;
        height: auto;
        min-height: 6;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="disk-content")

    def on_mount(self) -> None:
        self.query_one("#disk-content", Static).update(
            "[dim]Reading disk usage…[/dim]"
        )

    def update_data(self, result: CollectorResult) -> None:
        stale_tag = " [yellow]~stale[/yellow]" if result.stale else ""
        title = f"[bold] Disk & Storage[/bold]{stale_tag}"

        if not result.data:
            msg = result.error or "No data"
            self.query_one("#disk-content", Static).update(
                f"{title}\n[red]{msg}[/red]"
            )
            return

        d = result.data
        disks: list[dict] = d.get("disks", [])
        dir_sizes: dict[str, int] = d.get("dir_sizes", {})

        lines = [title, ""]

        for disk in disks:
            drive = disk.get("drive", "?").rstrip("/").rstrip("\\")
            pct = disk.get("pct", 0.0)
            free = disk.get("free_bytes", -1)
            status = disk.get("status", "unknown")
            err = disk.get("error")

            if err:
                lines.append(f" {drive}: [red]Error: {err}[/red]")
                continue

            bar = _bar(pct)
            free_str = _fmt_gb(free)

            if status == "critical":
                color = "red"
            elif status == "warn":
                color = "yellow"
            else:
                color = "green"

            lines.append(
                f" {drive}: {bar} [{color}]{pct:.0f}%[/{color}]  {free_str}"
            )

        # Directory sizes
        if dir_sizes:
            lines.append("")
            size_parts = []
            for label, size in dir_sizes.items():
                if size >= 0:
                    size_parts.append(f"{label}: {_fmt_bytes(size)}")
                else:
                    size_parts.append(f"[dim]{label}: N/A[/dim]")
            lines.append("  " + "  |  ".join(size_parts))

        self.query_one("#disk-content", Static).update("\n".join(lines))
