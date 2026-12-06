from video_understanding.adapters.transcript import load_transcript, parse_plain
from video_understanding.processing import transcript_qc as qc


def test_srt_vtt_json_timed_txt(fx):
    for name, fmt in [("lecture.srt", "srt"), ("lecture.vtt", "vtt"), ("whisper.json", "json"), ("timed_transcript.txt", "txt")]:
        segs, info = load_transcript(fx / name)
        assert info["format"] == fmt, name
        assert info["has_timestamps"], name
        assert len(segs) == 7, name
        assert segs[2]["start"] == 18.0, name
    segs, info = load_transcript(fx / "timed_transcript.txt")
    assert info["has_speakers"] and segs[0]["speaker"].startswith("Dr")


def test_untimed_notebooklm_and_docx_never_invent_timestamps(fx):
    for name in ["notebooklm_transcript.md", "gemini_transcript.docx"]:
        segs, info = load_transcript(fx / name)
        assert not info["has_timestamps"], name
        assert all(s["start"] is None and s["end"] is None for s in segs), name
    segs, _ = load_transcript(fx / "notebooklm_transcript.md")
    # original wording preserved, Arabic included
    assert any("هنفهم" in s["text"] for s in segs)


def test_pdf_transcript(tmp_path):
    import pymupdf
    d = pymupdf.open(); p = d.new_page()
    p.insert_text((50, 80), "The heart has four chambers.")
    p.insert_text((50, 120), "Blood flows from atria to ventricles.")
    d.save(tmp_path / "transcript.pdf")
    segs, info = load_transcript(tmp_path / "transcript.pdf")
    assert info["format"] == "pdf" and "four chambers" in " ".join(s["text"] for s in segs)


def test_ratio_is_not_a_timestamp():
    segs = parse_plain("The ratio is 3:1 here.\n\nAnother 1:2 mention.\n\nNo times at all.")
    assert all(s["start"] is None for s in segs)


def test_validation_repetition_gap_and_cutoff():
    raw = [{"start": 0, "end": 10, "speaker": None, "text": "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron."},
           {"start": 10, "end": 20, "speaker": None, "text": "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron."},
           {"start": 300, "end": 310, "speaker": None, "text": "and then the instructor said that the next step is"}]
    segs = qc.normalize(raw, 120)
    v = qc.validate(segs, duration=900, has_ts=True)
    kinds = {f["kind"] for f in v["findings"]}
    assert {"repeated_passage", "timing_gap", "ends_mid_sentence", "end_missing", "duplicate_segment"} <= kinds


def test_long_untimed_paragraph_is_split_on_sentences():
    text = " ".join(f"Sentence number {i} explains something important." for i in range(80))
    segs = qc.normalize([{"start": None, "end": None, "speaker": None, "text": text}], 60)
    assert len(segs) > 3 and all(s["text"].endswith(".") for s in segs)


def test_youtube_rolling_auto_captions():
    from video_understanding.adapters.transcript import parse_srt_vtt
    vtt = """WEBVTT
Kind: captions

00:00:03.000 --> 00:00:07.000
كريت يور فيرست كوتيشن

00:00:07.000 --> 00:00:07.010
كريت يور فيرست كوتيشن

00:00:07.010 --> 00:00:11.000
كريت يور فيرست كوتيشن
يلا بينا نعمل &gt;&gt; [أصوات شخير]

00:00:11.000 --> 00:00:14.000
يلا بينا نعمل &gt;&gt; [أصوات شخير]
أول كوتيشن
"""
    segs = parse_srt_vtt(vtt)
    text = " ".join(s["text"] for s in segs)
    assert text == "كريت يور فيرست كوتيشن يلا بينا نعمل أول كوتيشن"
    assert segs[0]["start"] == 3.0
