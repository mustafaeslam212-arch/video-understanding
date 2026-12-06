"""Learning-package PDF: one self-contained HTML (images embedded) printed by headless Chromium.

Chromium gives correct Arabic shaping + bidi; every text block uses dir="auto" so mixed
Arabic/English paragraphs and table cells lay out correctly. Sections are selectable.
"""
from __future__ import annotations
import base64, html, io, os, shutil, subprocess, tempfile, time
from pathlib import Path
from ..output.refs import RefIndex
from ..processing.frames import fmt_t

ALL_SECTIONS = ["cover", "toc", "objectives", "notes", "glossary", "comparisons", "relations", "revision",
                "slides", "visuals", "transcript", "questions", "answers", "sources", "quality"]
DEFAULT_SECTIONS = [s for s in ALL_SECTIONS if s != "transcript"]  # user 2026-12-07: no transcript in the PDF unless asked

import re as _re
_AR = _re.compile(r"[\u0600-\u06FF]")
_LAT = _re.compile(r"[A-Za-z]")
# a run of Latin text (words, numbers, UI paths "A › B", inline arrows between Latin words)
_LATIN_RUN = _re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,:/%+×()'’&_#@\-›→=]*[A-Za-z0-9)%]|[A-Za-z0-9]")


def E(s):
    """Escape text. When it contains Arabic, isolate each English run with <bdi dir=ltr> so
    terms/UI paths keep their order, and mirror free-standing arrows (→ becomes ← in RTL prose)."""
    s = str(s or "")
    if not _AR.search(s):
        return html.escape(s)
    out, last = [], 0
    for m in _LATIN_RUN.finditer(s):
        a, b = m.start(), m.end()
        run = s[a:b]
        # keep brackets balanced inside the isolated run (else they mirror: "((Feedback")
        while run.count("(") > run.count(")") and run.startswith("("):
            run = run[1:]; a += 1
        while run.count(")") > run.count("(") and run.endswith(")"):
            run = run[:-1]; b -= 1
        out.append(html.escape(s[last:a]).replace("→", "←").replace("⟶", "←"))
        out.append(f'<bdi dir="ltr">{html.escape(run)}</bdi>')
        last = b
    out.append(html.escape(s[last:]).replace("→", "←").replace("⟶", "←"))
    return "".join(out)


def block_dir(text: str, ar_doc: bool = False) -> str:
    a, l = len(_AR.findall(text)), len(_LAT.findall(text))
    return "rtl" if a and a >= (0.12 if ar_doc else 0.25) * (a + l) else "ltr"


_AUTO = _re.compile(r'<(\w+)([^<>]*?) dir="auto">')
_END = _re.compile(r"</(?:li|p|div|td|th|h\d|figcaption)>")


def resolve_dirs(doc: str, ar_doc: bool = False) -> str:
    """Replace dir="auto" by an explicit rtl/ltr chosen from the block's own text
    (dir=auto follows the FIRST letter, which breaks Arabic lines that start with an English term)."""
    def fix(m):
        rest = doc[m.end(): m.end() + 1500]
        e = _END.search(rest)
        txt = _re.sub(r"<[^>]+>", "", rest[: e.start() if e else 400])
        txt = _re.sub(r'<span class="ref".*?</span>', "", txt)
        return f'<{m.group(1)}{m.group(2)} dir="{block_dir(txt, ar_doc)}">'
    return _AUTO.sub(fix, doc)
PROV = {"source": ("Slide/source", "p-src"), "instructor": ("Lecture", "p-ins"),
        "ai": ("AI explanation", "p-ai"), "external": ("External", "p-ext")}

