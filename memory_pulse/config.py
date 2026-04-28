"""Centralized configuration. Edit here, not in collectors."""
from pathlib import Path
from datetime import datetime, timezone

# ── Paths ──────────────────────────────────────────────────────────────────────
CLAUDE_DIR = Path.home() / ".claude"
PROJECTS_DIR = CLAUDE_DIR / "projects" / "C--Users-techai"
STATE_DIR = CLAUDE_DIR / "state"
OFFSETS_DIR = STATE_DIR / "offsets"
HOOK_LOG = STATE_DIR / "hook_errors.log"
JOURNAL_DB = CLAUDE_DIR / "skills" / "self-learning" / "_knowledge-base" / "memory.db"
SOUL_DIR = CLAUDE_DIR / "soul-system"

# ── URLs ───────────────────────────────────────────────────────────────────────
MEMORYWEB_URL = "http://127.0.0.1:8100"

# ── Disk paths to measure ──────────────────────────────────────────────────────
DISK_DRIVES = ["C:/", "D:/"]

# Directories to show sizes for (label → path)
DIR_SIZE_TARGETS: dict[str, Path] = {
    "Sessions": PROJECTS_DIR,
    "Ollama": Path("D:/") / "ollama" / "models",
    "Claude": CLAUDE_DIR,
    "MW DB": Path("D:/") / "memory-web",
}

# ── Thresholds ─────────────────────────────────────────────────────────────────
BASELINE_DATE = datetime(2026, 3, 7, tzinfo=timezone.utc)   # Hooks-fixed date
DISK_WARN_PCT = 85
DISK_CRIT_PCT = 92
COLLECTOR_TIMEOUT_S = 5.0
REFRESH_INTERVAL_S = 15
