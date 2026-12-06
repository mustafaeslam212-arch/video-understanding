"""Markdown / CSV / JSON exports (editable study material)."""
from __future__ import annotations
import csv, json
from pathlib import Path
from ..output.refs import RefIndex

BADGE = {"source": "📄 Slide/Source", "instructor": "🎙 Lecture", "ai": "🤖 AI explanation", "external": "🌐 External"}


def _items_md(items, ri):
    out = []
    for it in items:
        refs = f" — _{ri.labels(it['refs'])}_" if it.get("refs") else ""
        conf = f" ⚠ confidence: {it['confidence']}" if it.get("confidence", "high") != "high" else ""
        cite = f" ({it['citation']})" if it.get("citation") else ""
        out.append(f"- **[{it.get('kind', 'fact')}]** {it['text']} `{BADGE[it['provenance']]}`{cite}{refs}{conf}")
    return "\n".join(out)


def lecture_md(lec, ri) -> str:
    L = [f"# {lec['title']}", ""]
    if lec.get("subtitle"):
        L += [f"_{lec['subtitle']}_", ""]
    L += [f"**Domain:** {lec['domain']}  ", f"**Instructor:** {lec.get('instructor') or 'not stated'}", "",
          "> Provenance legend: 📄 written on slides/source · 🎙 said in the lecture · 🤖 AI explanation (not from the lecture) · 🌐 external source", "",
          "## Learning objectives", *[f"- {o}" for o in lec["objectives"]], ""]
    if lec.get("prerequisites"):
        L += ["## Prerequisites", *[f"- {o}" for o in lec["prerequisites"]], ""]
    for s in lec["sections"]:
        L += [f"## {s['id']}. {s['title']}" + (f" — {s['title_alt']}" if s.get("title_alt") else ""), "",
              s["summary"], "", _items_md(s["items"], ri), ""]
        if s.get("visuals"):
            L += [f"_Visuals: {ri.labels(s['visuals'])}_", ""]
        for e in s.get("explanations", []):
            L += [f"### 🤖 Explained: {e['concept']}", "", e["explanation"], ""]
            if e.get("steps"):
                L += [*[f"{i}. {x}" for i, x in enumerate(e["steps"], 1)], ""]
            if e.get("example"):
                L += [f"**Example:** {e['example']}", ""]
            if e.get("implications"):
                L += [f"**Why it matters:** {e['implications']}", ""]
            if e.get("misconceptions"):
                L += ["**Common misunderstandings:**", *[f"- {m}" for m in e["misconceptions"]], ""]
            if e.get("based_on"):
                L += [f"_Builds on: {ri.labels(e['based_on'])}_", ""]
    return "\n".join(L)


def study_guide_md(lec, ri) -> str:
    L = [f"# Study guide — {lec['title']}", "", "## Objectives", *[f"- {o}" for o in lec["objectives"]], "",
         "## Key points by section"]
    for s in lec["sections"]:
        L += [f"### {s['id']}. {s['title']}", s["summary"], ""]
        keys = [i for i in s["items"] if i.get("kind") in ("definition", "principle", "mechanism", "classification", "warning", "clinical", "equation")] or s["items"][:4]
        L += [f"- {i['text']}" for i in keys] + [""]
    if lec.get("glossary"):
        L += ["## Glossary", "", "| Term | Definition | Arabic | Source |", "|---|---|---|---|"]
        L += [f"| {t['term']} | {t['definition']} | {t.get('arabic') or ''} | {ri.labels(t['refs'])} |" for t in lec["glossary"]]
        L += [""]
    for c in lec.get("comparisons", []):
        L += [f"## {c['title']}", "", "| " + " | ".join(c["columns"]) + " |", "|" + "---|" * len(c["columns"])]
        L += ["| " + " | ".join(r) + " |" for r in c["rows"]]
        L += [f"_{BADGE[c['provenance']]} — {ri.labels(c['refs'])}_", ""]
    if lec.get("relations"):
        L += ["## Concept map", "", "```mermaid", "graph LR"]
        ids = {}
        def nid(x):
            ids.setdefault(x, f"n{len(ids)}"); return ids[x]
        for r in lec["relations"]:
            L.append(f'  {nid(r["source"])}["{r["source"]}"] -->|{r["relation"]}| {nid(r["target"])}["{r["target"]}"]')
        L += ["```", ""]
    L += ["## Final revision", *[f"- {x}" for x in lec["revision_summary"]], ""]
    return "\n".join(L)


