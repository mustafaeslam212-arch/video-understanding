"""Opt-in: VU_NET=1 pytest tests/test_network.py  (downloads a short public-domain video)."""
import os
import pytest

pytestmark = pytest.mark.skipif(os.environ.get("VU_NET") != "1", reason="network test is opt-in (VU_NET=1)")


def test_youtube_fetch(tmp_path):
    from video_understanding.adapters.inputs import fetch_url
    url = os.environ.get("VU_TEST_URL", "https://www.youtube.com/watch?v=jNQXAC9IVRw")  # "Me at the zoo", 19 s
    info = fetch_url(url, tmp_path)
    assert os.path.exists(info["video"]) and info["duration"]
