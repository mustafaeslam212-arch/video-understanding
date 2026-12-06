"""Intelligent keyframe selection.

1. Decode small grayscale thumbnails at a fixed *analysis* interval (piped, not saved).
2. Group consecutive similar thumbnails into stable "visual states" (a slide, a diagram,
   a code screen, a camera shot). Short flickers/transitions are discarded.
3. A state that matches an EARLIER state is recorded as a revisit (no duplicate image).
4. A state that differs only locally from the previous one is flagged as an incremental build
   (e.g. bullets appearing) - both images are kept because the final build matters.
5. One full-resolution keyframe is extracted near the END of each new state (fully built slide).
"""
from __future__ import annotations
import subprocess
from pathlib import Path
import numpy as np

TW, TH = 128, 72


def sample_thumbs(video: str, interval: float, ffmpeg="ffmpeg") -> np.ndarray:
    cmd = [ffmpeg, "-v", "error", "-i", video, "-an", "-sn",
           "-vf", f"fps=1/{interval},scale={TW}:{TH}:flags=area,format=gray",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    n = len(raw) // (TW * TH)
    return np.frombuffer(raw[: n * TW * TH], dtype=np.uint8).reshape(n, TH, TW).astype(np.float32)


def block_diff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Mean |difference| per 8x8 block (16x9 grid at 128x72)."""
    d = np.abs(a - b)
    return d.reshape(TH // 8, 8, TW // 8, 8).mean(axis=(1, 3))


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of 8x8 blocks that clearly changed (0 identical .. 1 everything changed).
    Block-level, so one new bullet line on a slide (~5% of blocks) is detected while
    compression noise / a moving cursor (<1%) is not."""
    return float((block_diff(a, b) > 5.0).mean())


def changed_fraction(a, b) -> float:
    return distance(a, b)


def is_incremental(prev: np.ndarray, cur: np.ndarray) -> bool:
    """True when `cur` keeps everything that was on `prev` and only ADDS content
    (bullet/diagram build-up). Content blocks = blocks that differ from the background tone."""
    hist, edges = np.histogram(prev, bins=32, range=(0, 256))
    bg = (edges[hist.argmax()] + edges[hist.argmax() + 1]) / 2
    pb = np.abs(prev - bg).reshape(TH // 8, 8, TW // 8, 8).mean(axis=(1, 3))
    content = pb > 8
    changed = block_diff(prev, cur) > 5.0
    if content.sum() == 0 or changed.sum() == 0:
        return False
    return (changed & content).sum() / content.sum() < 0.05


def slide_likeness(img: np.ndarray) -> float:
    """Fraction of pixels close to the dominant tone: slides/screens ~0.5-0.9, camera < 0.3."""
    hist, _ = np.histogram(img, bins=32, range=(0, 256))
    return float(hist.max() / hist.sum())


def detect_states(thumbs: np.ndarray, interval: float, p: dict) -> list[dict]:
    T_slide, T_cam = p["new_state_distance"], p["camera_state_distance"]
    T_dup, min_dur = p["duplicate_distance"], p["min_state_duration_s"]
    like = [slide_likeness(t) for t in thumbs]

    def is_new(i, j):
        # slides/screens: sensitive (catch incremental builds); camera footage: tolerant (motion)
        thr = T_slide if (like[i] >= 0.35 and like[j] >= 0.35) else T_cam
        return distance(thumbs[i], thumbs[j]) > thr

    if len(thumbs) == 0:
        return [], []
    raw = []                      # (start_idx, end_idx)
    s = 0
    for i in range(1, len(thumbs)):
        if is_new(i, i - 1) or is_new(i, s):   # sudden change, or slow drift that adds up
            raw.append((s, i - 1)); s = i
    raw.append((s, len(thumbs) - 1))
    # drop transitions shorter than min_dur by merging them into the next state
    states = []
    for a, b in raw:
        dur = (b - a + 1) * interval
        if dur < min_dur and states:
            continue
        states.append([a, b])
    # stitch ends so the timeline is continuous
    for k in range(len(states) - 1):
        states[k][1] = states[k + 1][0] - 1
    states[-1][1] = len(thumbs) - 1

    kept = []                     # representative thumb per unique visual
    out = []
    for k, (a, b) in enumerate(states):
        rep_idx = max(a, b - 1) if b > a else a          # near the end: final build of the slide
        rep = thumbs[rep_idx]
        st = {"state": k + 1, "start": round(a * interval, 2), "end": round((b + 1) * interval, 2),
              "rep_time": round(rep_idx * interval + interval / 2, 2),
              "slide_likeness": round(slide_likeness(rep), 3)}
        # revisit of an earlier visual?
        best, best_d = None, 9.0
        for kv in kept:
            if (st["slide_likeness"] >= 0.35) != (kv["state"]["slide_likeness"] >= 0.35):
                continue
            d = distance(rep, kv["thumb"])
            if d < best_d:
                best, best_d = kv, d
        if best is not None and best_d <= T_dup:
            st["revisit_of"] = best["visual_id"]; st["visual_id"] = best["visual_id"]
            best["occurrences"].append([st["start"], st["end"]])
        else:
            vid = f"V{len(kept) + 1:03d}"
            st["visual_id"] = vid
            if out:
                prev = thumbs[states[k - 1][1]]
                cf = changed_fraction(prev, rep)
                if st["slide_likeness"] >= 0.35 and is_incremental(prev, rep):
                    st["incremental_of"] = out[-1]["visual_id"]
                    st["changed_fraction"] = round(cf, 3)
            kept.append({"visual_id": vid, "thumb": rep, "occurrences": [[st["start"], st["end"]]],
                         "state": st})
        out.append(st)
    return out, kept


def extract_frame(video: str, t: float, out: Path, ffmpeg="ffmpeg", width=1280):
    if out.exists():
        return
    subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
                    "-vf", f"scale='min({width},iw)':-2", "-q:v", "3", str(out)], check=True)


def contact_sheets(visuals: list[dict], out_dir: Path, per_sheet=9, cols=3, cell_w=520) -> list[str]:
    """Grids of labelled keyframes so Claude can scan many visuals in few image reads."""
    from PIL import Image, ImageDraw
    out_dir.mkdir(parents=True, exist_ok=True)
    sheets = []
    for s in range(0, len(visuals), per_sheet):
        group = visuals[s:s + per_sheet]
        cells = []
        for v in group:
            im = Image.open(v["image"]).convert("RGB")
            im.thumbnail((cell_w, cell_w))
            cells.append((v, im))
        ch = max(im.height for _, im in cells) + 30
        rows = (len(cells) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * cell_w, rows * ch), "white")
        d = ImageDraw.Draw(sheet)
        for i, (v, im) in enumerate(cells):
            x, y = (i % cols) * cell_w, (i // cols) * ch
            sheet.paste(im, (x, y + 26))
            d.rectangle([x, y, x + cell_w - 1, y + 24], fill=(30, 30, 30))
            d.text((x + 6, y + 6), f"{v['id']}  {fmt_t(v['start'])}-{fmt_t(v['end'])}", fill="white")
        path = out_dir / f"sheet_{s // per_sheet + 1:02d}.jpg"
        sheet.save(path, quality=82)
        sheets.append(str(path))
    return sheets


def fmt_t(t) -> str:
    if t is None:
        return "--:--"
    t = int(round(t)); h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def thumb_of_image(path: str) -> np.ndarray:
    from PIL import Image
    im = Image.open(path).convert("L").resize((TW, TH), Image.BOX)
    return np.asarray(im, dtype=np.float32)
