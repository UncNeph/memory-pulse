"""Fire-and-forget hook telemetry reporter.

Drop this snippet at the END of each hook's main():

    from memory_pulse.hub.reporter import report_hook
    report_hook("stop_journal", session_id=session_id, success=True, duration_ms=elapsed_ms)

Or use stdlib-only version (no memory_pulse import needed):

    import json, urllib.request
    try:
        urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:8200/api/telemetry/hook",
            data=json.dumps({"machine_id": "windows-pc", "hook_name": "stop_journal",
                             "session_id": session_id, "success": True}).encode(),
            headers={"Content-Type": "application/json"}), timeout=0.2)
    except Exception:
        pass

Max 0.2s wait, always silent fail — never blocks the hook.
"""
from __future__ import annotations

import json
import socket
import urllib.request

HUB_URL = "http://127.0.0.1:8200"
_TIMEOUT_S = 0.2


def report_hook(
    hook_name: str,
    *,
    session_id: str | None = None,
    success: bool = True,
    duration_ms: float = 0.0,
    error: str | None = None,
    machine_id: str | None = None,
) -> None:
    """Post a hook execution event to the hub. Fire-and-forget, max 0.2s."""
    if machine_id is None:
        try:
            machine_id = socket.gethostname()
        except Exception:
            machine_id = "unknown"

    payload = {
        "machine_id": machine_id,
        "hook_name": hook_name,
        "session_id": session_id,
        "success": success,
        "duration_ms": duration_ms,
        "error": error,
    }
    try:
        req = urllib.request.Request(
            f"{HUB_URL}/api/telemetry/hook",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=_TIMEOUT_S)
    except Exception:
        pass  # Never block the hook


def report_heartbeat(
    *,
    machine_id: str | None = None,
    cpu_pct: float | None = None,
    ram: dict | None = None,
    disk: list | None = None,
    gpu: list | None = None,
    services: dict | None = None,
) -> None:
    """Post a machine heartbeat. Fire-and-forget, max 0.2s."""
    if machine_id is None:
        try:
            machine_id = socket.gethostname()
        except Exception:
            machine_id = "unknown"

    payload = {
        "machine_id": machine_id,
        "cpu_pct": cpu_pct,
        "ram": ram,
        "disk": disk,
        "gpu": gpu,
        "services": services,
    }
    try:
        req = urllib.request.Request(
            f"{HUB_URL}/api/heartbeat",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=_TIMEOUT_S)
    except Exception:
        pass
