"""Generate a small synthetic lecture: 4-slide PDF, a 90 s video showing the slides
(with an incremental build and a revisit), and transcripts in several formats."""
import json, subprocess, sys
from pathlib import Path

SLIDES = [
    ("Skeletal Muscle Contraction", ["Learning objectives", "Sliding filament theory", "Role of calcium and ATP"]),
    ("Sliding Filament Theory", ["Actin (thin) slides over myosin (thick)", "Sarcomere shortens; filaments do not"]),
    ("Sliding Filament Theory", ["Actin (thin) slides over myosin (thick)", "Sarcomere shortens; filaments do not",
                                 "H-zone and I-band narrow; A-band constant"]),
    ("Excitation-Contraction Coupling", ["Action potential -> T-tubules", "Ca2+ released from sarcoplasmic reticulum",
                                          "Ca2+ binds troponin -> tropomyosin moves"]),
    ("Cross-Bridge Cycle", ["Myosin head binds actin", "Power stroke releases ADP + Pi", "ATP detaches myosin"]),
]
# (slide index, start, end) - slide 2 is an incremental build of slide 1; slide 0 is revisited
TIMELINE = [(0, 0, 18), (1, 18, 30), (2, 30, 45), (3, 45, 62), (0, 62, 70), (4, 70, 90)]

SEGMENTS = [
    (0, 9, "Today we study skeletal muscle contraction. By the end you should explain the sliding filament theory and the role of calcium and ATP."),
    (9, 18, "يعني النهارده هنفهم إزاي العضلة بتنقبض، وده أساسي جدا في الـ rehabilitation."),
    (18, 30, "According to the sliding filament theory, the thin actin filaments slide over the thick myosin filaments."),
    (30, 45, "The sarcomere shortens but the filaments themselves do not change length. The H-zone and I-band narrow while the A-band stays constant."),
    (45, 62, "Excitation-contraction coupling starts when the action potential travels down the T-tubules and calcium is released from the sarcoplasmic reticulum. Calcium binds troponin and tropomyosin moves away from the binding sites."),
    (62, 70, "Let us go back to the objectives for a moment: we have covered the theory and now calcium."),
    (70, 90, "In the cross-bridge cycle the myosin head binds actin, the power stroke releases ADP and phosphate, and a new ATP detaches myosin. Without ATP the muscle stays rigid, which is rigor mortis."),
]


def make_pdf(path: Path, slides=SLIDES):
    import pymupdf
    doc = pymupdf.open()
    for title, bullets in slides:
        page = doc.new_page(width=960, height=540)
        page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
        page.draw_rect(pymupdf.Rect(0, 0, 960, 90), color=None, fill=(0.05, 0.43, 0.42))
        page.insert_text((40, 60), title, fontsize=34, color=(1, 1, 1))
        for i, b in enumerate(bullets):
            page.insert_text((60, 160 + i * 60), "- " + b, fontsize=24, color=(0.1, 0.1, 0.1))
        page.draw_circle((860, 440), 60, color=(0.7, 0.47, 0.12), width=4)
    doc.save(path)


def make_video(pdf: Path, out: Path, work: Path):
    import pymupdf
    work.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(pdf) as d:
        for i, p in enumerate(d):
            p.get_pixmap(dpi=96).save(work / f"s{i}.png")
    lst = work / "list.txt"
    with open(lst, "w") as f:
        for idx, a, b in TIMELINE:
            f.write(f"file '{(work / f's{idx}.png').as_posix()}'\nduration {b - a}\n")
        f.write(f"file '{(work / f's{TIMELINE[-1][0]}.png').as_posix()}'\n")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=90",
                    "-vf", "fps=10,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
                    "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", str(out)], check=True)


def t(s):
    return f"00:{s // 60:02d}:{s % 60:02d}"


def make_transcripts(d: Path):
    with open(d / "lecture.srt", "w", encoding="utf-8") as f:
        for i, (a, b, txt) in enumerate(SEGMENTS, 1):
            f.write(f"{i}\n{t(a)},000 --> {t(b)},000\n{txt}\n\n")
    with open(d / "lecture.vtt", "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for a, b, txt in SEGMENTS:
            f.write(f"{t(a)}.000 --> {t(b)}.000\n{txt}\n\n")
    # NotebookLM-style untimed export (paragraphs, a heading, an unclear mark)
    (d / "notebooklm_transcript.md").write_text(
        "# Lecture transcript\n\n" + "\n\n".join(s[2] for s in SEGMENTS[:4]) +
        "\n\n[غير واضح] " + SEGMENTS[4][2] + "\n\n" + "\n\n".join(s[2] for s in SEGMENTS[5:]) + "\n", encoding="utf-8")
    # timed plain text with bracketed timestamps + speakers
    (d / "timed_transcript.txt").write_text(
        "\n".join(f"[{t(a)}] Dr. Sara: {txt}" for a, b, txt in SEGMENTS) + "\n", encoding="utf-8")
    (d / "whisper.json").write_text(json.dumps({"segments": [{"start": a, "end": b, "text": x} for a, b, x in SEGMENTS]},
                                               ensure_ascii=False), encoding="utf-8")
    import docx
    doc = docx.Document()
    for _, _, x in SEGMENTS:
        doc.add_paragraph(x)
    doc.save(d / "gemini_transcript.docx")


def build(d: Path, video=True):
    d.mkdir(parents=True, exist_ok=True)
    deck = [SLIDES[0], SLIDES[2], SLIDES[3], SLIDES[4]]   # the real deck has the fully built slide only
    make_pdf(d / "slides.pdf", deck)
    make_pdf(d / "_video_frames.pdf", SLIDES)
    make_transcripts(d)
    if video:
        make_video(d / "_video_frames.pdf", d / "lecture.mp4", d / "_work")
    return d


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "generated")