CSS = r"""
@page{size:A4;margin:16mm 15mm 18mm 15mm;@bottom-center{content:"\2066" counter(page) " / " counter(pages) "\2069";font:9pt "Noto Sans",sans-serif;color:#7b8a88}}
@page cover{margin:0;@bottom-center{content:none}}
:root{--t:#0e6e6a;--td:#0a4d4a;--tl:#e3f2f0;--g:#b7791f;--gl:#fdf3e1;--ink:#1d2b2a;--mut:#62716f;--line:#d8e2e0;--rose:#b03a48}
*{box-sizing:border-box}
body{font-family:"IBM Plex Sans","Noto Sans","IBM Plex Sans Arabic","Noto Naskh Arabic","Noto Sans Arabic",sans-serif;font-size:10.5pt;line-height:1.62;color:var(--ink);margin:0}
:lang(ar),[dir=rtl]{font-family:"IBM Plex Sans Arabic","Noto Naskh Arabic","Noto Sans Arabic","Noto Sans",sans-serif}
h1,h2,h3{color:var(--td);line-height:1.3;break-after:avoid}
h2.part{font-size:20pt;border-bottom:3px solid var(--g);padding-bottom:6px;margin:0 0 14px;break-before:page}
h2.part.flow{break-before:auto;margin-top:22px}
h3{font-size:13.5pt;margin:18px 0 6px;border-inline-start:4px solid var(--t);padding-inline-start:9px}
h4{font-size:11pt;margin:12px 0 4px;color:var(--t)}
[dir=rtl]{text-align:right}[dir=ltr]{text-align:left}
.cover{page:cover;height:297mm;background:linear-gradient(160deg,var(--td) 0%,var(--t) 62%,#13867f 100%);color:#fff;padding:38mm 22mm;position:relative;break-after:page}
.cover .kicker{letter-spacing:.25em;font-size:10pt;color:#f3d9a8;text-transform:uppercase}
.cover h1{color:#fff;font-size:30pt;margin:10mm 0 4mm;line-height:1.2}
.cover .sub{font-size:14pt;opacity:.9}
.cover .meta{position:absolute;bottom:30mm;inset-inline:22mm;border-top:1px solid rgba(255,255,255,.35);padding-top:6mm;font-size:10pt;display:grid;grid-template-columns:1fr 1fr;gap:3mm 10mm}
.cover .meta b{color:#f3d9a8;font-weight:600;display:block;font-size:8.5pt;letter-spacing:.08em;text-transform:uppercase}
.cover .legend{margin-top:16mm;display:flex;flex-wrap:wrap;gap:3mm}
.toc ol{columns:1;padding:0;list-style:none}.toc li{display:flex;border-bottom:1px dotted var(--line);padding:3px 0}
.toc li span{flex:1}.toc li a{color:var(--ink);text-decoration:none}
.badge{display:inline-block;font-size:7.5pt;font-weight:600;padding:0 6px;border-radius:4px;vertical-align:1px;white-space:nowrap;unicode-bidi:isolate}
.p-src{background:#e7eefc;color:#2a4d9b}.p-ins{background:var(--tl);color:var(--td)}.p-ai{background:var(--gl);color:#8a5a12}.p-ext{background:#f1e6f5;color:#6d3b80}
.kind{font-size:7.5pt;color:var(--mut);text-transform:uppercase;letter-spacing:.06em;unicode-bidi:isolate}
.ref{color:#97a3a1;font-size:7.5pt;unicode-bidi:isolate;white-space:nowrap}
bdi{unicode-bidi:isolate}
ul,ol{padding-inline:18px}ul.items{margin:4px 0}ul.items li{margin:4px 0}
.low{border-bottom:1.5px dashed var(--rose)}
.summary{background:#f5f8f7;border-radius:8px;padding:8px 12px;margin:6px 0 8px;color:#33413f}
.explain{border:1px solid #ecd9b6;background:#fffaf1;border-radius:10px;padding:9px 13px;margin:10px 0;break-inside:avoid}
.explain h4{color:#8a5a12;margin-top:0}
table{width:100%;border-collapse:collapse;margin:8px 0 14px;font-size:9.5pt;break-inside:auto}
thead{display:table-header-group}tr{break-inside:avoid}
th{background:var(--t);color:#fff;text-align:start;padding:6px 8px;font-weight:600}
td{border-bottom:1px solid var(--line);padding:5px 8px;vertical-align:top}
tr:nth-child(even) td{background:#f8fbfa}
figure{margin:8px 0 14px;break-inside:avoid;text-align:center}
figure img{max-width:100%;max-height:118mm;border:1px solid var(--line);border-radius:6px}
figcaption{font-size:8.5pt;color:var(--mut);margin-top:3px;text-align:start}
.gallery{display:grid;grid-template-columns:1fr 1fr;gap:6mm}
.gallery figure img{max-height:70mm}
.vnote{font-size:9pt;text-align:start;margin-top:3px}
.seg{margin:0 0 5px;font-size:9.5pt}.seg .sid{color:var(--t);font-weight:600;font-size:8pt;unicode-bidi:isolate;white-space:nowrap}
.q{break-inside:avoid;margin:0 0 10px;padding:8px 10px;border:1px solid var(--line);border-radius:8px}
.q .opts{margin:4px 0 0;padding-inline-start:20px;list-style:upper-alpha}
.a{break-inside:avoid;margin:0 0 8px;font-size:9.5pt;border-inline-start:3px solid var(--g);padding-inline-start:9px}
.warn{background:#fdf0f1;border-inline-start:4px solid var(--rose);padding:6px 10px;border-radius:6px;margin:6px 0;font-size:9.5pt}
.info{background:var(--tl);border-inline-start:4px solid var(--t);padding:6px 10px;border-radius:6px;margin:6px 0;font-size:9.5pt}
.sev-error{color:var(--rose);font-weight:700}.sev-warning{color:#a8650d;font-weight:600}.sev-info{color:var(--mut)}
.small{font-size:8.5pt;color:var(--mut)}
"""


