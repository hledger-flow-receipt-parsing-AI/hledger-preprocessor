"""One freshly built story site for the site tests."""

import subprocess
import sys
from pathlib import Path

import pytest

DAG_DIR = Path(__file__).resolve().parent.parent.parent / "user_stories" / "dag"


@pytest.fixture(scope="session")
def built_site(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("site")
    subprocess.run(
        [
            sys.executable,
            "generate_site.py",
            "--output",
            str(out),
            # reference videos by URL instead of copying them (faster)
            "--media-base-url",
            "https://media.invalid",
        ],
        cwd=DAG_DIR,
        check=True,
        capture_output=True,
    )
    return out
