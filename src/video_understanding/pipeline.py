"""Deterministic stages with checkpoints. Each stage: fingerprint -> skip if fresh -> run -> record.

Stages: fetch, probe, transcript, deck, frames, ocr, align, chunks.
AI stages (done by Claude, tracked by file presence + validation): visuals, chunk analyses,
lecture, questions, flashcards, quality.
"""
from __future__ import annotations
import json, shutil, traceback
from pathlib import Path

from .config.settings import load_config
from .storage.db import Project, text_fingerprint
from .adapters import inputs as inp, transcript as tr, slides as sl
from .processing import media, frames as fr, ocr as ocrmod, transcript_qc as qc
from .analysis import align as al, domain as dom

# per-stage code versions: bump one when that stage's code changes (only it + dependents rebuild)
VERSIONS = {"fetch": "1", "probe": "1", "transcript": "3", "deck": "1", "frames": "2", "ocr": "1", "align": "1", "chunks": "3"}
ORDER = ["fetch", "probe", "transcript", "deck", "frames", "ocr", "align", "chunks"]


def log(msg):
    print(f"[vu] {msg}", flush=True)


class Pipeline:
    def __init__(self, proj: Project, force: set[str] | None = None):
        self.p = proj
        self.cfg = load_config()
        self.tools = self.cfg["tools"]
        self.params = self.cfg["params"]
        self.force = force or set()

    # ----- helpers -----
    def shas(self, *kinds):
        return [(i["path"], i["sha"]) for i in self.p.inputs() if i["kind"] in kinds]

    def run_stage(self, name, fp, fn):
        if name not in self.force and self.p.is_fresh(name, fp):
            log(f"{name}: up to date (reused)")
            return "reused"
        self.p.start(name, fp)
        try:
            outs, note = fn()
            self.p.finish(name, outs, note)
            log(f"{name}: done{' - ' + note if note else ''}")
            return "done"
        except Exception as e:
            self.p.fail(name, f"{e}\n{traceback.format_exc(limit=3)}")
            log(f"{name}: FAILED - {e}")
            return "failed"

    def primary_video(self):
        vids = [i for i in self.p.inputs() if i["kind"] in ("video", "audio")]
        return vids[0] if vids else None

    # ----- stages -----
    def s_fetch(self):
        urls = [i for i in self.p.inputs() if i["kind"] == "url"]
        if not urls:
            return "skip"
        def run():
            notes = []
            for u in urls:
                info = inp.fetch_url(u["path"], self.p.path("media", "download"))
                self.p.write_json("media/download/info.json", info, "fetch")
                self.p.add_input(info["video"], "video", "primary")
                self.p.set_meta("source_url", info.get("webpage_url"))
                if info.get("title") and not self.p.meta("title"):
                    self.p.set_meta("title", info["title"])
                for s in info["subtitles"]:
                    self.p.add_input(s["path"], "transcript", "auto_subs" if s["automatic"] else "platform_subs")
                notes.append(f"{info.get('title')!r}, {len(info['subtitles'])} subtitle file(s)")
            return ["media/download/info.json"], "; ".join(notes)
        return self.run_stage("fetch", text_fingerprint([u["path"] for u in urls], VERSIONS["fetch"]), run)

    def s_probe(self):
        v = self.primary_video()
        if not v:
            return "skip"
        def run():
            info = media.probe(v["path"], self.tools.get("ffprobe") or "ffprobe")
            others = [i["path"] for i in self.p.inputs() if i["kind"] in ("video", "audio") and i["path"] != v["path"]]
            info["ignored_additional_media"] = others
            self.p.write_json("media/probe.json", info, "probe")
            return ["media/probe.json"], f"{info['duration']/60:.1f} min, video={info['has_video']}"
        return self.run_stage("probe", text_fingerprint(v["sha"], VERSIONS["probe"]), run)

    def s_transcript(self):
        cands = [i for i in self.p.inputs() if i["kind"] == "transcript"]
        if not cands:
            return "skip"
        user = [c for c in cands if c["role"] == "transcript"]
        chosen = user or [c for c in cands if c["role"] == "platform_subs"][:1] or \
            sorted([c for c in cands if c["role"] == "auto_subs"], key=lambda c: (".en" not in c["path"], c["path"]))[:1]
        dur = (self.p.read_json("media", "probe.json") or {}).get("duration")
        def run():
            all_raw, infos = [], []
            odir = self.p.path("transcript", "original"); odir.mkdir(parents=True, exist_ok=True)
            for c in sorted(chosen, key=lambda c: Path(c["path"]).name):
                shutil.copy2(c["path"], odir / Path(c["path"]).name)   # exact copy, never edited
                raw, info = tr.load_transcript(c["path"])
                info["role"] = c["role"]
                infos.append(info)
                if len(chosen) > 1:  # multi-part transcript: keep a visible part boundary
                    all_raw.append({"start": None, "end": None, "speaker": None, "text": f"# Part: {Path(c['path']).stem}"})
                all_raw.extend(raw)
            has_ts = all(i["has_timestamps"] for i in infos)
            part_relative = len(infos) > 1 and any(i["has_timestamps"] for i in infos)
            if part_relative:
                # each part restarts its own clock: those times are NOT positions in the video.
                # Keep them as source_time (shown as part time), never as the video timeline.
                for r in all_raw:
                    if r["start"] is not None:
                        r["text"] = f"({fr.fmt_t(r['start'])}) " + r["text"]
                    r["start"] = r["end"] = None
                has_ts = False
            segs = qc.normalize(all_raw, self.params["segment_words"])
            val = qc.validate(segs, dur, has_ts)
            val["sources"] = infos
            if part_relative:
                val["findings"].insert(0, {"kind": "part_relative_times", "severity": "info", "refs": [],
                    "detail": "Multi-part transcript: per-part timestamps kept in the text as (mm:ss) but not used as video time."})
            if any(i["role"] == "auto_subs" for i in infos):
                val["findings"].insert(0, {"kind": "auto_captions", "severity": "warning", "refs": [],
                                           "detail": "Using platform AUTO-generated captions (no user transcript given): expect recognition errors, no punctuation."})
            self.p.write_json("transcript/segments.json", segs, "transcript")
            self.p.write_json("transcript/validation.json", val, "transcript")
            (self.p.path("transcript", "normalized.md")).write_text(
                "\n\n".join(f"[{s['id']}{' ' + fr.fmt_t(s['start']) if s['start'] is not None else ''}] {s['text']}" for s in segs),
                encoding="utf-8")
            dguess = dom.detect_domain(" ".join(s["text"] for s in segs[:400]))
            self.p.set_meta("domain_hint", dguess)
            return (["transcript/segments.json", "transcript/validation.json"],
                    f"{len(segs)} segments, {val['words']} words, timestamps={'yes' if has_ts else 'NO (marked unavailable)'}")
        fp = text_fingerprint([(c["path"], c["sha"]) for c in chosen], dur, self.params["segment_words"], VERSIONS["transcript"])
        return self.run_stage("transcript", fp, run)

    def s_deck(self):
        srcs = [i for i in self.p.inputs() if i["kind"] in ("slides", "image")]
        if not srcs:
            return "skip"
        def run():
            deck = sl.build_deck(srcs, self.p.path("deck"), self.tools.get("soffice"))
            self.p.write_json("deck/deck.json", deck, "deck")
            return ["deck/deck.json"], f"{len(deck['slides'])} slides from {len(deck['sources'])} file(s)"
        return self.run_stage("deck", text_fingerprint([(s["path"], s["sha"]) for s in srcs], VERSIONS["deck"]), run)

    def s_frames(self):
        v = self.primary_video()
        probe = self.p.read_json("media", "probe.json") or {}
        if not v or not probe.get("has_video"):
            return "skip"
        keys = ["sample_interval_s", "new_state_distance", "camera_state_distance", "duplicate_distance", "min_state_duration_s"]
        def run():
            ff = self.tools.get("ffmpeg") or "ffmpeg"
            iv = self.params["sample_interval_s"]
            dur = probe.get("duration") or 0
            if dur > 3 * 3600:
                iv = max(iv, 4.0)
            thumbs = fr.sample_thumbs(v["path"], iv, ff)
            states, kept = fr.detect_states(thumbs, iv, self.params)
            visuals = []
            kdir = self.p.path("frames", "keyframes")
            for k in kept:
                st = k["state"]
                out = kdir / f"{k['visual_id']}.jpg"
                fr.extract_frame(v["path"], min(st["rep_time"], max(0, dur - 0.5)), out, ff)
                np_path = self.p.path("frames", "thumbs", f"{k['visual_id']}.npy")
                import numpy as np
                np.save(np_path, k["thumb"])
                visuals.append({"id": k["visual_id"], "image": str(out), "start": st["start"], "end": st["end"],
                                "occurrences": k["occurrences"], "rep_time": st["rep_time"],
                                "slide_likeness": st["slide_likeness"],
                                "kind_hint": "slide/screen" if st["slide_likeness"] >= 0.35 else "camera/mixed",
                                "incremental_of": st.get("incremental_of")})
            sheets = fr.contact_sheets(visuals, self.p.path("frames", "sheets"))
            self.p.write_json("frames/visuals.json", {"interval_s": iv, "states": states, "visuals": visuals,
                                                      "sheets": sheets}, "frames")
            revisits = sum(1 for s in states if s.get("revisit_of"))
            return (["frames/visuals.json"],
                    f"{len(thumbs)} samples -> {len(states)} visual states, {len(visuals)} unique keyframes, "
                    f"{revisits} revisits, {len(sheets)} contact sheets")
        return self.run_stage("frames", text_fingerprint(v["sha"], [self.params[k] for k in keys], VERSIONS["frames"]), run)

    def s_ocr(self):
        tess = self.tools.get("tesseract")
        vis = self.p.read_json("frames", "visuals.json")
        deck = self.p.read_json("deck", "deck.json")
        if not (vis or deck):
            return "skip"
        if not tess:
            self.p.set_meta("ocr_status", "unavailable: tesseract not installed - Claude reads images directly instead")
            log("ocr: skipped (tesseract not installed; visual reading by Claude replaces OCR)")
            return "skip"
        def run():
            langs = ocrmod.tesseract_langs(tess)
            use = "+".join(l for l in ("eng", "ara") if l in langs) or "eng"
            res = {}
            for v in (vis or {}).get("visuals", []):
                res[v["id"]] = ocrmod.ocr_image(v["image"], tess, use)
            for s in (deck or {}).get("slides", []):
                if not s["text"]:   # only image-only slides; text-layer slides are already verified text
                    res[f"D{s['n']}"] = ocrmod.ocr_image(s["image"], tess, use)
            self.p.write_json("ocr/ocr.json", res, "ocr")
            return ["ocr/ocr.json"], f"{len(res)} images OCR'd ({use})"
        fp = text_fingerprint(self.p.stage("frames") and self.p.stage("frames")["fingerprint"],
                              self.p.stage("deck") and self.p.stage("deck")["fingerprint"], VERSIONS["ocr"])
        return self.run_stage("ocr", fp, run)

    def s_align(self):
        segs = self.p.read_json("transcript", "segments.json") or []
        vis = self.p.read_json("frames", "visuals.json") or {"states": [], "visuals": []}
        deck = self.p.read_json("deck", "deck.json") or {"slides": []}
        ocr = self.p.read_json("ocr", "ocr.json") or {}
        if not (segs or vis["visuals"] or deck["slides"]):
            return "skip"
        def run():
            import numpy as np
            out = {"segment_links": [], "visual_slide_links": [], "notes": []}
            timed = [s for s in segs if s["start"] is not None]
            # 1) video keyframes <-> deck slides (image evidence)
            if vis["visuals"] and deck["slides"]:
                vt = {v["id"]: np.load(self.p.path("frames", "thumbs", f"{v['id']}.npy")) for v in vis["visuals"]}
                dt = {s["n"]: fr.thumb_of_image(s["image"]) for s in deck["slides"]}
                vtext = {k: v["text"] for k, v in ocr.items() if k.startswith("V")}
                dtext = {s["n"]: s["text"] for s in deck["slides"]}
                out["visual_slide_links"] = al.match_visuals_to_deck(vt, dt, fr.distance, vtext or None, dtext)
            v2d = {l["visual"]: l["slide"] for l in out["visual_slide_links"]}
            # 2) transcript <-> visuals by time
            if timed and vis["states"]:
                links = al.align_time(timed, vis["states"])
                for l in links:
                    if l["target"] in v2d:
                        l["slide"] = v2d[l["target"]]
                out["segment_links"] += links
                out["notes"].append("Transcript-to-video links use real timestamps (time_overlap).")
            # 3) transcript <-> deck by content (when no timing, or no video to bridge)
            if deck["slides"] and (not timed or not vis["visuals"]):
                targets = {f"D{s['n']}": (s["text"] + " " + s.get("notes", "") + " " +
                                          (ocr.get(f"D{s['n']}", {}).get("text") or "")) for s in deck["slides"]}
                targets = {k: v for k, v in targets.items() if v.strip()}
                links = al.align_content([s for s in segs if not s["is_heading"]], targets, self.params["content_match_min"])
                out["segment_links"] += links
                out["notes"].append("Transcript-to-slide links are CONTENT-BASED (no usable timestamps): "
                                    "treat medium/low confidence links as suggestions.")
                ar = sum(1 for s in segs if s["lang"] == "ar")
                if segs and ar / len(segs) > 0.5:
                    out["notes"].append("Transcript is mostly Arabic while slide text may be English: lexical matching "
                                        "relies on shared English terms; expect fewer matches.")
            elif not timed and vis["visuals"] and not deck["slides"]:
                out["notes"].append("No timestamps and no slide text: transcript cannot be linked to video frames "
                                    "automatically. Claude may link visually inspected frames by content (mark confidence low/medium).")
            # coverage
            seg_ids = {l["segment"] for l in out["segment_links"]}
            out["coverage"] = {"segments_linked": len(seg_ids), "segments_total": len(segs),
                               "slides_matched_to_video": len(set(v2d.values())), "slides_total": len(deck["slides"]),
                               "slides_never_linked": [f"D{s['n']}" for s in deck["slides"]
                                                       if f"D{s['n']}" not in set(v2d.values())
                                                       and f"D{s['n']}" not in {l.get('target') for l in out['segment_links']}
                                                       and f"D{s['n']}" not in {l.get('slide') for l in out['segment_links']}]}
            self.p.write_json("alignment.json", out, "align")
            c = out["coverage"]
            return ["alignment.json"], f"{c['segments_linked']}/{c['segments_total']} segments linked, {c['slides_matched_to_video']}/{c['slides_total']} slides seen in video"
        fp = text_fingerprint([self.p.stage(s) and self.p.stage(s)["fingerprint"] for s in ("transcript", "frames", "deck", "ocr")],
                              self.params["content_match_min"], VERSIONS["align"])
        return self.run_stage("align", fp, run)

    def s_chunks(self):
        segs = self.p.read_json("transcript", "segments.json")
        if not segs:
            return "skip"
        def run():
            chunks = qc.make_chunks(segs, self.params["chunk_words"])
            by = {s["id"]: s for s in segs}
            align = self.p.read_json("alignment.json") or {}
            links = {}
            for l in align.get("segment_links", []):
                links.setdefault(l["segment"], set()).update(x for x in (l.get("target"), l.get("slide")) if x)
            for old in self.p.path("chunks").glob("C*.md"):
                old.unlink()
            for c in chunks:
                md = qc.chunk_markdown(c, by, fr.fmt_t)
                vis = sorted(set().union(*[links.get(s, set()) for s in c["segments"]])) if links else []
                c["linked_visuals"] = vis
                if vis:
                    md += "\n---\nLinked visuals (from alignment.json): " + ", ".join(vis) + "\n"
                (self.p.path("chunks", f"{c['id']}.md")).write_text(md, encoding="utf-8")
            self.p.write_json("chunks/chunks.json", chunks, "chunks")
            return ["chunks/chunks.json"], f"{len(chunks)} chunk(s) of ~{self.params['chunk_words']} words"
        fp = text_fingerprint(self.p.stage("transcript")["fingerprint"],
                              self.p.stage("align") and self.p.stage("align")["fingerprint"],
                              self.params["chunk_words"], VERSIONS["chunks"])
        return self.run_stage("chunks", fp, run)

    def run(self, until: str | None = None):
        changed = self.p.refresh_input_hashes()
        if changed:
            log(f"inputs changed since last run: {changed} -> dependent stages will rebuild")
        results = {}
        for name in ORDER:
            r = getattr(self, f"s_{name}")()
            results[name] = r
            if until and name == until:
                break
        return results


