"""1.9.1.0 defect C (owner point 112): a hidden Desktop window still reads, so the plugin-off notice is not false."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_a_hidden_window_still_tells_the_backend_it_is_on():
    script = Path(__file__).with_name("ui_hidden_read_1910.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
