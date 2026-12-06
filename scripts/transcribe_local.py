#!/usr/bin/env python3
"""OPTIONAL local transcription fallback (only when no transcript exists).

  vu-venv-python transcribe_local.py <project> [--model small] [--language ar]

Requires `faster-whisper` in the skill venv (NOT installed by default). Model download sizes:
tiny ~75MB, base ~145MB, small ~480MB, medium ~1.5GB, large-v3 ~3GB. Ask the user first.
Writes transcript/local_stt.srt and registers it as the project's transcript; then re-run `vu.py run`.
"""
import argparse, os, subprocess, sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
PY = SKILL / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if Path(sys.prefix).resolve() != (SKILL / ".venv").resolve():
    sys.exit(subprocess.call([str(PY), __file__, *sys.argv[1:]]))
sys.path.insert(0, str(SKILL / "src"))
from video_understanding.storage.db import Project  # noqa
from video_understanding.processing.media import extract_audio  # noqa


def ts(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("project"); ap.add_argument("--model", default="small")
    ap.add_argument("--language"); a = ap.parse_args()
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit(f"faster-whisper not installed. After the user agrees:  {PY} -m pip install faster-whisper")
    p = Project(a.project)
    vids = [i for i in p.inputs() if i["kind"] in ("video", "audio")]
    if not vids:
        sys.exit("no media in project")
    wav = extract_audio(vids[0]["path"], p.path("media", "audio16k.wav"))
    model = WhisperModel(a.model, device="auto", compute_type="int8")
    segs, info = model.transcribe(str(wav), language=a.language, vad_filter=True)
    out = p.path("transcript", "local_stt.srt")
    with open(out, "w", encoding="utf-8") as f:
        for i, s in enumerate(segs, 1):
            f.write(f"{i}\n{ts(s.start)} --> {ts(s.end)}\n{s.text.strip()}\n\n")
    p.add_input(str(out), "transcript", "transcript")
    print(f"[vu] local transcript ({info.language}) -> {out}; now run: vu.py run {p.root}")


if __name__ == "__main__":
    main()