def ai_tasks(proj: Project) -> list[dict]:
    """What Claude still has to do (analysis files missing/invalid), in order."""
    from .analysis.validate import validate_project
    tasks = []
    vis = proj.read_json("frames", "visuals.json")
    deck = proj.read_json("deck", "deck.json")
    if (vis and vis["visuals"]) or (deck and deck["slides"]):
        if not proj.path("analysis", "visuals.json").exists():
            tasks.append({"task": "visuals", "write": "analysis/visuals.json",
                          "read": (vis or {}).get("sheets", [])[:50] + ([s["image"] for s in deck["slides"]] if deck else [])})
    chunks = proj.read_json("chunks", "chunks.json") or []
    for c in chunks:
        if not proj.path("analysis", "chunks", f"{c['id']}.json").exists():
            tasks.append({"task": "chunk", "id": c["id"], "read": f"chunks/{c['id']}.md",
                          "write": f"analysis/chunks/{c['id']}.json"})
    for f, what in [("lecture.json", "merge chunk analyses into the structured lesson"),
                    ("questions.json", "assessment bank"), ("flashcards.json", "flashcards"),
                    ("quality.json", "critical quality audit")]:
        if not proj.path("analysis", f).exists():
            tasks.append({"task": f.split(".")[0], "write": f"analysis/{f}", "what": what})
    rep = validate_project(proj)
    for f, e in rep["files"].items():
        if e.get("status") == "invalid":
            tasks.insert(0, {"task": "fix", "file": f"analysis/{f}", "errors": e["errors"][:10]})
    return tasks
