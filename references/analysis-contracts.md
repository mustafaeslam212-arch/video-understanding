# Analysis contracts (what Claude writes in `<project>/analysis/`)

Source of truth: `src/video_understanding/analysis/schemas.py` (Pydantic). `vu.py validate` checks schema AND that
every ref exists. Write UTF-8 JSON, `ensure_ascii` off (Arabic stays readable).

## Refs
| Ref | Meaning | Exists when |
|---|---|---|
| `S0012`, `S0012-S0015` | transcript segment(s) | `transcript/segments.json` |
| `D4` | original deck slide 4 (global numbering across decks) | `deck/deck.json` |
| `V007` | unique video keyframe | `frames/visuals.json` |
| `C02` | chunk | `chunks/chunks.json` |
| `ext:1` | `lecture.external_sources[0]` | user requested research |

## Provenance
- `source` — written on the slides/PDF/document (verified text layer or what you SAW on the slide image). Needs refs.
- `instructor` — said in the transcript. Needs refs. Paraphrase faithfully; keep numbers/doses/values exact.
- `ai` — your explanation, inference, example, mnemonic. Refs optional (`based_on` for explanations).
- `external` — outside research the user asked for. Needs `citation` (+ `ext:n` ref).
If slide and speech say the same thing, use `source` and cite both (`["D4","S0031"]`).
If they conflict, keep both items and add a `source_conflict` finding to quality.json.

## analysis/visuals.json  (list)
```json
[{"id":"V004","inspected":"image","kind":"diagram","title":"Cross-bridge cycle",
  "description":"4-step cycle drawn as a loop: attach → power stroke → detach (ATP) → re-cock.",
  "relationships":["ATP binding → myosin detaches"],"text_read":"Power stroke; ADP + Pi","unclear":null,"important":true}]
```
`kind`: slide|diagram|chart|table|code|demo|camera|title|other. Set `important:false` for title/camera/talking-head
frames so they are not printed in the gallery. Describe only what is visible; uncertain labels go in `unclear`.

## analysis/chunks/C01.json
```json
{"chunk_id":"C01","summary":"2–5 sentences, used as context for later chunks",
 "topics":[{"title":"Sliding filament theory","items":[
   {"text":"Actin slides over myosin; filaments do not shorten.","kind":"principle","provenance":"instructor","refs":["S0003"]}]}],
 "terms":[{"term":"Sarcomere","definition":"…","arabic":"القسيم العضلي","provenance":"ai","refs":[]}],
 "unclear":[{"text":"'apparent instability'","issue":"probably 'aberrant' (transcription)","refs":["S0040"]}],
 "visuals_discussed":["V004","D3"]}
```
Item `kind`: definition, principle, mechanism, process, classification, example, procedure, application, limitation,
exception, fact, clinical, code, equation, warning, tip (free text allowed). `confidence`: high|medium|low.
Capture EVERY substantive point in the chunk (numbers, lists, exceptions, the instructor's emphasis, "exam" hints).

## analysis/lecture.json
```json
{"title":"…","subtitle":null,"instructor":null,"domain":"medical","language":"ar",
 "objectives":["…"],"prerequisites":["…"],
 "sections":[{"id":"1","title":"Sliding filament theory","title_alt":"نظرية انزلاق الخيوط",
   "summary":"…","refs":["S0003-S0009"],
   "items":[{"text":"…","kind":"mechanism","provenance":"source","refs":["D2","S0004"]}],
   "explanations":[{"concept":"Why the A-band stays constant","explanation":"…","steps":["…"],
       "example":"…","implications":"…","misconceptions":["…"],"based_on":["S0004"],"provenance":"ai"}],
   "visuals":["D2","V003"]}],
 "glossary":[{"term":"…","definition":"…","arabic":"…","provenance":"instructor","refs":["S0005"]}],
 "comparisons":[{"title":"…","columns":["A","B","C"],"rows":[["…","…","…"]],"provenance":"source","refs":["D5"]}],
 "relations":[{"source":"Ca2+","relation":"binds","target":"Troponin","provenance":"instructor","refs":["S0005"]}],
 "revision_summary":["…"],"external_sources":[]}
```
- Sections follow the lecture's own order (do not reorder topics unless asked).
- `visuals` lists the slides/keyframes printed inside that section (each image printed once).
- Explanations go beyond the lecture: always `provenance:"ai"` unless restating the lecture.
- Arabic notes (`language:"ar"`): Arabic sentences with English technical terms kept in English.
- **Write to be understood without the video** (user feedback 2026-12-07: keyword bullets were "مش مفهوم"):
  every item is a full explanatory sentence (what + how/why), section `summary` is a real 2–3 sentence intro,
  procedures go as numbered `steps` in an explanation, UI paths written as words ("ادخل Sales ثم Configuration ثم Settings").
- **No arrows (→ ›) inside Arabic prose** — they flip direction in RTL. Use words (ثم / بعدين / يبقى) or numbered steps.
  Arrows are fine only inside an all-English phrase.

## analysis/questions.json, flashcards.json, quality.json
See `assessment.md` and `quality.md`.
