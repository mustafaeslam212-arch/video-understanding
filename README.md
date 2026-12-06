# video-understanding (Claude Code skill)

Turns educational videos, transcripts and slides into a complete, source-traceable learning package.
Claude Code does the understanding (your normal Claude login — no API key); local scripts do the
deterministic work (frames, slides, transcripts, alignment, checkpoints, PDF).

## Install
Already installed at `~/.claude/skills/video-understanding/`. On a new machine copy the folder there and run:
```
python3 ~/.claude/skills/video-understanding/scripts/setup.py          # venv + deps + tool check + self-tests
python3 ~/.claude/skills/video-understanding/scripts/setup.py --check  # report only
```
System tools (detected, never auto-installed): ffmpeg (video), Chrome/Chromium/Edge (PDF), LibreOffice (pptx, optional),
Tesseract (OCR, optional). Python deps live in the skill's private `.venv`.

## Use (inside Claude Code)
```
/video-understanding lecture.mp4
/video-understanding https://youtube.com/watch?v=...
/video-understanding ./lecture-folder/                 # video + NotebookLM transcript + slides together
/video-understanding lecture.mp4 --mode quick|deep|academic|custom
/video-understanding lecture.mp4 --domain medical --language ar --output ./results
```
or just ask: "make study notes and a quiz from this lecture video and its slides".

## NotebookLM / Gemini transcripts
Export or copy the transcript (txt/md/docx/pdf; timed or untimed) into the folder with the video/slides.
It is detected, copied unchanged to `transcript/original/`, validated (completeness vs duration, repeats, gaps,
unclear marks, cut-off ending) and segmented. Without timestamps, timing is reported as unavailable — never invented —
and transcript↔slide links are content-based with confidence levels.
Automation: Google publishes no public NotebookLM API for consumer notebooks. Manual import is the default; community
tools (e.g. `notebooklm-mcp-cli`/`nlm`, the user's `nbt`) are unofficial and only used with the user's consent.

## Pipeline
`vu.py init → run (fetch, probe, transcript, deck, frames, ocr, align, chunks) → [Claude: visuals, chunk analyses,
lecture, questions, flashcards, quality] → validate → build`. Everything is checkpointed in `project.db`;
interrupted work resumes from `vu.py status`; `build` re-renders outputs without repeating analysis.
See `SKILL.md` and `references/`.

## Tests
```
~/.claude/skills/video-understanding/.venv/bin/python -m pytest -q tests        # synthetic lecture fixtures
VU_NET=1 .venv/bin/python -m pytest -q tests/test_network.py                      # opt-in YouTube download
```
Fixtures are generated (`tests/fixtures/make_fixtures.py`): 4-slide PDF, 90 s video with an incremental slide build
and a revisit, transcripts in SRT/VTT/TXT/MD/JSON/DOCX. `examples/demo_analysis/` is a valid analysis set for them.
