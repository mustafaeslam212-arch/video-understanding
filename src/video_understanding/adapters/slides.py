"""Original presentation sources -> deck/ (one PNG per slide at original visual form + text).

PDF: rendered with PyMuPDF (text layer extracted = verified source text, not OCR).
PPTX/PPT/ODP/KEY: converted to PDF with LibreOffice (if available), speaker notes read via python-pptx.
Images: copied as single-slide entries.
"""
from __future__ import annotations
import shutil, subprocess, tempfile
from pathlib import Path


def render_pdf(pdf: Path, out_dir: Path, prefix: str, dpi: int = 110) -> list[dict]:
    import pymupdf
    out_dir.mkdir(parents=True, exist_ok=True)
    slides = []
    with pymupdf.open(pdf) as d:
        for i, page in enumerate(d, 1):
            img = out_dir / f"{prefix}_p{i:03d}.png"
            if not img.exists():
                page.get_pixmap(dpi=dpi).save(img)
            text = page.get_text("text").strip()
            slides.append({"page": i, "image": str(img), "text": text,
                           "text_source": "pdf_text_layer" if text else "none (image-only page: OCR or visual reading needed)",
                           "images_on_page": len(page.get_images())})
    return slides


def pptx_notes(pptx: Path) -> dict[int, str]:
    try:
        from pptx import Presentation
        prs = Presentation(str(pptx))
        notes = {}
        for i, s in enumerate(prs.slides, 1):
            if s.has_notes_slide:
                t = s.notes_slide.notes_text_frame.text.strip()
                if t:
                    notes[i] = t
        return notes
    except Exception:
        return {}


def convert_to_pdf(src: Path, soffice: str | None, out_dir: Path) -> Path:
    if not soffice:
        raise RuntimeError(f"Cannot render {src.name}: LibreOffice (soffice) not found. "
                           "Export the presentation to PDF and add the PDF instead.")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / (src.stem + ".pdf")
    if target.exists():
        return target
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([soffice, f"-env:UserInstallation=file://{profile}", "--headless",
                        "--convert-to", "pdf", "--outdir", str(out_dir), str(src)],
                       check=True, capture_output=True, timeout=600)
    if not target.exists():
        raise RuntimeError(f"LibreOffice produced no PDF for {src.name}")
    return target


def build_deck(sources: list[dict], deck_dir: Path, soffice: str | None) -> dict:
    """sources: [{"path","kind"}] with kind slides|image. -> deck dict with global slide numbers."""
    deck = {"sources": [], "slides": []}
    n = 0
    for si, src in enumerate(sources, 1):
        p = Path(src["path"])
        prefix = f"d{si}"
        if src["kind"] == "image":
            dst = deck_dir / f"{prefix}_{p.name}"
            if not dst.exists():
                shutil.copy2(p, dst)
            n += 1
            deck["slides"].append({"n": n, "source": p.name, "page": 1, "image": str(dst), "text": "",
                                   "text_source": "none (image: OCR or visual reading needed)", "notes": ""})
            deck["sources"].append({"file": str(p), "pages": 1, "kind": "image"})
            continue
        notes = {}
        pdf = p
        if p.suffix.lower() != ".pdf":
            notes = pptx_notes(p) if p.suffix.lower() == ".pptx" else {}
            pdf = convert_to_pdf(p, soffice, deck_dir / "converted")
        pages = render_pdf(pdf, deck_dir, prefix)
        for pg in pages:
            n += 1
            deck["slides"].append({"n": n, "source": p.name, **pg, "notes": notes.get(pg["page"], "")})
        deck["sources"].append({"file": str(p), "pages": len(pages), "kind": "slides"})
    return deck
