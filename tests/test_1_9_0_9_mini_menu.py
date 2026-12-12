"""1.9.0.9 (owner points 94 and 100): Hermes' mini menu in the approved order; the node check holds the cases."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_mini_menu_in_the_approved_order():
    script = Path(__file__).with_name("ui_mini_menu_1909.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
