"""1.9.1.0 defect E (owner point 112): the menu names the model the core would start the next reply on."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_menu_names_the_cores_next_model():
    script = Path(__file__).with_name("ui_next_model_1910.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
