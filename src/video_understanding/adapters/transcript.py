"""Transcript adapters: SRT, VTT, TXT/MD (NotebookLM/Gemini exports, timed or not), JSON
(whisper-like / generic), DOCX, PDF.  Output: list of raw segments
  {"start": float|None, "end": float|None, "speaker": str|None, "text": str}
Original wording is kept exactly; only line-ending/whitespace normalization happens later.
Timestamps are NEVER invented: if the source has none, start/end stay None.
"""
from __future__ import annotations
import json, re
from pathlib import Path

TS = r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?"
CUE_RE = re.compile(TS + r"\s*-->\s*" + TS)
# a line that starts with a timestamp, e.g. "[00:12:31]", "(12:31)", "12:31 -", "00:12:31.5 Speaker:"
LEAD_TS_RE = re.compile(r"^\s*[\[(]?\s*" + TS + r"\s*[\])]?\s*(?:[-–—:|]\s*)?")
SPEAKER_RE = re.compile(r"^\s*(\*\*)?([A-Z][\w .'-]{0,30}|Speaker\s*\d+|المتحدث\s*\d*|الدكتور[ة]?|Dr\.?\s*\w+)(\*\*)?\s*:\s+")


def _secs(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + (int((ms or "0").ljust(3, "0")) / 1000)


NOISE_RE = re.compile(r"\[(?:music|applause|laughter|noise|موسيقى|تصفيق|أصوات[^\]]*)\]|^>>\s*|\s>>\s", re.I)


def parse_srt_vtt(text: str) -> list[dict]:
    """SRT/VTT. Handles YouTube auto-captions, whose cues 'roll' (each cue repeats the previous
    line, plus 10 ms filler cues): repeated lines are emitted once, entities unescaped,
    non-speech tags ([music], >> speaker-change marks) removed."""
    import html as _html
    cues, cur = [], None
    for line in text.splitlines():
        m = CUE_RE.search(line)
        if m:
            if cur:
                cues.append(cur)
            g = m.groups()
            cur = {"start": _secs(*g[:4]), "end": _secs(*g[4:]), "lines": []}
            continue
        st = line.strip()
        if cur is None or not st or st.isdigit() or st.startswith(("WEBVTT", "NOTE", "Kind:", "Language:")):
            continue
        st = _html.unescape(re.sub(r"<[^>]+>", "", st))
        st = NOISE_RE.sub(" ", st).strip()
        if st:
            cur["lines"].append(st)
    if cur:
        cues.append(cur)
    out, recent = [], []
    for c in cues:
        new = [l for l in c["lines"] if l not in recent]
        for l in c["lines"]:
            if l in recent:
                continue
            recent.append(l)
        recent = recent[-3:]
        if not new:
            if out:
                out[-1]["end"] = max(out[-1]["end"], c["end"])
            continue
        out.append({"start": c["start"], "end": c["end"], "speaker": None, "text": " ".join(new)})
    return out


def parse_plain(text: str) -> list[dict]:
    """TXT/MD. Detects per-line/paragraph leading timestamps; otherwise one segment per paragraph."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    timed_lines = sum(1 for l in lines if l.strip() and LEAD_TS_RE.match(l) and _looks_ts(l))
    nonempty = sum(1 for l in lines if l.strip())
    segs = []
    if nonempty and timed_lines >= max(3, 0.2 * nonempty):
        cur = None
        for l in lines:
            m = LEAD_TS_RE.match(l) if l.strip() else None
            if m and _looks_ts(l):
                if cur and cur["text"].strip():
                    segs.append(cur)
                rest = l[m.end():]
                sp, rest = _speaker(rest)
                cur = {"start": _secs(*m.groups()[:4]), "end": None, "speaker": sp, "text": rest.strip()}
            elif l.strip():
                if cur is None:
                    cur = {"start": None, "end": None, "speaker": None, "text": ""}
                cur["text"] = (cur["text"] + "\n" + l.strip()).strip()
        if cur and cur["text"].strip():
            segs.append(cur)
        for a, b in zip(segs, segs[1:]):  # end = next start (derived, not invented)
            if a["start"] is not None and b["start"] is not None and b["start"] >= a["start"]:
                a["end"] = b["start"]
        return segs
    # untimed: paragraphs (blank-line separated); markdown headings kept as their own segment
    para = []
    def flush():
        if para:
            t = "\n".join(para).strip()
            sp, t2 = _speaker(t)
            segs.append({"start": None, "end": None, "speaker": sp, "text": t2.strip()})
            para.clear()
    for l in lines:
        if not l.strip():
            flush(); continue
        if l.lstrip().startswith("#"):
            flush(); para.append(l.strip()); flush(); continue
        para.append(l.rstrip())
    flush()
    return [s for s in segs if s["text"]]


def _looks_ts(line: str) -> bool:
    # avoid treating "3:1 ratio" or "1:2" as timestamps: require mm:ss with 2-digit seconds
    m = LEAD_TS_RE.match(line)
    return bool(m and m.group(3) and len(m.group(3)) == 2)


def _speaker(t: str):
    m = SPEAKER_RE.match(t)
    if m:
        return m.group(2).strip(), t[m.end():]
    return None, t


def parse_json(text: str) -> list[dict]:
    data = json.loads(text)
    if isinstance(data, dict):
        for k in ("segments", "transcript", "results", "items", "cues"):
            if isinstance(data.get(k), list):
                data = data[k]; break
        else:
            if "text" in data:
                return parse_plain(data["text"])
    if not isinstance(data, list):
        raise ValueError("Unrecognized JSON transcript structure")
    segs = []
    for d in data:
        if isinstance(d, str):
            segs.append({"start": None, "end": None, "speaker": None, "text": d}); continue
        txt = d.get("text") or d.get("content") or d.get("transcript") or ""
        st = d.get("start", d.get("start_time", d.get("startTime")))
        en = d.get("end", d.get("end_time", d.get("endTime")))
        segs.append({"start": _num(st), "end": _num(en),
                     "speaker": d.get("speaker") or d.get("speaker_label"), "text": str(txt).strip()})
    return [s for s in segs if s["text"]]


def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.fullmatch(TS, str(v).strip())
    if m:
        return _secs(*m.groups())
    try:
        return float(str(v).rstrip("s"))
    except ValueError:
        return None


def read_docx_text(p: Path) -> str:
    import docx
    return "\n\n".join(par.text for par in docx.Document(str(p)).paragraphs)


def read_pdf_text(p: Path) -> str:
    import pymupdf
    with pymupdf.open(p) as d:
        return "\n\n".join(page.get_text("text") for page in d)


def load_transcript(path: str | Path) -> tuple[list[dict], dict]:
    """-> (segments, info). info has format + whether timestamps/speakers exist."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in {".srt", ".vtt"}:
        fmt, segs = ext[1:], parse_srt_vtt(p.read_text(encoding="utf-8-sig", errors="replace"))
    elif ext == ".json":
        fmt, segs = "json", parse_json(p.read_text(encoding="utf-8-sig"))
    elif ext == ".docx":
        fmt, segs = "docx", parse_plain(read_docx_text(p))
    elif ext == ".pdf":
        fmt, segs = "pdf", parse_plain(read_pdf_text(p))
    else:
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        fmt = "srt" if CUE_RE.search(raw[:2000]) else ("md" if ext == ".md" else "txt")
        segs = parse_srt_vtt(raw) if fmt == "srt" else parse_plain(raw)
    timed = sum(1 for s in segs if s["start"] is not None)
    info = {
        "format": fmt, "source": str(p), "segments": len(segs),
        "has_timestamps": timed > 0 and timed >= 0.5 * len(segs),
        "timed_fraction": round(timed / len(segs), 3) if segs else 0,
        "has_speakers": any(s["speaker"] for s in segs),
        "likely_notebooklm": bool(re.search(r"notebooklm|gemini|transcript", p.name, re.I)),
    }
    return segs, info
