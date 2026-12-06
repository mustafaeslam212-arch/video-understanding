import json, shutil
import pytest
from conftest import new_project
from video_understanding.pipeline import Pipeline
from video_understanding.analysis.validate import validate_project
from video_understanding.config.settings import detect_tools

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def analysed(fx, tmp_path, demo_analysis):
    inputs = [fx / "lecture.srt", fx / "slides.pdf"] + ([fx / "lecture.mp4"] if (fx / "lecture.mp4").exists() else [])
    p = new_project(tmp_path, inputs, name="a")
    Pipeline(p).run()
    shutil.copytree(demo_analysis, p.path("analysis"), dirs_exist_ok=True)
    return p


@needs_ffmpeg
def test_demo_analysis_is_valid(analysed):
    rep = validate_project(analysed)
    assert rep["valid"], rep


@needs_ffmpeg
def test_fabricated_refs_and_bad_contracts_are_rejected(analysed):
    lec = analysed.read_json("analysis", "lecture.json")
    lec["sections"][0]["items"][0]["refs"] = ["S9999"]                        # nonexistent segment
    lec["sections"][1]["items"].append({"text": "x", "provenance": "instructor", "refs": []})  # claim w/o source
    lec["sections"][2]["items"].append({"text": "y", "provenance": "external", "refs": []})    # external w/o citation
    analysed.write_json("analysis/lecture.json", lec)
    q = analysed.read_json("analysis", "questions.json")
    q["questions"][0]["answer"] = "F"
    analysed.write_json("analysis/questions.json", q)
    rep = validate_project(analysed)
    assert not rep["valid"]
    errs = json.dumps(rep)
    assert "no refs" in errs and "citation" in errs and "not in ABCD" in errs
    lec["sections"][1]["items"].pop(); lec["sections"][2]["items"].pop()
    analysed.write_json("analysis/lecture.json", lec)
    assert "S9999 does not exist" in json.dumps(validate_project(analysed))


@needs_ffmpeg
def test_build_all_outputs_and_quality(analysed):
    from video_understanding.cli import main
    main(["build", str(analysed.root), "--formats", "md,quiz,json"])
    out = analysed.path("outputs")
    for f in ["lecture_notes.md", "study_guide.md", "question_bank.md", "flashcards.csv", "transcript.md",
              "quiz.html", "quality_report.md", "data/analysis__lecture.json"]:
        assert (out / f).exists(), f
    assert "AI explanation" in (out / "lecture_notes.md").read_text()
    quiz = (out / "quiz.html").read_text()
    assert "Which band keeps" in quiz and "http" not in quiz.split("<script>")[1]   # offline, no external calls
    rep = json.loads((out / "quality_report.json").read_text())
    assert "Transcript coverage" in rep["metrics"]
    assert any(f["category"] == "coverage" for f in rep["findings"])             # D1 never referenced


@needs_ffmpeg
@pytest.mark.skipif(not detect_tools()["browser"], reason="no Chromium-based browser")
@pytest.mark.parametrize("lang", ["en", "ar"])
def test_pdf_rendering_english_arabic_mixed(analysed, lang):  # default sections exclude transcript
    import pymupdf
    from video_understanding.output.pdf import build_pdf
    lec = analysed.read_json("analysis", "lecture.json")
    lec["language"] = lang
    lec["sections"][0]["summary"] = "الانقباض بيحصل لأن الـ filaments بتنزلق على بعض."
    analysed.write_json("analysis/lecture.json", lec)
    res = build_pdf(analysed, detect_tools(), name=f"pkg_{lang}")
    assert res["pdf"] and res["pages"] >= 8
    with pymupdf.open(res["pdf"]) as d:
        text = "".join(pg.get_text() for pg in d)
        imgs = sum(len(pg.get_images()) for pg in d)
    assert "filaments" in text and "بتنزلق" in text                            # Arabic extracted in logical order
    assert "Answer key" in text and "Quality" in text
    assert imgs >= 4                                                           # original slides embedded


@needs_ffmpeg
@pytest.mark.skipif(not detect_tools()["browser"], reason="no Chromium-based browser")
def test_pdf_section_selection(analysed):
    from video_understanding.output.pdf import build_pdf
    res = build_pdf(analysed, detect_tools(), sections=["cover", "notes", "questions"], name="sel")
    assert res["sections"] == ["cover", "notes", "questions"]
    import pymupdf
    with pymupdf.open(res["pdf"]) as d:
        text = "".join(pg.get_text() for pg in d)
    assert "Assessment" in text and "Complete transcript" not in text and "Answer key" not in text


def test_no_api_key_usage():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1] / "src"
    code = "".join(p.read_text() for p in src.rglob("*.py"))
    assert "import anthropic" not in code and "openai" not in code
