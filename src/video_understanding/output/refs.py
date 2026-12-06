"""Turn refs into human-readable source pointers. Timestamps come ONLY from processed data."""
from __future__ import annotations
from ..processing.frames import fmt_t


class RefIndex:
    def __init__(self, proj):
        self.segs = {s["id"]: s for s in (proj.read_json("transcript", "segments.json") or [])}
        deck = proj.read_json("deck", "deck.json") or {"slides": []}
        self.slides = {f"D{s['n']}": s for s in deck["slides"]}
        vis = proj.read_json("frames", "visuals.json") or {"visuals": []}
        self.visuals = {v["id"]: v for v in vis["visuals"]}
        lec = proj.read_json("analysis", "lecture.json") or {}
        self.ext = lec.get("external_sources", [])
        al = proj.read_json("alignment.json") or {}
        self.v2d = {l["visual"]: l for l in al.get("visual_slide_links", [])}

    def label(self, r: str) -> str:
        if r.startswith("ext:"):
            i = int(r[4:]) - 1
            return f"[ext {r[4:]}]" + (f" {self.ext[i][:60]}" if 0 <= i < len(self.ext) else "")
        if r.startswith("S"):
            a, _, b = r.partition("-")
            sa, sb = self.segs.get(a), self.segs.get(b) if b else None
            t = ""
            if sa and sa["start"] is not None:
                t = fmt_t(sa["start"])
                if sb and sb["start"] is not None:
                    t += "–" + fmt_t(sb["end"] or sb["start"])
            return r + (f" @{t}" if t else "")
        if r.startswith("D"):
            s = self.slides.get(r)
            return f"Slide {r[1:]}" + (f" ({s['source']} p.{s['page']})" if s else "")
        if r.startswith("V"):
            v = self.visuals.get(r)
            return f"Frame {r}" + (f" @{fmt_t(v['start'])}" if v else "")
        if r.startswith("C"):
            return f"Chunk {r}"
        return r

    def labels(self, refs) -> str:
        return " · ".join(self.label(r) for r in refs or [])

    def time_of(self, r):
        s = self.segs.get(r.split("-")[0]) if r.startswith("S") else None
        return s["start"] if s else None
