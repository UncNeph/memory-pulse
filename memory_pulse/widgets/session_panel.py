"""Session capture panel — 3-stage rates + per-session table."""
from __future__ import annotations

from datetime import datetime, timezone

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from memory_pulse.collectors.base import CollectorResult
from memory_pulse.config import BASELINE_DATE


def _pct(num: int, den: int) -> str:
    if den == 0:
        return "N/A"
    return f"{num / den * 100:.0f}%"


def _dot_pct(num: int, den: int) -> str:
    if den == 0:
        return "[dim]N/A[/dim]"
    p = num / den * 100
    color = "green" if p == 100 else "yellow" if p >= 80 else "red"
    return f"[{color}]{num}/{den} ({p:.0f}%) ●[/{color}]"


def _fmt_ts(dt: datetime | None) -> str:
    if not dt:
        return "?"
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


def _fmt_bytes(b: int) -> str:
    if b < 0:
        return "?"
    if b < 1024:
        return f"{b}B"
    if b < 1024 ** 2:
        return f"{b / 1024:.0f}KB"
    if b < 1024 ** 3:
        return f"{b / 1024 ** 2:.1f}MB"
    return f"{b / 1024 ** 3:.2f}GB"


class SessionPanel(Widget):
    """3-stage capture rates + session table."""

    DEFAULT_CSS = """
    SessionPanel {
        border: round $accent;
        height: auto;
        min-height: 14;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="session-content")

    def on_mount(self) -> None:
        self.query_one("#session-content", Static).update(
            "[dim]Scanning sessions…[/dim]"
        )

    def update_data(self, result: CollectorResult) -> None:
        stale_tag = " [yellow]~stale[/yellow]" if result.stale else ""
        baseline_str = BASELINE_DATE.strftime("%Y-%m-%d")
        title = (
            f"[bold] Session Capture[/bold]"
            f" [dim](since {baseline_str})[/dim]{stale_tag}"
        )

        if not result.data:
            msg = result.error or "No data"
            self.query_one("#session-content", Static).update(
                f"{title}\n[red]{msg}[/red]"
            )
            return

        d = result.data
        total = d.get("total_sessions", 0)
        tracked = d.get("tracked_count", 0)
        journaled = d.get("journaled_count", 0)
        ingested = d.get("ingested_count", 0)
        sessions = d.get("sessions", [])

        lines = [title, ""]

        # 3-stage summary
        lines.append(
            f" Tracking:  {_dot_pct(tracked, total)}"
            f"   Journaling: {_dot_pct(journaled, total)}"
            f"   Ingested: {_dot_pct(ingested, total)}"
        )
        lines.append("")

        if not sessions:
            lines.append(f" [dim]No sessions found since {baseline_str}[/dim]")
        else:
            # Header row
            lines.append(
                f" [bold]{'SESSION':<10} {'STARTED':<14} {'MSGS':>5} "
                f"{'SIZE':>7}  {'JOURNALED':<12} {'INGESTED':<10} {'OFFSET':>10}[/bold]"
            )
            lines.append(" " + "─" * 76)
            for s in sessions[:10]:
                sid = s.get("session_id", "?")[:8]
                started = _fmt_ts(s.get("started"))
                msgs = s.get("msg_count", 0)
                size = _fmt_bytes(s.get("size_bytes", 0))

                j_rows = s.get("journaled_rows", 0)
                j_dot = "[green]●[/green]" if s.get("is_journaled") else "[red]○[/red]"
                j_str = f"{j_dot} {j_rows} rows" if s.get("is_journaled") else f"{j_dot} —"

                ing_dot = "[green]●[/green]" if s.get("is_ingested") else "[red]○[/red]"
                ing_str = f"{ing_dot} yes" if s.get("is_ingested") else f"{ing_dot} no"

                off_val = s.get("offset_value")
                off_dot = "[green]●[/green]" if s.get("has_offset") else "[red]○[/red]"
                off_str = f"{off_dot} {off_val:,}" if off_val is not None else f"{off_dot} —"

                lines.append(
                    f" {sid:<10} {started:<14} {msgs:>5} "
                    f"{size:>7}  {j_str:<12} {ing_str:<10} {off_str:>10}"
                )

            if len(sessions) > 10:
                lines.append(f" [dim]… and {len(sessions) - 10} more sessions[/dim]")

        self.query_one("#session-content", Static).update("\n".join(lines))
