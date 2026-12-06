"""Quality & completeness report = automated checks + Claude's critical audit (analysis/quality.json)."""
from __future__ import annotations
import re
from collections import Counter
from ..analysis.validate import iter_refs, validate_project


def expand(ref, order):
    if not ref.startswith("S"):
        return []
    a, _, b = ref.partition("-")
    if not b:
        return [a]
    try:
        i, j = order.index(a), order.index(b)
    except ValueError:
        return [a]
    return order[i:j + 1]


def ranges(ids):
    out, run = [], []
    for x in ids:
        if run and int(x[1:]) == int(run[-1][1:]) + 1:
            run.append(x)
        else:
            if run:
                out.append(run)
            run = [x]
    if run:
        out.append(run)
    return [r[0] if len(r) == 1 else f"{r[0]}-{r[-1]}" for r in out]


def build_report(proj) -> dict:
    segs = proj.read_json("transcript", "segments.json") or []
    order = [s["id"] for s in segs]
    words = {s["id"]: s["words"] for s in segs}
    val = proj.read_json("transcript", "validation.json") or {}
    lec = proj.read_json("analysis", "lecture.json")
    qb = proj.read_json("analysis", "questions.json")
    vis = proj.read_json("frames", "visuals.json") or {"visuals": []}
    deck = proj.read_json("deck", "deck.json") or {"slides": []}
    vnotes = proj.read_json("analysis", "visuals.json") or []
    chunks = proj.read_json("chunks", "chunks.json") or []
    claude_q = proj.read_json("analysis", "quality.json") or {"findings": []}
    findings, metrics = [], {}

    # transcript checks
    for f in val.get("findings", []):
        findings.append({"severity": f["severity"], "category": f"transcript:{f['kind']}", "detail": f["detail"], "refs": f["refs"]})
    metrics["Transcript"] = f"{val.get('words', 0)} words, {len(segs)} segments, timestamps: {'yes' if val.get('has_timestamps') else 'unavailable'}; {val.get('complete_estimate', '')}"

    # coverage: which transcript content is represented in the analysis (chunks + lecture)
    covered = set()
    for rel in ["lecture.json"] + [f"chunks/{c['id']}.json" for c in chunks]:
        d = proj.read_json("analysis", *rel.split("/"))
        if d:
            for _, r in iter_refs(d):
                covered.update(expand(r, order))
    content = [s["id"] for s in segs if not s["is_heading"] and s["words"] >= 8]
    if content:
        cw = sum(words[i] for i in content if i in covered); tw = sum(words[i] for i in content) or 1
        metrics["Transcript coverage"] = f"{100 * cw / tw:.0f}% of spoken words are referenced by notes"
        missing = [i for i in content if i not in covered]
        big = [i for i in missing if words[i] >= 25]
        if big:
            findings.append({"severity": "warning" if 100 * cw / tw >= 85 else "error", "category": "coverage",
                             "detail": f"{len(big)} substantial segments are not referenced by any note — check they hold no lost content: " + ", ".join(ranges(big)[:20]),
                             "refs": []})
    done = sum(1 for c in chunks if proj.path("analysis", "chunks", f"{c['id']}.json").exists())
    metrics["Chunk analyses"] = f"{done}/{len(chunks)}"

    # visuals
    noted = {v["id"]: v for v in vnotes}
    if vis["visuals"]:
        insp = sum(1 for v in vis["visuals"] if v["id"] in noted and noted[v["id"]]["inspected"] != "ocr_only")
        metrics["Video keyframes"] = f"{len(vis['visuals'])} unique; {insp} described from the image"
    if deck["slides"]:
        cited = set()
        if lec:
            for _, r in iter_refs(lec):
                cited.add(r)
        uncited = [f"D{s['n']}" for s in deck["slides"] if f"D{s['n']}" not in cited and f"D{s['n']}" not in noted]
        metrics["Original slides"] = f"{len(deck['slides'])}; {len(deck['slides']) - len(uncited)} referenced or described"
        if uncited:
            findings.append({"severity": "warning", "category": "coverage", "refs": uncited[:30],
                             "detail": f"{len(uncited)} slide(s) never referenced in the notes or visual notes (content may be missing)."})
        img_only = [f"D{s['n']}" for s in deck["slides"] if not s["text"] and f"D{s['n']}" not in noted]
        if img_only:
            findings.append({"severity": "warning", "category": "unclear_visual", "refs": img_only[:30],
                             "detail": "Image-only slides (no text layer) that were not visually inspected."})
    metrics["OCR"] = proj.meta("ocr_status") or ("done (unverified text)" if proj.path("ocr", "ocr.json").exists() else "not run")

    # provenance balance
    if lec:
        prov = Counter(it["provenance"] for s in lec["sections"] for it in s["items"])
        metrics["Note items by provenance"] = ", ".join(f"{k}: {v}" for k, v in prov.items())
        low = sum(1 for s in lec["sections"] for it in s["items"] if it.get("confidence", "high") != "high")
        if low:
            metrics["Low/medium-confidence items"] = str(low)
    # assessment
    if qb:
        qs = qb["questions"]
        metrics["Questions"] = f"{len(qs)} ({', '.join(f'{k} {v}' for k, v in Counter(q['type'] for q in qs).items())}); " \
                               f"difficulty {dict(Counter(q['difficulty'] for q in qs))}"
        stems = Counter(re.sub(r"\W+", " ", q["stem"].lower()).strip() for q in qs)
        dups = [s for s, c in stems.items() if c > 1]
        if dups:
            findings.append({"severity": "warning", "category": "assessment", "refs": [],
                             "detail": f"{len(dups)} duplicated question stems."})
        if lec:
            tested = {q.get("section") for q in qs}
            untested = [s["id"] for s in lec["sections"] if s["id"] not in tested]
            if untested:
                findings.append({"severity": "info", "category": "assessment", "refs": [],
                                 "detail": f"Sections without questions: {', '.join(untested)}"})
    # Claude's critical audit
    for f in claude_q.get("findings", []):
        findings.append({**f, "category": f["category"]})
    if claude_q.get("coverage_note"):
        metrics["Auditor note"] = claude_q["coverage_note"]
    vrep = validate_project(proj)
    metrics["Data validation"] = "all analysis files valid" if vrep["valid"] else f"{vrep['errors']} error(s) — run `vu.py validate`"
    for f, e in vrep["files"].items():
        for err in e.get("errors", [])[:5]:
            findings.append({"severity": "error", "category": "validation", "detail": f"{f}: {err}", "refs": []})

    sev = Counter(f["severity"] for f in findings)
    summary = f"{sev.get('error', 0)} error(s), {sev.get('warning', 0)} warning(s), {sev.get('info', 0)} note(s)."
    order_s = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order_s.get(f["severity"], 3))
    return {"summary": summary, "metrics": metrics, "findings": findings}


def write_report(proj) -> dict:
    rep = build_report(proj)
    proj.write_json("outputs/quality_report.json", rep, "quality")
    L = ["# Quality & completeness report", "", f"**{rep['summary']}**", "", "| Check | Result |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in rep["metrics"].items()]
    L += ["", "## Findings", ""]
    L += [f"- **{f['severity']}** · {f['category']} — {f['detail']}" + (f" ({', '.join(f['refs'][:8])})" if f.get("refs") else "") for f in rep["findings"]]
    proj.path("outputs", "quality_report.md").write_text("\n".join(L), encoding="utf-8")
    return rep
