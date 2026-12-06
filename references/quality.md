# Quality audit (analysis/quality.json)

```json
{"findings":[{"category":"possible_factual_error","severity":"warning",
   "detail":"Lecture states X; standard references state Y.","refs":["S0120"],
   "suggestion":"Verify with the instructor/textbook."}],
 "coverage_note":"one honest sentence about coverage/limits"}
```
Categories: ambiguous, transcription_error, contradiction (within the lecture), possible_factual_error,
missing_explanation, outdated, needs_verification, source_conflict (slide vs speech vs transcript), missing_section,
unclear_visual, other.

Rules
- Audit, don't rewrite: the notes keep what the instructor said; the finding explains the concern.
- Flag transcription errors with the likely intended word (domain terms are often misheard).
- Only call something factually wrong when you are confident; otherwise `needs_verification`.
- Do not claim full coverage in `coverage_note` — the automated report measures coverage independently
  (percent of transcript words referenced, slides never referenced, frames not inspected) and both are shown.

Automated checks (vu.py build/quality): transcript completeness (words/min vs duration), repeated passages,
timestamp gaps/order, mid-sentence ending, unclear markers, coverage, uncited slides, image-only slides not
inspected, provenance balance, low-confidence count, duplicate question stems, sections without questions,
schema/ref validation.
