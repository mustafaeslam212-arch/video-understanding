"""Transcript normalization (non-destructive), segmentation, validation and chunking.

- transcript/original.<ext>   exact copy of the imported file (never edited)
- transcript/segments.json    normalized segments with stable IDs S0001.. (whitespace-only changes)
- transcript/validation.json  completeness / repetition / timing / language findings
- chunks/C01.md ...           analysis chunks for Claude, segment IDs inline
"""
from __future__ import annotations
import re
from collections import Counter

AR = re.compile(r"[؀-ۿ]")
LAT = re.compile(r"[A-Za-z]")
UNCLEAR = re.compile(r"\[(?:غير واضح|inaudible|unclear|crosstalk|\?+)[^\]]*\]|\(\?\)|\?\?\?", re.I)
SENT_END = re.compile(r"(?<=[.!?؟。])\s+|\n+")


def norm_ws(t: str) -> str:
    t = t.replace(" ", " ").replace("​", "")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def lang_of(t: str) -> str:
    a, l = len(AR.findall(t)), len(LAT.findall(t))
    if a + l == 0:
        return "other"
    r = a / (a + l)
    return "ar" if r > 0.8 else "en" if r < 0.2 else "mixed"


def split_long(seg: dict, target: int) -> list[dict]:
    words = seg["text"].split()
    if seg["start"] is not None or len(words) <= target * 1.6:
        return [seg]
    sents = [s for s in SENT_END.split(seg["text"]) if s.strip()]
    out, cur = [], []
    for s in sents:
        cur.append(s.strip())
        if sum(len(x.split()) for x in cur) >= target:
            out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return [{**seg, "text": t} for t in out]


def merge_short_timed(raw: list[dict], min_words=12, max_cue=10, max_gap=4.0) -> list[dict]:
    """Caption cues are often 3-6 words. Merge consecutive timed cues (same speaker, small gap)
    into readable units; the merged unit keeps the FIRST cue's start and the LAST cue's end."""
    out = []
    for r in raw:
        if (out and r["start"] is not None and out[-1]["start"] is not None
                and len(out[-1]["text"].split()) < min_words and len(r["text"].split()) < max_cue
                and r.get("speaker") == out[-1].get("speaker")
                and (r["start"] - (out[-1]["end"] or out[-1]["start"])) <= max_gap
                and not out[-1]["text"].lstrip().startswith("#")):
            out[-1] = {**out[-1], "text": out[-1]["text"] + " " + r["text"], "end": r["end"] or r["start"]}
        else:
            out.append(dict(r))
    return out


def normalize(raw: list[dict], target_words: int) -> list[dict]:
    segs = []
    raw = merge_short_timed(raw)
    for r in raw:
        r = {**r, "text": norm_ws(r["text"])}
        if r["text"]:
            segs.extend(split_long(r, target_words))
    out = []
    for i, s in enumerate(segs, 1):
        out.append({"id": f"S{i:04d}", "start": s["start"], "end": s["end"], "speaker": s.get("speaker"),
                    "text": s["text"], "words": len(s["text"].split()), "lang": lang_of(s["text"]),
                    "is_heading": s["text"].lstrip().startswith("#"),
                    "unclear_marks": len(UNCLEAR.findall(s["text"]))})
    return out


