import shutil, sys
from pathlib import Path
import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "src"))
sys.path.insert(0, str(SKILL / "tests" / "fixtures"))

import make_fixtures  # noqa: E402


@pytest.fixture(scope="session")
def fx(tmp_path_factory):
    return make_fixtures.build(tmp_path_factory.mktemp("fx"), video=bool(shutil.which("ffmpeg")))


@pytest.fixture(scope="session")
def demo_analysis():
    return SKILL / "examples" / "demo_analysis"


def new_project(root, inputs, name="p"):
    from video_understanding.cli import main
    main(["init", *map(str, inputs), "--output", str(root), "--name", name])
    from video_understanding.storage.db import Project
    return Project(Path(root) / name)
