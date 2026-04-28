"""SQLite journal stats panel."""
from __future__ import annotations

from datetime import datetime, timezone

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from memory_pulse.collectors.base import CollectorResult


def _fmt_bytes(b: int) -> str:
    if b < 0:
        return "?"
    if b < 1024:
        return f"{b} B"
    if b < 1024 ** 2:
        return f"{b / 1024:.0f} KB"
    if b < 1024 ** 3:
        return f"{b / 1024 ** 2:.1f} MB"
    return f"{b / 1024 ** 3:.2f} GB"


def _fmt_ts(ts_str: str | None) -> str:
    if not ts_str:
        return "never"
    try:
        # Try ISO format
        dt = datetime.fromisoformat(str(ts_str))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = datetime.now(tz=timezone.utc)
        delta = now - dt
        if delta.days == 0:
            return dt.strftime("%H:%M today")
        elif delta.days == 1:
            return "yesterday"
        else:
            return dt.strftime("%Y-%m-%d")
    except Exception:
        return str(ts_str)[:16]


class JournalPanel(Widget):
    """Shows SQLite memory.db journal stats."""

    DEFAULT_CSS = """
    JournalPanel {
        border: round $accent;
        height: auto;
        min-height: 10;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="journal-content")

    def on_mount(self) -> None:
        self.query_one("#journal-content", Static).update(
            "[dim]Reading journal…[/dim]"
        )

    def update_data(self, result: CollectorResult) -> None:
        stale_tag = " [yellow]~stale[/yellow]" if result.stale else ""
        title = f"[bold] SQLite Journal[/bold]{stale_tag}"

        if not result.healthy and not result.data:
            msg = result.error or "Unavailable"
            self.query_one("#journal-content", Static).update(
                f"{title}\n[red]{msg}[/red]"
            )
            return

        d = result.data
        lines = [title, ""]

        entries = d.get("entries", 0)
        sessions = d.get("sessions_in_journal", 0)
        knowledge = d.get("knowledge", 0)
        last_ts = d.get("last_entry_ts")
        db_size = d.get("db_size_bytes", 0)

        lines.append(f" Entries:   [cyan]{entries:,}[/cyan] ({sessions} sess)")
        lines.append(f" Knowledge: [cyan]{knowledge:,}[/cyan]")
        lines.append(f" DB Size:   {_fmt_bytes(db_size)}")
        lines.append(f" Last:      {_fmt_ts(last_ts)}")

        self.query_one("#journal-content", Static).update("\n".join(lines))
