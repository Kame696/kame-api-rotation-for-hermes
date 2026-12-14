"""1.9.1.1 (owner points 119, 121): Last replies and the Overview rings in the mini menu; the node check holds the cases."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_mini_menu_shows_last_replies_and_live_rings():
    script = Path(__file__).with_name("ui_mini_menu_1911.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
