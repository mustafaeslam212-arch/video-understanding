# Assessment generation

## questions.json
```json
{"questions":[{"id":"Q1","type":"mcq","difficulty":"medium","stem":"…","options":["…","…","…","…"],
  "answer":"C","explanation":"why C is right","distractors":{"A":"why wrong","B":"…","D":"…"},
  "section":"1","refs":["S0004","D2"]}]}
```
Types: `mcq` (answer = letter), `tf` (answer "True"/"False"), `short`, `case`, `scenario`, `application`,
`critical` (answer = model answer). Difficulty easy|medium|hard. `refs` mandatory (the material that justifies the key).

Rules
- Grounded only in the lecture/slides (and external sources if the user asked). AI-explanation-only facts are not
  tested unless labeled.
- Stems read like a real exam: never "according to the lecture / the doctor said".
- One unambiguous best answer; plausible distractors from the same category (other bands, other nerves, other
  functions); avoid "all of the above" unless natural; no giveaway length/wording.
- Spread over all sections; vary types; ~40% easy-medium recall, ~40% application, ~20% hard reasoning/cases.
- Academic mode default: ~1 question per 2–3 minutes of lecture (min 15), plus 2–6 cases for clinical/applied domains.
- Don't repeat one fact across many questions.

## flashcards.json
`{"cards":[{"front":"…","back":"…","tag":"definition|mechanism|classification|relation|value","refs":["S0012"]}]}`
One atomic fact per card; front is a question, back is short. Exported to CSV (Anki-importable) + Markdown.
