"""ffprobe metadata + optional audio extraction."""
from __future__ import annotations
import json, subprocess
from pathlib import Path


def probe(path: str, ffprobe: str = "ffprobe") -> dict:
    r = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"
              and s.get("disposition", {}).get("attached_pic") != 1), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = None
    if v and v.get("avg_frame_rate", "0/0") != "0/0":
        n, dd = v["avg_frame_rate"].split("/")
        fps = round(int(n) / int(dd), 3) if int(dd) else None
    return {
        "path": path, "duration": float(d.get("format", {}).get("duration") or 0),
        "size_bytes": int(d.get("format", {}).get("size") or 0),
        "has_video": v is not None, "has_audio": a is not None,
        "width": v.get("width") if v else None, "height": v.get("height") if v else None,
        "fps": fps, "video_codec": v.get("codec_name") if v else None,
        "audio_codec": a.get("codec_name") if a else None,
        "title": (d.get("format", {}).get("tags") or {}).get("title"),
    }


def extract_audio(video: str, out: Path, ffmpeg: str = "ffmpeg") -> Path:
    """16 kHz mono WAV - only needed for the optional local transcription fallback."""
    if not out.exists():
        subprocess.run([ffmpeg, "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", str(out)],
                       check=True)
    return out