def questions_md(qb, ri, with_answers=True) -> str:
    L = ["# Question bank", ""]
    for q in qb["questions"]:
        L += [f"**{q['id']}** `{q['type']}` `{q['difficulty']}`  ", q["stem"]]
        for i, o in enumerate(q.get("options", [])):
            L.append(f"   {'ABCDEFG'[i]}) {o}")
        if with_answers:
            L += ["", f"> **Answer:** {q['answer']} — {q['explanation']}"]
            for k, v in (q.get("distractors") or {}).items():
                L.append(f"> - {k}: {v}")
            L.append(f"> _Source: {ri.labels(q['refs'])}_")
        L.append("")
    return "\n".join(L)


def flashcards_out(fc, ri, out_dir: Path):
    with open(out_dir / "flashcards.csv", "w", newline="", encoding="utf-8-sig") as f:   # BOM: Excel/Anki-friendly Arabic
        w = csv.writer(f)
        w.writerow(["front", "back", "tag", "source"])
        for c in fc["cards"]:
            w.writerow([c["front"], c["back"], c["tag"], ri.labels(c.get("refs"))])
    md = ["# Flashcards", ""] + [f"**Q:** {c['front']}  \n**A:** {c['back']}  \n_{c['tag']} · {ri.labels(c.get('refs'))}_\n" for c in fc["cards"]]
    (out_dir / "flashcards.md").write_text("\n".join(md), encoding="utf-8")


def transcript_md(proj, ri) -> str:
    from ..processing.frames import fmt_t
    segs = proj.read_json("transcript", "segments.json") or []
    L = ["# Transcript (normalized whitespace only — original file kept in transcript/original/)", ""]
    for s in segs:
        t = f" {fmt_t(s['start'])}" if s["start"] is not None else ""
        L.append(f"**[{s['id']}{t}]** {s['text']}\n")
    return "\n".join(L)


def export_all(proj) -> list[str]:
    ri = RefIndex(proj)
    out = proj.path("outputs"); out.mkdir(exist_ok=True)
    (out / "data").mkdir(exist_ok=True)
    written = []
    lec = proj.read_json("analysis", "lecture.json")
    if lec:
        (out / "lecture_notes.md").write_text(lecture_md(lec, ri), encoding="utf-8")
        (out / "study_guide.md").write_text(study_guide_md(lec, ri), encoding="utf-8")
        written += ["lecture_notes.md", "study_guide.md"]
    qb = proj.read_json("analysis", "questions.json")
    if qb:
        (out / "question_bank.md").write_text(questions_md(qb, ri), encoding="utf-8")
        written.append("question_bank.md")
    fc = proj.read_json("analysis", "flashcards.json")
    if fc:
        flashcards_out(fc, ri, out); written += ["flashcards.csv", "flashcards.md"]
    if proj.read_json("transcript", "segments.json"):
        (out / "transcript.md").write_text(transcript_md(proj, ri), encoding="utf-8"); written.append("transcript.md")
    # structured JSON bundle (stable, validated sources)
    for rel in ["transcript/segments.json", "deck/deck.json", "frames/visuals.json", "alignment.json",
                "analysis/lecture.json", "analysis/questions.json", "analysis/flashcards.json",
                "analysis/quality.json", "analysis/visuals.json"]:
        p = proj.path(rel)
        if p.exists():
            (out / "data" / rel.replace("/", "__")).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    written.append("data/")
    return written
