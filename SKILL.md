---
name: video-understanding
description: Turn an educational video, lecture, tutorial or presentation into a complete, source-traceable learning package — structured notes, detailed explanations, original slides and keyframes, full transcript, glossary, comparison tables, concept map, flashcards, question bank, interactive offline quiz, PDF and a quality report. Accepts local videos (mp4/mov/mkv/webm), YouTube/public URLs, NotebookLM/Gemini or other transcripts (srt/vtt/txt/md/docx/pdf/json, timed or untimed), slide decks (pdf/pptx) and images, or a folder holding several of them. Any domain (medicine, programming, engineering, business, languages…), English and Arabic. Use when the user runs /video-understanding or asks to study, explain, analyze, summarize-in-depth, make notes/quiz/PDF from a lecture video, recording, transcript or slides (also "حول المحاضرة لمذاكرة", "اعمل ملخص وأسئلة من الفيديو").
---

# video-understanding — orchestrator

You (Claude Code) are the analysis engine. Local scripts do the deterministic work;
you read their outputs, analyze the content in batches, write JSON that matches the
contracts, validate it, and build the outputs. No API keys, no external LLMs.

`VU="python3 ~/.claude/skills/video-understanding/scripts/vu.py"` (it re-launches itself in the skill's venv).
If it says the environment is not set up: `python3 ~/.claude/skills/video-understanding/scripts/setup.py`.

## 1. Parse the request (ask only if essential)
- Inputs: file(s), folder, or URL. Options the user may give: `--mode quick|deep|academic|custom`
  (default **academic** for lectures; quick if they say "quick/brief"), `--domain auto|medical|programming|engineering|academic|<any>`,
  `--language en|ar|…` (language of the notes; default = the user's language; Arabic notes keep English technical terms),
  `--output DIR` (default `./video-understanding/<name>`), `--sections …` for the PDF.
- Video but no transcript: say so in one line and offer (a) the user's NotebookLM/Gemini transcript (preferred; just
  drop the exported file in), (b) platform subtitles (automatic for URLs when present), (c) optional local Whisper
  (`scripts/transcribe_local.py`, needs `faster-whisper` + model download: **ask first**). If the user has an `nbt`
  command, it is their NotebookLM pipeline — offer it, never run uploads without consent.

## 2. Deterministic processing
```
$VU init <inputs…> [--output DIR] [--name N] [--mode M] [--domain D] [--language L]
$VU run <project>            # fetch, probe, transcript, deck, frames, ocr, align, chunks (checkpointed)
$VU status <project>         # stage table + remaining AI tasks (resume point)
```
Re-running is cheap: fresh stages are reused (input hashes in project.db). `--force frames` rebuilds one stage.
Read `transcript/validation.json` and `alignment.json` notes; report important warnings to the user briefly.

## 3. AI analysis — batch by batch, never the whole lecture at once
Read `references/analysis-contracts.md` before writing any analysis JSON (schemas + examples).
Order (skip what the mode does not need — table below):
1. **Visuals** → `analysis/visuals.json`. View `frames/sheets/sheet_*.jpg` (9 keyframes each) to triage, then open
   individual keyframes / deck slides that carry diagrams, tables, charts, code. Set `inspected` honestly
   (`image` | `contact_sheet` | `ocr_only`). Never describe an image you did not open.
2. **Chunks** → for each chunk: `$VU context <project> C01` (gives the chunk file + summaries of previous chunks),
   read `chunks/C01.md`, write `analysis/chunks/C01.json`. Keep context small: rely on previous summaries, not re-reading.
3. **Lecture** → merge chunk analyses into `analysis/lecture.json` (sections, explanations, glossary, comparisons,
   relations, revision). Domain lens: `references/domain-modes.md`.
4. **Questions / flashcards** → `analysis/questions.json`, `analysis/flashcards.json` (`references/assessment.md`).
5. **Quality audit** → `analysis/quality.json` (`references/quality.md`).
Then `$VU validate <project>`; fix every error (bad refs = fabricated pointers) and re-validate.

## 4. Build outputs
```
$VU build <project> [--formats pdf,md,quiz,json] [--sections cover,toc,objectives,notes,glossary,comparisons,relations,revision,slides,visuals,transcript,questions,answers,sources,quality] [--name NAME]
```
The PDF omits the full transcript by default (user preference); add `transcript` to `--sections` only if asked — transcript.md is still exported. Rebuilding never re-runs analysis. Look at 2–3 rendered PDF pages (pdftoppm → PNG, or the HTML) before declaring
it done, especially for Arabic. Outputs land in `<project>/outputs/`. Details: `references/outputs.md`.

| Mode | AI tasks | Build |
|---|---|---|
| quick | chunks (brief items) → lecture (short sections, key explanations, revision) | `--formats md` (+pdf if asked) sections cover,objectives,notes,revision |
| deep | visuals, chunks, lecture (full decomposition, relations, explanations), quality | md, json, pdf (no questions) |
| academic | everything | pdf (all sections), md, quiz, json, flashcards |
| custom | only what the user asked for | only requested formats/sections |

## Non-negotiable rules
- **Provenance on every item**: `source` (slides/docs text) · `instructor` (transcript) · `ai` (your explanation) ·
  `external` (only if the user asked for research; needs a citation). Never mix them; never present AI text as lecture content.
- **Refs, not invented pointers**: cite `S0012`, `S0012-S0015`, `D4`, `V007`, `C02`. Never type timestamps or page
  numbers yourself — outputs derive them from refs. If the transcript is untimed, timing stays "unavailable".
- **Never drop content**: every substantive transcript segment should be covered (the quality report measures it).
  Don't silently correct the instructor: record suspected errors in `quality.json` and keep the original statement.
- Notes must EXPLAIN (full sentences, numbered steps), not list keywords; no arrows inside Arabic sentences.
- Unclear audio/visual → mark it (`unclear`, confidence low/medium); never guess silently.
- Original transcript files are copied unchanged to `transcript/original/`; originals are never edited or deleted.
- Ask before: installing system packages, downloading models, uploading anything anywhere, using external research.
- Progress: one short line per stage/batch. Final message: what was produced (paths), coverage %, key warnings.
