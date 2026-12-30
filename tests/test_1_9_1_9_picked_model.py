"""1.9.1.9: the mini menu's main is the model on Hermes' own button, and "Use" moves the open chat (``ui_picked_model_1919.mjs``)."""
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_menu_names_the_model_on_hermes_own_button():
    run = subprocess.run([NODE, str(Path(__file__).with_name("ui_picked_model_1919.mjs"))], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
