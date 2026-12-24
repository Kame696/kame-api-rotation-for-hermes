"""1.9.1.6: the first line of the Overview names a model as the rest of the page does, without ``:global``."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_first_line_shows_the_models_own_name():
    done = subprocess.run(["node", str(HERE / "ui_now_line_1916.mjs")], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
