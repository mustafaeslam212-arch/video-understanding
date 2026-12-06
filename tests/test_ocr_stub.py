"""OCR code path with a fake `tesseract` (the real binary is optional and may be absent)."""
import os, stat, sys
from video_understanding.processing.ocr import ocr_image, tesseract_langs


def test_ocr_tsv_parsing_with_stub(tmp_path):
    if os.name == "nt":
        return
    stub = tmp_path / "tesseract"
    rows = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
            "5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t91.5\tSliding",
            "5\t1\t1\t1\t1\t2\t0\t0\t10\t10\t88.0\tfilament",
            "5\t1\t1\t1\t2\t1\t0\t0\t10\t10\t-1\t",
            "5\t1\t1\t1\t2\t1\t0\t0\t10\t10\t75.0\tActin"]
    stub.write_text("#!/bin/sh\nif [ \"$1\" = \"--list-langs\" ]; then printf 'List of available languages (2):\\neng\\nara\\n'; exit 0; fi\n"
                    "cat <<'X'\n" + "\n".join(rows) + "\nX\n")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    assert tesseract_langs(str(stub)) == {"eng", "ara"}
    r = ocr_image("x.png", str(stub), "eng+ara")
    assert r["text"] == "Sliding filament\nActin" and r["verified"] is False and 80 < r["mean_confidence"] < 90
