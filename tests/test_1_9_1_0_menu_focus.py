"""1.9.1.0 (owner point 112): the composer chip's menu keeps the focus, so Hermes' focus-follows-mouse cannot close it."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_menu_takes_the_focus_when_it_opens():
    script = Path(__file__).with_name("ui_menu_focus_1910.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
