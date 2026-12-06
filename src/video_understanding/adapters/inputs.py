"""Classify inputs (file, folder, URL) and fetch accessible online videos with yt-dlp.

Never bypasses auth/DRM/paywalls: no cookies, no credentials, no extractor workarounds.
"""
from __future__ import annotations
import re
from pathlib import Path

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpg", ".mpeg", ".wmv"}
AUDIO = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac"}
TRANSCRIPT = {".srt", ".vtt", ".txt", ".md", ".json"}
SLIDES = {".pdf", ".pptx", ".ppt", ".odp", ".key"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
DOC = {".docx", ".doc", ".odt", ".rtf"}

TRANSCRIPT_NAME_HINT = re.compile(r"transcri|subtit|caption|notebooklm|gemini|\.srt$|\.vtt$|تفريغ", re.I)


def is_url(s: str) -> bool:
    return bool(re.match(r"^https?://", s.strip()))


def classify_file(p: Path) -> tuple[str, str]:
    """Return (kind, role). kind in video/audio/transcript/slides/image/document/unknown."""
    ext = p.suffix.lower()
    name = p.name
    if ext in VIDEO:
        return "video", "primary"
    if ext in AUDIO:
        return "audio", "primary"
    if ext in IMAGE:
        return "image", "visual"
    if ext in {".srt", ".vtt"}:
        return "transcript", "transcript"
    if ext in {".txt", ".md", ".json"}:
        return "transcript", "transcript"
    if ext in DOC:
        # DOCX may be a transcript (NotebookLM export) or supplementary notes
        return ("transcript", "transcript") if TRANSCRIPT_NAME_HINT.search(name) else ("document", "supplement")
    if ext == ".pdf":
        # PDF may be slides or a transcript export; decide by name, then by page geometry
        if TRANSCRIPT_NAME_HINT.search(name):
            return "transcript", "transcript"
        return ("slides", "slides") if _pdf_is_landscape(p) else ("document", "supplement")
    if ext in SLIDES:
        return "slides", "slides"
    return "unknown", "ignored"


def _pdf_is_landscape(p: Path) -> bool:
    try:
        import pymupdf
        with pymupdf.open(p) as d:
            if d.page_count == 0:
                return False
            r = d[0].rect
            return r.width > r.height
    except Exception:
        return False


def expand_inputs(items: list[str]) -> list[tuple[str, str, str]]:
    """-> list of (path_or_url, kind, role). Folders are scanned (non-recursive + one level)."""
    out = []
    for it in items:
        if is_url(it):
            out.append((it, "url", "primary"))
            continue
        p = Path(it).expanduser().resolve()
        if p.is_dir():
            files = sorted([f for f in p.iterdir() if f.is_file()] +
                           [f for sub in p.iterdir() if sub.is_dir() and not sub.name.startswith(".")
                            for f in sub.iterdir() if f.is_file()])
            for f in files:
                k, r = classify_file(f)
                if k != "unknown":
                    out.append((str(f), k, r))
        elif p.exists():
            k, r = classify_file(p)
            out.append((str(p), k, r))
        else:
            raise FileNotFoundError(it)
    return out


def fetch_url(url: str, dest: Path, want_subs: bool = True) -> dict:
    """Download a publicly accessible video (<=720p to save space) + available subtitles."""
    import yt_dlp
    dest.mkdir(parents=True, exist_ok=True)
    base = {"outtmpl": str(dest / "%(id)s.%(ext)s"), "noplaylist": True, "quiet": True,
            "no_warnings": True, "noprogress": True}   # no cookies / credentials, ever
    vopts = {**base, "format": "bv*[height<=720]+ba/b[height<=720]/b", "merge_output_format": "mp4"}
    with yt_dlp.YoutubeDL(vopts) as ydl:
        info = ydl.extract_info(url, download=True)
        video = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
        if not video.exists():
            cands = [c for c in sorted(dest.glob(f"{info['id']}.*")) if c.suffix.lower() in VIDEO]
            video = cands[0] if cands else video
    sub_error = None
    if want_subs:   # subtitles are a bonus: failure (e.g. HTTP 429) must not lose the video
        manual_l = list((info.get("subtitles") or {}).keys())
        auto_l = list((info.get("automatic_captions") or {}).keys())
        orig = [l for l in auto_l if l.endswith("-orig")]
        langs = [l for l in ("ar", "en") if l in manual_l] or orig[:1] or [l for l in ("ar", "en") if l in auto_l][:1]
        if langs:
            sopts = {**base, "skip_download": True, "writesubtitles": True, "writeautomaticsub": True,
                     "subtitlesformat": "vtt", "subtitleslangs": langs}
            try:
                with yt_dlp.YoutubeDL(sopts) as ydl:
                    ydl.extract_info(url, download=True)
            except Exception as e:
                sub_error = str(e)[:300]
    subs = sorted(dest.glob(f"{info['id']}*.vtt"))
    auto = set((info.get("automatic_captions") or {}).keys())
    manual = set((info.get("subtitles") or {}).keys())
    return {
        "video": str(video), "title": info.get("title"), "uploader": info.get("uploader"),
        "duration": info.get("duration"), "webpage_url": info.get("webpage_url"),
        "subtitle_error": sub_error,
        "subtitles": [{"path": str(s), "lang": s.suffixes[-2].lstrip(".") if len(s.suffixes) > 1 else "?",
                       "automatic": (s.suffixes[-2].lstrip(".") if len(s.suffixes) > 1 else "") not in manual
                       and bool(auto)} for s in subs],
    }
