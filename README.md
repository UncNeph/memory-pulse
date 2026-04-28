# MemoryPulse

Distributed Memory Health Monitor — a Textual TUI that gives persistent visibility into the
cross-session memory system running across Windows PC + Spark-1 + Spark-2 + VPS.

## What it does

- Monitors all 6 local data sources in real-time (15s auto-refresh)
- Shows MemoryWeb service health (5 services) + pipeline stats
- Tracks 3-stage session capture rates: Tracked → Journaled → Ingested
- Reports hook error counts with a "since hooks-fixed (Mar 7)" baseline
- Displays disk usage for C: and D: with color-coded thresholds
- Shows GPU VRAM/temp in the header via `nvidia-smi`

## What it doesn't do (yet)

- **Phase 1.5**: No hub API / hook telemetry — that's the next phase
- **Phase 2**: No remote machine monitoring (Spark-1, Spark-2, VPS)
- **Phase 3**: No cross-platform capture (ChatGPT, claude.ai web — no hooks there)
- **Phase 4**: No cross-machine memory sync

## Startup

```bash
cd D:\memory-pulse
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\python -m memory_pulse
```

Or after install:
```bash
.venv\Scripts\memory-pulse
```

## Keyboard shortcuts

| Key | Action |
|-----|--------|
| `r` | Manual refresh |
| `d` | Toggle dark/light theme |
| `s` | Sessions detail view |
| `h` | Hook errors detail view |
| `q` / `Ctrl+C` | Quit |

## Requirements

- Python 3.11+
- MemoryWeb running at `http://127.0.0.1:8100` (optional — degrades gracefully)
- `nvidia-smi` on PATH (optional — shows N/A if missing)
- Read access to `~/.claude/` directory

## Architecture

```
Phase 1 (now):    TUI reads local files + HTTP directly
Phase 1.5:        Hub process on :8200 + hook telemetry DB
Phase 2:          Remote daemons push heartbeats to hub
Phase 3:          Browser extension / ChatGPT export ingestion
Phase 4:          Cross-machine memory sync with CRDT
```

## Known limits

- SQLite reads are **read-only** — the TUI never writes to `memory.db`
- Session capture rates only count sessions started **after 2026-03-07** (hooks-fixed baseline)
- GPU stats require `nvidia-smi` in PATH — WSL or non-NVIDIA machines show N/A
- MemoryWeb panel goes stale (yellow) if the API is unreachable, never blanks