def validate(segs: list[dict], duration: float | None, has_ts: bool) -> dict:
    words = sum(s["words"] for s in segs)
    findings = []
    def add(kind, detail, refs=None, severity="info"):
        findings.append({"kind": kind, "detail": detail, "refs": refs or [], "severity": severity})

    if not segs:
        add("empty", "Transcript contains no text.", severity="error")
        return {"words": 0, "findings": findings, "complete_estimate": "unknown"}
    # completeness vs media duration (speech is usually 90-170 wpm; < 50 suggests missing parts or summary)
    complete = "unknown (no media duration)"
    if duration:
        wpm = words / (duration / 60)
        complete = f"{wpm:.0f} words/min over {duration/60:.1f} min"
        if wpm < 50:
            add("possibly_incomplete", f"Only {wpm:.0f} words/min of media - the transcript may be partial or summarized.", severity="warning")
    if has_ts:
        times = [s["start"] for s in segs if s["start"] is not None]
        for a, b in zip([s for s in segs if s["start"] is not None], [s for s in segs if s["start"] is not None][1:]):
            if b["start"] < a["start"] - 1:
                add("timestamp_order", f"Timestamp goes backwards ({a['start']:.0f}s -> {b['start']:.0f}s).", [b["id"]], "warning")
            elif b["start"] - a["start"] > 120:
                add("timing_gap", f"{b['start'] - a['start']:.0f}s between consecutive segments - possible missing section.", [a["id"], b["id"]], "warning")
        if duration and times:
            if times[-1] > duration + 5:
                add("timestamp_beyond_media", f"Last timestamp {times[-1]:.0f}s exceeds media duration {duration:.0f}s (wrong file or offset?).", severity="warning")
            elif duration - times[-1] > 180:
                add("end_missing", f"Transcript ends {duration - times[-1]:.0f}s before the media ends.", severity="warning")
            if times[0] > 180:
                add("start_missing", f"First timestamp is {times[0]:.0f}s - the beginning may be missing.", severity="warning")
    else:
        add("no_timestamps", "Transcript has no timestamps. Timing is marked unavailable; alignment will be content-based.")
    # repeated passages (NotebookLM/STT loops)
    grams = Counter()
    where = {}
    for s in segs:
        w = s["text"].split()
        for i in range(0, max(0, len(w) - 12), 6):
            g = " ".join(w[i:i + 12])
            grams[g] += 1
            where.setdefault(g, []).append(s["id"])
    reps = [(g, c) for g, c in grams.items() if c >= 2]
    if reps:
        for g, c in sorted(reps, key=lambda x: -x[1])[:10]:
            add("repeated_passage", f"Passage repeated {c}x: “{g[:80]}…”", sorted(set(where[g]))[:6], "warning")
    # exact duplicate segments
    seen = {}
    for s in segs:
        k = s["text"].lower()
        if len(k) > 40 and k in seen:
            add("duplicate_segment", "Segment duplicates an earlier one.", [seen[k], s["id"]], "warning")
        seen.setdefault(k, s["id"])
    # unclear markers
    unc = [s["id"] for s in segs if s["unclear_marks"]]
    if unc:
        add("unclear_marks", f"{sum(s['unclear_marks'] for s in segs)} unclear/inaudible markers in the source transcript.", unc[:30])
    # incomplete ending
    last = segs[-1]["text"].rstrip()
    if last and not re.search(r"[.!?؟\]\)\"'…]$", last) and len(last.split()) > 3:
        add("ends_mid_sentence", "Transcript ends without sentence-final punctuation (may be cut off).", [segs[-1]["id"]], "warning")
    # language profile / switches
    langs = Counter(s["lang"] for s in segs)
    switches = sum(1 for a, b in zip(segs, segs[1:]) if {a["lang"], b["lang"]} == {"ar", "en"})
    return {"words": words, "segments": len(segs), "has_timestamps": has_ts, "complete_estimate": complete,
            "language_profile": dict(langs), "language_switches": switches, "findings": findings}


def make_chunks(segs: list[dict], chunk_words: int) -> list[dict]:
    """Chunks break at headings/segment boundaries, never mid-segment; sizes are balanced
    (2436 words -> 2 x ~1220, not 2200 + 236)."""
    import math
    total = sum(s["words"] for s in segs)
    if total > chunk_words:
        chunk_words = math.ceil(total / math.ceil(total / chunk_words))
    chunks, cur, n = [], [], 0
    for s in segs:
        if cur and (n + s["words"] > chunk_words or (s["is_heading"] and n > chunk_words * 0.6)):
            chunks.append(cur); cur, n = [], 0
        cur.append(s); n += s["words"]
    if cur:
        if chunks and sum(s["words"] for s in cur) < 0.25 * chunk_words:
            chunks[-1].extend(cur)          # no tiny tail chunk
        else:
            chunks.append(cur)
    out = []
    for i, c in enumerate(chunks, 1):
        out.append({"id": f"C{i:02d}", "segments": [s["id"] for s in c], "first": c[0]["id"], "last": c[-1]["id"],
                    "start": c[0]["start"], "end": c[-1]["end"] or c[-1]["start"], "words": sum(s["words"] for s in c)})
    return out


def chunk_markdown(chunk: dict, segs_by_id: dict, fmt_t) -> str:
    lines = [f"# Chunk {chunk['id']}  ({chunk['first']}–{chunk['last']}, {chunk['words']} words)", ""]
    for sid in chunk["segments"]:
        s = segs_by_id[sid]
        ts = f" {fmt_t(s['start'])}" if s["start"] is not None else ""
        sp = f" {s['speaker']}:" if s.get("speaker") else ""
        lines.append(f"[{sid}{ts}]{sp} {s['text']}")
        lines.append("")
    return "\n".join(lines)