def img_data(path: str, max_w=1400, quality=80) -> str:
    from PIL import Image
    try:
        im = Image.open(path).convert("RGB")
    except Exception:
        return ""
    im.thumbnail((max_w, max_w))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def badge(prov):
    t, c = PROV.get(prov, (prov, "p-ins"))
    return f'<span class="badge {c}">{t}</span>'


LABELS = {
    "en": {"example": "Example:", "why": "Why it matters:", "mis": "Common misunderstandings:", "builds": "Builds on:"},
    "ar": {"example": "مثال:", "why": "ليه ده مهم:", "mis": "أخطاء شائعة:", "builds": "مبني على:"},
}


class Builder:
    def __init__(self, proj, sections):
        self.p = proj
        self.ri = RefIndex(proj)
        self.sec = [s for s in ALL_SECTIONS if s in sections]
        self.lec = proj.read_json("analysis", "lecture.json")
        self.qb = proj.read_json("analysis", "questions.json")
        self.quality = proj.read_json("analysis", "quality.json")
        self.vnotes = {v["id"]: v for v in (proj.read_json("analysis", "visuals.json") or [])}
        self.deck = proj.read_json("deck", "deck.json") or {"slides": []}
        self.vis = proj.read_json("frames", "visuals.json") or {"visuals": []}
        self.segs = proj.read_json("transcript", "segments.json") or []
        self.lang = (self.lec or {}).get("language") or "en"
        self.toc = []
        self.used_refs = set()
        self.L = LABELS["ar" if self.lang.startswith("ar") else "en"]

    def refs(self, refs):
        if not refs:
            return ""
        self.used_refs.update(refs)
        return f' <span class="ref" dir="ltr">[{html.escape(self.ri.labels(refs))}]</span>'

    MAJOR = {"notes", "slides", "visuals", "transcript", "questions", "answers", "quality"}

    def part(self, key, title):
        self.toc.append((key, title))
        cls = "part" if key in self.MAJOR else "part flow"
        return f'<h2 class="{cls}" id="{key}">{E(title)}</h2>'

    def figure_for(self, ref):
        if ref.startswith("D"):
            s = self.ri.slides.get(ref)
            if not s:
                return ""
            cap = f"Slide {ref[1:]} — {s['source']} p.{s['page']} (original)"
            src = s["image"]
        elif ref.startswith("V"):
            v = self.ri.visuals.get(ref)
            if not v:
                return ""
            occ = ", ".join(f"{fmt_t(a)}–{fmt_t(b)}" for a, b in v["occurrences"])
            cap = f"Video frame {ref} — shown {occ}"
            src = v["image"]
        else:
            return ""
        note = self.vnotes.get(ref)
        nd = ""
        if note:
            how = {"image": "inspected by Claude", "contact_sheet": "seen at contact-sheet resolution", "ocr_only": "OCR text only — image not inspected"}[note["inspected"]]
            nd = f'<div class="vnote" dir="auto"><b dir="ltr">{E(note.get("title") or note["kind"])}</b> — {E(note["description"])} <span class="small">({how})</span>'
            if note.get("relationships"):
                nd += "<br>" + "; ".join(E(r) for r in note["relationships"])
            if note.get("unclear"):
                nd += f'<br><span class="sev-warning">Unclear: {E(note["unclear"])}</span>'
            nd += "</div>"
        return f'<figure><img src="{img_data(src)}"><figcaption>{E(cap)}</figcaption>{nd}</figure>'

    # ---- sections ----
    def cover(self):
        m = self.p.all_meta()
        lec = self.lec or {}
        probe = self.p.read_json("media", "probe.json") or {}
        rows = [("Domain", lec.get("domain") or (m.get("domain_hint") or {}).get("guess")),
                ("Instructor", lec.get("instructor") or "not stated"),
                ("Duration", f"{probe['duration']/60:.0f} min" if probe.get("duration") else "n/a"),
                ("Sources", ", ".join(Path(i["path"]).name for i in self.p.inputs())[:160]),
                ("Generated", time.strftime("%Y-%m-%d")), ("Mode", m.get("mode", "academic"))]
        meta = "".join(f"<div><b>{E(k)}</b>{E(v)}</div>" for k, v in rows)
        legend = "".join(badge(k) + " " for k in PROV if k != "instructor") + \
            '<span class="badge p-ins">no label = Lecture (instructor)</span>'
        return (f'<section class="cover"><div class="kicker">Learning package</div><h1 dir="auto">{E(lec.get("title") or m.get("title") or "Lecture")}</h1>'
                f'<div class="sub" dir="auto">{E(lec.get("subtitle") or "")}</div><div class="legend">{legend}</div><div class="meta">{meta}</div></section>')

    def objectives(self):
        if not self.lec:
            return ""
        h = self.part("objectives", "Learning objectives")
        h += "<ul>" + "".join(f'<li dir="auto">{E(o)}</li>' for o in self.lec["objectives"]) + "</ul>"
        if self.lec.get("prerequisites"):
            h += "<h4>Prerequisites</h4><ul>" + "".join(f'<li dir="auto">{E(o)}</li>' for o in self.lec["prerequisites"]) + "</ul>"
        val = self.p.read_json("transcript", "validation.json") or {}
        if not val.get("has_timestamps", True):
            h += '<div class="info">Timing note: the transcript has no timestamps, so source pointers use segment IDs (S0001…) and slide numbers instead of times.</div>'
        return h

    def notes(self):
        if not self.lec:
            return ""
        h = self.part("notes", "Lecture notes & explanations")
        shown = set()
        for s in self.lec["sections"]:
            h += f'<h3 dir="auto">{E(s["title"])} <span class="small">§{E(s["id"])}</span></h3>'
            if s.get("title_alt"):
                h += f'<div class="small" dir="auto">{E(s["title_alt"])}</div>'
            h += f'<div class="summary" dir="auto">{E(s["summary"])}{self.refs(s.get("refs"))}</div><ul class="items">'
            for it in s["items"]:
                low = ' class="low"' if it.get("confidence", "high") != "high" else ""
                cite = f' <span class="small">({E(it["citation"])})</span>' if it.get("citation") else ""
                b = "" if it["provenance"] == "instructor" else " " + badge(it["provenance"])
                h += f'<li dir="auto"><span{low}>{E(it["text"])}</span>{b}{cite}{self.refs(it.get("refs"))}</li>'
            h += "</ul>"
            for v in s.get("visuals", []):
                if v not in shown:
                    h += self.figure_for(v); shown.add(v)
            for e in s.get("explanations", []):
                h += f'<div class="explain" dir="auto"><h4>{badge(e.get("provenance", "ai"))} {E(e["concept"])}</h4><div>{E(e["explanation"])}</div>'
                if e.get("steps"):
                    h += "<ol>" + "".join(f"<li>{E(x)}</li>" for x in e["steps"]) + "</ol>"
                if e.get("example"):
                    h += f'<div><b>{self.L["example"]}</b> {E(e["example"])}</div>'
                if e.get("implications"):
                    h += f'<div><b>{self.L["why"]}</b> {E(e["implications"])}</div>'
                if e.get("misconceptions"):
                    h += f"<div><b>{self.L['mis']}</b><ul>" + "".join(f"<li>{E(m)}</li>" for m in e["misconceptions"]) + "</ul></div>"
                if e.get("based_on"):
                    h += f'<div class="small" dir="auto">{self.L["builds"]} <span class="ref" dir="ltr">{html.escape(self.ri.labels(e["based_on"]))}</span></div>'
                    self.used_refs.update(e["based_on"])
                h += "</div>"
        return h

    def glossary(self):
        g = (self.lec or {}).get("glossary") or []
        if not g:
            return ""
        ar = any(t.get("arabic") for t in g)
        h = self.part("glossary", "Definitions & terminology")
        h += "<table><thead><tr><th>Term</th><th>Definition</th>" + ("<th>Arabic</th>" if ar else "") + "<th>Source</th></tr></thead><tbody>"
        for t in g:
            h += (f'<tr><td dir="auto"><b>{E(t["term"])}</b></td><td dir="auto">{E(t["definition"])} {badge(t["provenance"])}</td>'
                  + (f'<td dir="rtl">{E(t.get("arabic"))}</td>' if ar else "") + f'<td>{self.refs(t.get("refs"))}</td></tr>')
        return h + "</tbody></table>"

    def comparisons(self):
        cs = (self.lec or {}).get("comparisons") or []
        if not cs:
            return ""
        h = self.part("comparisons", "Comparison tables")
        for c in cs:
            h += f'<h4 dir="auto">{E(c["title"])} {badge(c["provenance"])}</h4><table><thead><tr>' + "".join(f'<th dir="auto">{E(x)}</th>' for x in c["columns"]) + "</tr></thead><tbody>"
            h += "".join("<tr>" + "".join(f'<td dir="auto">{E(x)}</td>' for x in r) + "</tr>" for r in c["rows"])
            h += f'</tbody></table><div class="small">{self.refs(c.get("refs"))}</div>'
        return h

    def relations(self):
        rs = (self.lec or {}).get("relations") or []
        if not rs:
            return ""
        h = self.part("relations", "Concept relationships")
        by = {}
        for r in rs:
            by.setdefault(r["source"], []).append(r)
        h += "<table><thead><tr><th>Concept</th><th>Relation</th><th>Related concept</th><th>Basis</th></tr></thead><tbody>"
        for src, lst in by.items():
            for k, r in enumerate(lst):
                h += (f'<tr><td dir="auto">{"<b>" + E(src) + "</b>" if k == 0 else ""}</td><td>{E(r["relation"])}</td>'
                      f'<td dir="auto">{E(r["target"])}</td><td>{badge(r["provenance"])}{self.refs(r.get("refs"))}</td></tr>')
        return h + "</tbody></table>"

    def revision(self):
        if not self.lec:
            return ""
        return self.part("revision", "Revision summary") + "<ol>" + "".join(f'<li dir="auto">{E(x)}</li>' for x in self.lec["revision_summary"]) + "</ol>"

    def slides(self):
        if not self.deck["slides"]:
            return ""
        al = self.p.read_json("alignment.json") or {}
        seen = {}
        for l in al.get("visual_slide_links", []):
            v = self.ri.visuals.get(l["visual"])
            if v:
                seen.setdefault(l["slide"], []).append(f"{fmt_t(v['start'])} ({l['confidence']})")
        h = self.part("slides", "Original slides")
        h += '<div class="gallery">'
        for s in self.deck["slides"]:
            ref = f"D{s['n']}"
            when = f" — on screen at {', '.join(seen[ref])}" if ref in seen else ""
            note = self.vnotes.get(ref)
            nd = f'<div class="vnote" dir="auto">{E(note["description"])}</div>' if note else ""
            h += f'<figure><img src="{img_data(s["image"], 1000)}"><figcaption>Slide {s["n"]} · {E(s["source"])} p.{s["page"]}{E(when)}</figcaption>{nd}</figure>'
        return h + "</div>"

    def visuals(self):
        vs = self.vis["visuals"]
        if not vs:
            return ""
        al = self.p.read_json("alignment.json") or {}
        matched = {l["visual"] for l in al.get("visual_slide_links", [])}
        # frames that duplicate an original slide are already shown in "Original slides"
        rest = [v for v in vs if v["id"] not in matched or "slides" not in self.sec]
        hidden = 0
        if self.vnotes:   # once Claude has triaged the frames, print only the important described ones
            keep = [v for v in rest if v["id"] in self.vnotes and self.vnotes[v["id"]].get("important", True)]
            hidden = len(rest) - len(keep)
            rest = keep
        if not rest:
            return ""
        h = self.part("visuals", "Visual materials from the video")
        h += ('<div class="small">Keyframes selected by scene-change detection (duplicates removed; revisits listed as extra time ranges).'
              + (f' {hidden} further keyframes are not printed (minor UI states); all are in frames/keyframes/.' if hidden else '')
              + '</div><div class="gallery">')
        for v in rest:
            note = self.vnotes.get(v["id"])
            if note and not note.get("important", True):
                continue
            occ = ", ".join(f"{fmt_t(a)}–{fmt_t(b)}" for a, b in v["occurrences"])
            inc = f" · builds on {v['incremental_of']}" if v.get("incremental_of") else ""
            nd = f'<div class="vnote" dir="auto"><b dir="ltr">{E(note.get("title") or note["kind"])}</b> — {E(note["description"])}</div>' if note else '<div class="vnote small">Not individually inspected.</div>'
            h += f'<figure><img src="{img_data(v["image"], 1000)}"><figcaption>{v["id"]} · {occ}{inc}</figcaption>{nd}</figure>'
        return h + "</div>"

    def transcript(self):
        if not self.segs:
            return ""
        h = self.part("transcript", "Complete transcript")
        h += '<div class="small">Whitespace-normalized only; the original file is preserved unchanged in the project folder.</div>'
        for s in self.segs:
            t = f" {fmt_t(s['start'])}" if s["start"] is not None else ""
            if s["is_heading"]:
                h += f'<h4 dir="auto">{E(s["text"].lstrip("# "))}</h4>'
            else:
                h += f'<p class="seg" dir="auto"><span class="sid">[{s["id"]}{t}]</span> {E(s["text"])}</p>'
        return h

    def questions(self):
        if not self.qb:
            return ""
        h = self.part("questions", "Assessment")
        for q in self.qb["questions"]:
            h += f'<div class="q" dir="auto"><b>{E(q["id"])}</b> <span class="kind">{E(q["type"])} · {E(q["difficulty"])}</span><div>{E(q["stem"])}</div>'
            if q["type"] == "mcq":
                h += '<ol class="opts">' + "".join(f"<li>{E(o)}</li>" for o in q["options"]) + "</ol>"
            elif q["type"] == "tf":
                h += '<div class="small">True / False</div>'
            h += "</div>"
        return h

    def answers(self):
        if not self.qb:
            return ""
        h = self.part("answers", "Answer key & explanations")
        for q in self.qb["questions"]:
            d = "".join(f"<li><b>{E(k)}</b>: {E(v)}</li>" for k, v in (q.get("distractors") or {}).items())
            h += (f'<div class="a" dir="auto"><b>{E(q["id"])} → {E(q["answer"])}</b> — {E(q["explanation"])}'
                  + (f"<ul>{d}</ul>" if d else "") + f'<div>{self.refs(q["refs"])}</div></div>')
        return h

    def sources(self):
        h = self.part("sources", "Sources & references")
        h += "<table><thead><tr><th>Input</th><th>Type</th><th>Role</th></tr></thead><tbody>"
        h += "".join(f'<tr><td dir="ltr">{E(Path(i["path"]).name)}</td><td>{E(i["kind"])}</td><td>{E(i["role"])}</td></tr>' for i in self.p.inputs())
        h += "</tbody></table>"
        url = self.p.meta("source_url")
        if url:
            h += f'<p>Video URL: <span dir="ltr">{E(url)}</span></p>'
        ext = (self.lec or {}).get("external_sources") or []
        if ext:
            h += "<h4>External sources (research requested by the user)</h4><ol>" + "".join(f"<li>{E(x)}</li>" for x in ext) + "</ol>"
        cited = sorted(r for r in self.used_refs if r.startswith("D") or r.startswith("V"))
        if cited:
            h += "<h4>Visual references cited</h4><p>" + E(" · ".join(self.ri.label(r) for r in cited)) + "</p>"
        h += '<div class="info">Pointer format: S0012 = transcript segment (with @time only when the transcript has real timestamps), Slide N = original deck page, Frame V007 = video keyframe.</div>'
        return h

    def quality_sec(self):
        rep = self.p.read_json("outputs", "quality_report.json")
        if not rep:
            return ""
        h = self.part("quality", "Quality & completeness report")
        h += f'<p><b>Overall:</b> {E(rep["summary"])}</p><table><thead><tr><th>Check</th><th>Result</th></tr></thead><tbody>'
        h += "".join(f'<tr><td>{E(k)}</td><td dir="auto">{E(v)}</td></tr>' for k, v in rep["metrics"].items()) + "</tbody></table>"
        if rep["findings"]:
            h += "<table><thead><tr><th>Severity</th><th>Category</th><th>Finding</th><th>Where</th></tr></thead><tbody>"
            for f in rep["findings"]:
                h += (f'<tr><td class="sev-{f["severity"]}">{E(f["severity"])}</td><td>{E(f["category"])}</td>'
                      f'<td dir="auto">{E(f["detail"])}' + (f'<br><i>{E(f["suggestion"])}</i>' if f.get("suggestion") else "")
                      + f'</td><td><span class="ref">{E(self.ri.labels(f.get("refs")))}</span></td></tr>')
            h += "</tbody></table>"
        return h

    def build(self) -> str:
        order = {"cover": self.cover, "objectives": self.objectives, "notes": self.notes, "glossary": self.glossary,
                 "comparisons": self.comparisons, "relations": self.relations, "revision": self.revision,
                 "slides": self.slides, "visuals": self.visuals, "transcript": self.transcript,
                 "questions": self.questions, "answers": self.answers, "sources": self.sources, "quality": self.quality_sec}
        body = []
        for s in self.sec:
            if s in ("toc",):
                body.append("__TOC__"); continue
            body.append(order[s]())
        toc = ""
        if "toc" in self.sec:
            toc = '<section class="toc"><h2 class="part" style="break-before:auto">Contents</h2><ol>' + "".join(
                f'<li><span><a href="#{k}">{E(t)}</a></span></li>' for k, t in self.toc) + "</ol></section>"
        doc = "\n".join(body).replace("__TOC__", toc)
        title = html.escape((self.lec or {}).get("title") or "Lecture")
        doc = resolve_dirs(doc, self.lang.startswith("ar"))
        d = "rtl" if self.lang.startswith("ar") else "ltr"
        return f'<!DOCTYPE html><html lang="{E(self.lang)}" dir="{d}"><head><meta charset="utf-8"><title>{title}</title><style>{CSS}</style></head><body>{doc}</body></html>'


