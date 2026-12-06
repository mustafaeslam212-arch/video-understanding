"""Tool detection and tunable parameters. Cross-platform (Linux/macOS/Windows)."""
from __future__ import annotations
import json, os, platform, shutil, sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[3]
CONFIG_FILE = SKILL_DIR / "config.json"

DEFAULTS = {
    # frame sampling / slide detection
    "sample_interval_s": 2.0,      # analysis sampling (small thumbnails, NOT the kept frames)
    "new_state_distance": 0.03,    # fraction of changed 8x8 blocks that starts a new state (slides/screens)
    "camera_state_distance": 0.45, # same, when either frame looks like camera footage
    "duplicate_distance": 0.015,   # <= this vs an earlier state => revisit, not a new image
    "min_state_duration_s": 3.0,   # ignore flickers shorter than this
    # transcript chunking for Claude analysis
    "chunk_words": 2200,
    "segment_words": 120,          # target words per untimed segment
    # alignment
    "content_match_min": 0.12,     # cosine below this => unmatched (never force weak matches)
}

_BROWSER_CANDIDATES = {
    "Linux": ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "/snap/bin/chromium", "microsoft-edge"],
    "Darwin": ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
               "/Applications/Chromium.app/Contents/MacOS/Chromium",
               "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"],
    "Windows": [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
}
_SOFFICE_CANDIDATES = ["soffice", "libreoffice",
                       "/Applications/LibreOffice.app/Contents/MacOS/soffice",
                       r"C:\Program Files\LibreOffice\program\soffice.exe"]


def _which(cands):
    for c in cands:
        p = shutil.which(c) if not os.path.isabs(c) else (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def detect_tools() -> dict:
    sysname = platform.system()
    soffice = _which(_SOFFICE_CANDIDATES)
    if not soffice:  # portable installs, e.g. ~/.local/opt/lo/**/program/soffice
        for base in [Path.home() / ".local/opt", Path("/opt")]:
            if base.exists():
                hits = sorted(base.glob("**/program/soffice"))
                if hits:
                    soffice = str(hits[0]); break
    return {
        "os": sysname,
        "python": sys.version.split()[0],
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "browser": _which(_BROWSER_CANDIDATES.get(sysname, [])),
        "soffice": soffice,
        "tesseract": shutil.which("tesseract"),
        "yt_dlp": True,  # python module in the venv
    }


def load_config() -> dict:
    cfg = {"tools": None, "params": dict(DEFAULTS)}
    if CONFIG_FILE.exists():
        try:
            saved = json.loads(CONFIG_FILE.read_text())
            cfg["tools"] = saved.get("tools")
            cfg["params"].update(saved.get("params", {}))
        except Exception:
            pass
    if not cfg["tools"]:
        cfg["tools"] = detect_tools()
    return cfg


def save_config(tools: dict, params: dict | None = None):
    CONFIG_FILE.write_text(json.dumps({"tools": tools, "params": params or {}}, indent=2))
