"""Optional OCR via the system `tesseract` binary. Output is always labelled as OCR
(unverified), separate from PDF text layers (verified source text)."""
from __future__ import annotations
import subprocess
from pathlib import Path


def tesseract_langs(tess: str) -> set[str]:
    r = subprocess.run([tess, "--list-langs"], capture_output=True, text=True)
    return {l.strip() for l in r.stdout.splitlines()[1:] if l.strip()}


def ocr_image(img: str, tess: str, langs: str = "eng") -> dict:
    r = subprocess.run([tess, img, "stdout", "-l", langs, "--psm", "3", "tsv"],
                       capture_output=True, text=True, timeout=120)
    words, confs, lines = [], [], {}
    for row in r.stdout.splitlines()[1:]:
        c = row.split("\t")
        if len(c) == 12 and c[11].strip():
            try:
                conf = float(c[10])
            except ValueError:
                continue
            if conf < 0:
                continue
            key = (int(c[2]), int(c[3]), int(c[4]))
            lines.setdefault(key, []).append(c[11])
            confs.append(conf)
    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    return {"text": text, "mean_confidence": round(sum(confs) / len(confs), 1) if confs else None,
            "engine": "tesseract", "langs": langs, "verified": False}