def find_browser(tools) -> str | None:
    return tools.get("browser")


def render_pdf(html_text: str, out_pdf: Path, browser: str) -> Path:
    """Print with headless Chromium. Snap-packaged browsers cannot read hidden dirs or /tmp,
    so rendering happens in a visible temp folder under the home directory."""
    out_pdf = Path(out_pdf).resolve()
    work = Path(tempfile.mkdtemp(prefix="vu_render_", dir=str(Path.home()))) if "/snap/" in browser or ".snap" in browser \
        else Path(tempfile.mkdtemp(prefix="vu_render_"))
    try:
        src = work / "doc.html"; dst = work / "doc.pdf"
        src.write_text(html_text, encoding="utf-8")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
               "--run-all-compositor-stages-before-draw", "--virtual-time-budget=20000",
               f"--print-to-pdf={dst}", src.as_uri()]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if not dst.exists() or dst.stat().st_size < 1000:
            raise RuntimeError(f"Browser did not produce a PDF:\n{r.stderr[-1500:]}")
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), out_pdf)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out_pdf


def build_pdf(proj, tools, sections=None, name="learning_package") -> dict:
    sections = sections or DEFAULT_SECTIONS
    if "quality" in sections:
        from .quality import write_report
        write_report(proj)          # always reflect the current analysis state
    b = Builder(proj, sections)
    doc = b.build()
    out = proj.path("outputs")
    html_path = out / f"{name}.html"
    html_path.write_text(doc, encoding="utf-8")
    browser = find_browser(tools)
    if not browser:
        return {"html": str(html_path), "pdf": None,
                "note": "No Chrome/Chromium/Edge found: open the HTML and print to PDF, or install a Chromium-based browser."}
    pdf = render_pdf(doc, out / f"{name}.pdf", browser)
    pages = None
    try:
        import pymupdf
        with pymupdf.open(pdf) as d:
            pages = d.page_count
    except Exception:
        pass
    return {"html": str(html_path), "pdf": str(pdf), "pages": pages, "sections": b.sec}
