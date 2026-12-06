# Architecture

```
SKILL.md (orchestrator: Claude decides, runs scripts, analyzes, validates)
scripts/vu.py ─► src/video_understanding/cli.py
   Layer B  adapters/   inputs (classify, yt-dlp fetch), transcript (srt/vtt/txt/md/json/docx/pdf), slides (pdf/pptx→png+text)
            processing/ media (ffprobe), frames (scene states, dedupe, revisits, incremental builds, keyframes, contact sheets),
                        ocr (optional tesseract), transcript_qc (normalize, validate, chunk)
            storage/    db.py: SQLite project.db (inputs+hashes, stages+fingerprints, artifacts, errors) + workspace
   Layer C  Claude Code itself (subscription auth). analysis/schemas.py = contracts, validate.py = schema+ref gate,
            align.py (time overlap / image match / content Viterbi), domain.py (hint)
   Layer D  learning/ exports (md/csv/json), quiz (offline HTML);  output/ pdf (Chromium), quality, refs
```

Workspace (`<output>/<name>/`): `project.db`, `media/`, `transcript/{original/,segments.json,validation.json,normalized.md}`,
`deck/`, `frames/{keyframes,sheets,thumbs}/ + visuals.json`, `ocr/`, `alignment.json`, `chunks/`, `analysis/`, `outputs/`.

Resume: each stage stores a fingerprint of its inputs+params; `run` skips fresh stages; AI tasks are tracked by the
presence + validity of analysis files, so an interrupted session continues from `vu.py status`. `build` only reads.

Replaceability: each layer talks through JSON files, so e.g. OCR engine, frame detector or PDF renderer can be swapped
without touching the others.

Frame selection: 128×72 grey thumbnails every 2 s (4 s for >3 h) are grouped into stable visual states by the fraction
of changed 8×8 blocks (sensitive for slides/screens, tolerant for camera footage); flickers < 3 s are dropped; a state
matching an earlier one is a revisit (no duplicate image); a state that keeps all previous content and only adds is an
incremental build (both kept); one full-res keyframe is taken near the end of each unique state.

Limitations: one primary video per project (multi-part recordings → one project per part, or concatenate first);
image↔slide matching assumes the slide fills most of the frame (picture-in-picture/camera-filmed screens give lower
confidence); untimed transcripts can only be linked to slides by content (Arabic speech vs English slides matches on
shared English terms only); OCR needs a system tesseract (Claude's own image reading is used otherwise).
