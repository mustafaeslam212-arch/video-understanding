#!/usr/bin/env python3
"""First-run setup (stdlib only). Safe to re-run.

  python3 setup.py            # create .venv, install requirements, detect tools, self-test
  python3 setup.py --check    # report only, change nothing

Never uses sudo, never edits shell config, never sets API keys. System tools (ffmpeg,
Chromium, LibreOffice, Tesseract) are only detected; install hints are printed.
"""
import argparse, json, os, platform, shutil, subprocess, sys, venv
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
VENV = SKILL / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
HINTS = {
    "ffmpeg": {"Linux": "sudo apt install ffmpeg", "Darwin": "brew install ffmpeg", "Windows": "winget install Gyan.FFmpeg"},
    "browser": {"Linux": "sudo apt install chromium (or snap install chromium)", "Darwin": "install Google Chrome", "Windows": "Edge/Chrome are usually present"},
    "soffice": {"Linux": "sudo apt install libreoffice-impress (only for .pptx)", "Darwin": "brew install --cask libreoffice", "Windows": "winget install TheDocumentFoundation.LibreOffice"},
    "tesseract": {"Linux": "sudo apt install tesseract-ocr tesseract-ocr-ara (optional)", "Darwin": "brew install tesseract tesseract-lang (optional)", "Windows": "winget install UB-Mannheim.TesseractOCR (optional)"},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--skip-tests", action="store_true")
    a = ap.parse_args()
    osn = platform.system()
    print(f"OS: {osn} {platform.release()} | Python {sys.version.split()[0]}")
    if sys.version_info < (3, 10):
        sys.exit("Python >= 3.10 required")
    if not a.check:
        if not PY.exists():
            print("Creating virtual environment ...")
            venv.create(VENV, with_pip=True)
        print("Installing Python dependencies (user-level, inside the skill's .venv) ...")
        subprocess.check_call([str(PY), "-m", "pip", "install", "-q", "--upgrade", "pip"])
        subprocess.check_call([str(PY), "-m", "pip", "install", "-q", "-r", str(SKILL / "requirements.txt")])
    if not PY.exists():
        sys.exit("venv missing (run without --check)")
    code = ("import sys,json; sys.path.insert(0, %r); from video_understanding.config.settings import detect_tools, save_config;"
            "t=detect_tools(); print(json.dumps(t))" % str(SKILL / "src"))
    tools = json.loads(subprocess.check_output([str(PY), "-c", code], text=True))
    missing_required = []
    for k in ("ffmpeg", "ffprobe", "browser", "soffice", "tesseract"):
        ok = tools.get(k)
        need = "REQUIRED for video" if k in ("ffmpeg", "ffprobe") else "needed for PDF" if k == "browser" else "optional"
        print(f"  {k:10s} {'OK  ' + str(ok) if ok else 'MISSING (' + need + ') -> ' + HINTS.get(k if k != 'ffprobe' else 'ffmpeg', {}).get(osn, '')}")
        if not ok and k in ("ffmpeg", "browser"):
            missing_required.append(k)
    if not a.check:
        subprocess.check_call([str(PY), "-c", code.replace("print(json.dumps(t))", "save_config(t)")])
        print(f"Config written: {SKILL/'config.json'}")
    if not a.check and not a.skip_tests:
        print("Running self-tests ...")
        r = subprocess.call([str(PY), "-m", "pytest", "-q", "-x", str(SKILL / "tests")], cwd=str(SKILL))
        print("Self-tests:", "PASSED" if r == 0 else f"FAILED (exit {r})")
    if missing_required:
        print("Missing system tools (not installed automatically, ask the user):", ", ".join(missing_required))
    print("No API key is used or configured; analysis runs inside Claude Code with your existing login.")


if __name__ == "__main__":
    main()
