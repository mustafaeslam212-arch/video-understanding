# Outputs (`<project>/outputs/`)

| File | Content |
|---|---|
| `learning_package.pdf` / `.html` | cover, contents, objectives, notes+explanations (with slides/frames inline), glossary, comparisons, concept relationships, revision, original slides gallery (with on-screen times), other video visuals, full transcript, questions, answer key, sources, quality report |
| `lecture_notes.md`, `study_guide.md` | editable notes (provenance badges, source pointers); study guide has glossary, tables, Mermaid concept map, revision |
| `question_bank.md`, `quiz.html` | bank with answers; offline interactive quiz (practice/exam mode, filters, score, review wrong answers) |
| `flashcards.csv` / `.md` | Anki-importable CSV (UTF-8 BOM) |
| `transcript.md` | normalized transcript with segment IDs (+ times when real) |
| `quality_report.md/json` | automated + Claude audit |
| `data/*.json` | structured data: segments, deck, visuals, alignment, analysis files |

PDF: headless Chrome/Chromium/Edge prints self-contained HTML (images embedded). Every block uses `dir="auto"`, so
Arabic/English mixed text shapes and orders correctly; `language:"ar"` makes the document RTL.
Sections: `--sections cover,toc,objectives,notes,glossary,comparisons,relations,revision,slides,visuals,transcript,questions,answers,sources,quality`.
Frames that match an original slide are shown once (in "Original slides"). Without a browser the HTML is produced
and the user can print it.

Visual check before delivering: `pdftoppm -r 60 -png -f 1 -l 4 file.pdf /tmp/x` (or open the HTML) and look at
pages with Arabic, tables and images.
