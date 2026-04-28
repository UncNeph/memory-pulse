"""Collector: Disk usage (C:, D:) + directory sizes + GPU via nvidia-smi."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

from memory_pulse.config import (
    DISK_DRIVES,
    DIR_SIZE_TARGETS,
    DISK_WARN_PCT,
    DISK_CRIT_PCT,
)
from .base import CollectorResult

SOURCE = "disk"


def gpu_stats() -> list[dict] | None:
    """Query all GPUs via nvidia-smi. Returns list (multi-GPU) or None."""
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=index,name,memory.used,memory.total,temperature.gpu,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return None
        gpus: list[dict] = []
        for line in r.stdout.strip().split("\n"):
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 6:
                try:
                    gpus.append(
                        {
                            "index": int(parts[0]),
                            "name": parts[1],
                            "vram_used_gb": float(parts[2]) / 1024,
                            "vram_total_gb": float(parts[3]) / 1024,
                            "temp_c": int(parts[4]),
                            "util_pct": int(parts[5]),
                        }
                    )
                except (ValueError, IndexError):
                    continue
        return gpus or None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    except Exception:
        return None


def _disk_info(drives: list[str]) -> list[dict[str, Any]]:
    results = []
    for drive in drives:
        try:
            usage = psutil.disk_usage(drive)
            pct = usage.percent
            status = (
                "critical" if pct >= DISK_CRIT_PCT
                else "warn" if pct >= DISK_WARN_PCT
                else "ok"
            )
            results.append(
                {
                    "drive": drive,
                    "total_bytes": usage.total,
                    "used_bytes": usage.used,
                    "free_bytes": usage.free,
                    "pct": pct,
                    "status": status,
                }
            )
        except (PermissionError, FileNotFoundError, OSError) as exc:
            results.append(
                {
                    "drive": drive,
                    "error": str(exc),
                    "pct": 0,
                    "status": "unknown",
                }
            )
    return results


def _dir_sizes(targets: dict[str, Path]) -> dict[str, int]:
    """Return {label: bytes} for each directory target. Best-effort."""
    out: dict[str, int] = {}
    for label, path in targets.items():
        if not path.exists():
            out[label] = -1
            continue
        total = 0
        try:
            for p in path.rglob("*"):
                try:
                    if p.is_file():
                        total += p.stat().st_size
                except (OSError, PermissionError):
                    pass
        except (OSError, PermissionError):
            pass
        out[label] = total
    return out


def _ram_info() -> dict[str, Any]:
    mem = psutil.virtual_memory()
    return {
        "total_gb": mem.total / (1024 ** 3),
        "used_gb": mem.used / (1024 ** 3),
        "pct": mem.percent,
    }


async def collect() -> CollectorResult:
    t0 = time.monotonic()
    try:
        import asyncio
        loop = asyncio.get_event_loop()

        disks, dir_sizes, ram, gpus = await asyncio.gather(
            loop.run_in_executor(None, _disk_info, DISK_DRIVES),
            loop.run_in_executor(None, _dir_sizes, DIR_SIZE_TARGETS),
            loop.run_in_executor(None, _ram_info),
            loop.run_in_executor(None, gpu_stats),
        )

        any_critical = any(d.get("status") == "critical" for d in disks)
        any_warn = any(d.get("status") == "warn" for d in disks)
        healthy = not any_critical

        return CollectorResult(
            source=SOURCE,
            timestamp=__import__("datetime").datetime.now(
                tz=__import__("datetime").timezone.utc
            ),
            healthy=healthy,
            data={
                "disks": disks,
                "dir_sizes": dir_sizes,
                "ram": ram,
                "gpus": gpus,
                "any_warn": any_warn,
                "any_critical": any_critical,
            },
            latency_ms=(time.monotonic() - t0) * 1000,
        )
    except Exception as exc:
        return CollectorResult.failure(
            SOURCE, str(exc), (time.monotonic() - t0) * 1000
        )


# ── Standalone test ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import asyncio, json

    result = asyncio.run(collect())
    print(f"healthy={result.healthy}  latency={result.latency_ms:.1f}ms")
    if result.error:
        print(f"error: {result.error}")
    else:
        for disk in result.data["disks"]:
            print(f"  {disk['drive']}  {disk.get('pct', '?')}%  status={disk.get('status')}")
        print(f"  RAM: {result.data['ram']['used_gb']:.1f}/{result.data['ram']['total_gb']:.0f} GB")
        if result.data["gpus"]:
            for gpu in result.data["gpus"]:
                print(
                    f"  GPU[{gpu['index']}] {gpu['name']}  "
                    f"{gpu['vram_used_gb']:.1f}/{gpu['vram_total_gb']:.0f} GB  "
                    f"{gpu['temp_c']}°C  {gpu['util_pct']}%"
                )
        else:
            print("  GPU: N/A (nvidia-smi not found or no output)")
        for label, size in result.data["dir_sizes"].items():
            if size >= 0:
                print(f"  {label}: {size / (1024**2):.1f} MB")
