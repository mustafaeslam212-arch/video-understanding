#!/usr/bin/env python3
"""Entry point. Re-launches itself inside the skill's private venv, then runs the CLI."""
import os, subprocess, sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
VENV = SKILL / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

if Path(sys.prefix).resolve() != VENV.resolve():
    if not PY.exists():
        sys.exit(f"[vu] environment not set up. Run:  python3 {SKILL/'scripts/setup.py'}")
    sys.exit(subprocess.call([str(PY), __file__, *sys.argv[1:]]))

sys.path.insert(0, str(SKILL / "src"))
os.environ.pop("ANTHROPIC_API_KEY", None)  # this tool never calls an LLM API; make that explicit
from video_understanding.cli import main  # noqa: E402

main()
