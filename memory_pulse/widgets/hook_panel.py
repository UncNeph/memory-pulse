"""Hook errors panel — log errors + hub telemetry (last fired, success rate)."""
from __future__ import annotations

from datetime import datetime, timezone

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from memory_pulse.collectors.base import CollectorResult
from memory_pulse.config import BASELINE_DATE

_KNOWN_HOOKS = [
    "pre_compact",
    "stop_journal",
    "mw_post",
    "soul_hook",
]


def _fmt_ts(unix_ts: float | None) -> str:
    if unix_ts is None:
        return "[dim]never[/dim]"
    dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc)
    now = datetime.now(tz=timezone.utc)
    delta = now - dt
    if delta.total_seconds() < 60:
        return f"{int(delta.total_seconds())}s ago"
    if delta.days == 0:
        return dt.strftime("%H:%M today")
    if delta.days == 1:
        return "yesterday"
    return dt.strftime("%Y-%m-%d")


class HookPanel(Widget):
    """Shows hook error counts + hub telemetry (last fired, success rate)."""

    DEFAULT_CSS = """
    HookPanel {
        border: round $accent;
        height: auto;
        min-height: 10;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="hook-content")

    def on_mount(self) -> None:
        self._telemetry: CollectorResult | None = None
        self.query_one("#hook-content", Static).update(
            "[dim]Reading hook log…[/dim]"
        )

    def update_telemetry(self, telemetry: CollectorResult) -> None:
        """Called separately with hub telemetry data."""
        self._telemetry = telemetry
        # Re-render if we already have hook log data
        if hasattr(self, "_last_hook_result"):
            self.update_data(self._last_hook_result)

    def update_data(self, result: CollectorResult) -> None:
        self._last_hook_result = result
        stale_tag = " [yellow]~stale[/yellow]" if result.stale else ""
        title = f"[bold] Hook Errors[/bold]{stale_tag}"

        if not result.data:
            msg = result.error or "No data"
            self.query_one("#hook-content", Static).update(
                f"{title}\n[red]{msg}[/red]"
            )
            return

        d = result.data
        lines = [title, ""]

        total = d.get("total", 0)
        since_fix = d.get("since_fix", 0)
        by_hook = d.get("by_hook", {})
        by_hook_since_fix = d.get("by_hook_since_fix", {})
        log_exists = d.get("log_exists", True)

        # Hub telemetry (optional)
        tel_data = self._telemetry.data if self._telemetry and self._telemetry.data else {}
        hub_available = tel_data.get("hub_available", False)
        last_fired = tel_data.get("last_fired", {})
        hook_summary = tel_data.get("hook_summary", {})

        hub_tag = " [cyan dim][hub][/cyan dim]" if hub_available else ""

        if not log_exists:
            lines.append(" [dim]No hook_errors.log found[/dim]")
        else:
            since_dot = "[green]●[/green]" if since_fix == 0 else "[red]●[/red]"
            lines.append(f" Total:     [cyan]{total}[/cyan]")
            lines.append(
                f" Since fix: {since_fix} {since_dot}  "
                f"[dim](≥ {BASELINE_DATE.strftime('%Y-%m-%d')})[/dim]"
            )

        lines.append("")

        # Per-hook row: error count | last fired | success rate
        all_hooks = sorted(set(list(by_hook.keys()) + _KNOWN_HOOKS))
        for hook in all_hooks:
            total_h = by_hook.get(hook, 0)
            fix_h = by_hook_since_fix.get(hook, 0)
            err_dot = "[green]●[/green]" if fix_h == 0 else "[red]●[/red]"

            if hub_available and hook in last_fired:
                fired_str = _fmt_ts(last_fired.get(hook))
                summary = hook_summary.get(hook, {})
                fires = summary.get("total_fires", 0)
                ok = summary.get("success_count", 0)
                rate_str = f"[dim]{ok}/{fires} ok[/dim]" if fires > 0 else ""
                lines.append(
                    f" {err_dot} {hook:<18} err:{fix_h:>3}  "
                    f"last:{fired_str}  {rate_str}"
                )
            else:
                lines.append(
                    f" {err_dot} {hook:<18} {total_h:>4}  [dim]+{fix_h} new[/dim]"
                )

        if hub_available:
            total_events = tel_data.get("total_events", 0)
            hb = tel_data.get("latest_heartbeat")
            hb_str = f"  hb:{_fmt_ts(hb['last_ts'] if hb else None)}" if hb else ""
            lines.append(f"\n [dim]Hub ● {total_events} events{hb_str}[/dim]{hub_tag}")
        else:
            lines.append("\n [dim]Hub ○ not running (Phase 1.5)[/dim]")

        self.query_one("#hook-content", Static).update("\n".join(lines))
