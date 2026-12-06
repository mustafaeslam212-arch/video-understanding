import json, shutil
import pytest
from conftest import new_project
from video_understanding.pipeline import Pipeline, ai_tasks

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@needs_ffmpeg
def test_video_slides_transcript_end_to_end_and_resume(fx, tmp_path):
    p = new_project(tmp_path, [fx / "lecture.mp4", fx / "lecture.srt", fx / "slides.pdf"])
    r = Pipeline(p).run()
    assert r["probe"] == r["transcript"] == r["frames"] == r["align"] == r["chunks"] == "done"
    vis = p.read_json("frames", "visuals.json")
    states = vis["states"]
    assert len(states) == 6                                   # every slide change incl. incremental build
    assert len(vis["visuals"]) == 5                           # the revisit is not a new image
    assert states[4].get("revisit_of") == "V001"
    assert states[2].get("incremental_of") == "V002"
    assert all(p.path("frames", "keyframes", f"{v['id']}.jpg").exists() for v in vis["visuals"])
    al = p.read_json("alignment.json")
    v2d = {l["visual"]: l["slide"] for l in al["visual_slide_links"]}
    assert v2d["V001"] == "D1" and v2d["V004"] == "D3" and v2d["V005"] == "D4"
    seg_vis = {l["segment"]: l["target"] for l in al["segment_links"] if l["method"] == "time_overlap"}
    assert seg_vis["S0005"] == "V004"                         # EC-coupling speech <-> EC-coupling slide
    # resume: nothing recomputed
    r2 = Pipeline(p).run()
    assert set(r2.values()) <= {"reused", "skip"}
    # AI tasks are listed for Claude
    tasks = {t["task"] for t in ai_tasks(p)}
    assert {"visuals", "chunk", "lecture", "questions"} <= tasks


def test_untimed_transcript_content_alignment(fx, tmp_path):
    p = new_project(tmp_path, [fx / "notebooklm_transcript.md", fx / "slides.pdf"])
    Pipeline(p).run()
    segs = p.read_json("transcript", "segments.json")
    assert all(s["start"] is None for s in segs)
    links = {l["segment"]: l for l in p.read_json("alignment.json")["segment_links"]}
    assert all(l["method"] == "content_match" for l in links.values())
    assert links["S0004"]["target"] == "D2" and links["S0008"]["target"] == "D4"
    arabic = [s["id"] for s in segs if "هنفهم" in s["text"]]
    assert arabic and not any(a in links for a in arabic)    # weak matches are not forced
    val = p.read_json("transcript", "validation.json")
    assert any(f["kind"] == "no_timestamps" for f in val["findings"])


def test_changed_input_triggers_rebuild(fx, tmp_path):
    src = tmp_path / "t.srt"
    shutil.copy(fx / "lecture.srt", src)
    p = new_project(tmp_path, [src], name="chg")
    Pipeline(p).run()
    assert Pipeline(p).run()["transcript"] == "reused"
    src.write_text(src.read_text() + "\n8\n00:01:30,000 --> 00:01:35,000\nOne more sentence.\n", encoding="utf-8")
    assert Pipeline(p).run()["transcript"] == "done"
    assert len(p.read_json("transcript", "segments.json")) == 8


def test_multi_part_transcripts_keep_part_times_out_of_video_timeline(fx, tmp_path):
    a, b = tmp_path / "part1_transcript.srt", tmp_path / "part2_transcript.srt"
    shutil.copy(fx / "lecture.srt", a); shutil.copy(fx / "lecture.srt", b)
    p = new_project(tmp_path, [a, b], name="parts")
    Pipeline(p).run()
    segs = p.read_json("transcript", "segments.json")
    assert all(s["start"] is None for s in segs)
    assert any(s["is_heading"] and "part2" in s["text"] for s in segs)


def test_missing_soffice_gives_clear_error(tmp_path):
    from video_understanding.adapters.slides import convert_to_pdf
    f = tmp_path / "deck.pptx"; f.write_bytes(b"PK")
    with pytest.raises(RuntimeError, match="LibreOffice"):
        convert_to_pdf(f, None, tmp_path)


def test_domain_hint():
    from video_understanding.analysis.domain import detect_domain
    assert detect_domain("def function returns a variable; the class method loops over the array; python code compile debug " * 3)["guess"] == "programming"
    assert detect_domain("the patient muscle nerve joint pain therapy diagnosis treatment " * 3)["guess"] == "medical"
    assert detect_domain("hello world")["guess"] == "general"


@pytest.mark.skipif(not __import__("video_understanding.config.settings", fromlist=["x"]).detect_tools()["soffice"],
                    reason="LibreOffice not installed")
def test_pptx_deck_with_speaker_notes(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    for i, (t, n) in enumerate([("Inheritance", "Explain is-a"), ("Polymorphism", "Same call, different behaviour")]):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = t
        s.placeholders[1].text = f"Bullet {i}"
        s.notes_slide.notes_text_frame.text = n
    prs.save(tmp_path / "oop.pptx")
    p = new_project(tmp_path, [tmp_path / "oop.pptx"], name="pp")
    Pipeline(p).run()
    deck = p.read_json("deck", "deck.json")
    assert len(deck["slides"]) == 2
    assert "Polymorphism" in deck["slides"][1]["text"] and deck["slides"][1]["notes"].startswith("Same call")
