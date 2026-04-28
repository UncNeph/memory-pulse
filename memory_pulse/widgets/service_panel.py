"""MemoryWeb services + pipeline stats panel."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from memory_pulse.collectors.base import CollectorResult


def _dot(healthy: bool) -> str:
    return "[green]●[/green]" if healthy else "[red]●[/red]"


def _pct_bar(done: int, total: int, width: int = 16) -> str:
    if total == 0:
        return "[" + "░" * width + "]"
    filled = int((done / total) * width)
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}]"


class ServicePanel(Widget):
    """Shows the 5 MemoryWeb services + pipeline health + stats."""

    DEFAULT_CSS = """
    ServicePanel {
        border: round $accent;
        height: auto;
        min-height: 12;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="service-content")

    def on_mount(self) -> None:
        self._render_loading()

    def _render_loading(self) -> None:
        self.query_one("#service-content", Static).update(
            "[dim]Connecting to MemoryWeb…[/dim]"
        )

    def update_data(self, result: CollectorResult) -> None:
        stale_tag = " [yellow]~stale[/yellow]" if result.stale else ""
        title = f"[bold] MemoryWeb Services[/bold]{stale_tag}"

        if not result.data:
            msg = result.error or "No data"
            content = f"{title}\n[red]{msg}[/red]"
            self.query_one("#service-content", Static).update(content)
            return

        d = result.data
        lines = [title, ""]

        # 5 services
        service_order = ["postgres", "pgvector", "redis", "ollama", "celery"]
        svc_map = {s["name"]: s for s in d.get("services", [])}
        for name in service_order:
            svc = svc_map.get(name)
            if svc:
                dot = _dot(svc.get("healthy", False))
                detail = svc.get("detail") or ""
                detail_str = f" [dim]{detail[:20]}[/dim]" if detail else ""
                lines.append(f" {dot} {name:<12}{detail_str}")
            else:
                lines.append(f" [dim]○ {name}[/dim]")

        # Stats
        stats = d.get("stats", {})
        if stats:
            lines.append("")
            src = stats.get("sources", 0)
            mem = stats.get("memories", 0)
            emb = stats.get("embeddings", 0)
            conv = stats.get("conversations", 0)
            tomb = stats.get("tombstoned_memories", 0)
            lines.append(f" [cyan]Src[/cyan]:{src}  [cyan]Mem[/cyan]:{mem}  [cyan]Emb[/cyan]:{emb}")
            lines.append(f" [cyan]Conv[/cyan]:{conv}  [dim]Tomb:{tomb}[/dim]")

        # Pipeline
        ph = d.get("pipeline_health")
        if ph:
            lines.append("")
            done = ph.get("done", 0)
            total = ph.get("total", 0)
            fail = ph.get("failed", 0)
            pend = ph.get("pending", 0)
            running = ph.get("running", 0)
            bar = _pct_bar(done, total)
            pct = (done / total * 100) if total > 0 else 0
            lines.append(f" Pipeline: {done}/{total} done  [red]{fail} fail[/red]")
            lines.append(f" {bar} {pct:.1f}%  pend:{pend} run:{running}")

        latency = f"[dim]{result.latency_ms:.0f}ms[/dim]"
        lines.append(f"\n {latency}")

        self.query_one("#service-content", Static).update("\n".join(lines))
