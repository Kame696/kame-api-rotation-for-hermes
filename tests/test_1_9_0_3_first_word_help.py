"""1.9.0.3 (C9) - the help of "Wait for the first token" says what the code does (backlog L2).

1.9.0.7: the promise is unchanged (the help's numbers are the code's constants); the constants moved. Automatic no
longer drops a silent key at ``transport._AUTO_SILENCE_S`` (deleted, PLAN L7: a paid request is never cut while no
request has won); the shared core races a second request after ``COLD_LEG_S`` / ``COLD_LEG_REASONING_S`` and ends a
silent one only past ``LEG_CEILING_MIN_S``. So the test reads those constants instead of the deleted table.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "kame_fwh_pkg"


def _load():
    if PACKAGE not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            PACKAGE, ROOT / "hermes-kame-api-rotation" / "__init__.py",
            submodule_search_locations=[str(ROOT / "hermes-kame-api-rotation")])
        module = importlib.util.module_from_spec(spec)
        sys.modules[PACKAGE] = module
        spec.loader.exec_module(module)
    return (__import__(PACKAGE + ".settings", fromlist=["x"]),
            __import__(PACKAGE + ".core.decide", fromlist=["x"]))


def test_help_numbers_are_the_constants_of_the_code():
    settings, decide = _load()
    help_text = settings.META[settings.FIRST_TOKEN_WAIT][1]
    assert f"after {decide.COLD_LEG_S:.0f} s for a model not measured yet" in help_text
    assert f"{decide.COLD_LEG_REASONING_S:.0f} s for thinking models" in help_text
    assert f"after {decide.LEG_CEILING_MIN_S:.0f} s at least" in help_text
    assert "never cuts a silent request on a timer" in help_text


def test_the_help_no_longer_promises_the_old_drop():
    settings, _decide = _load()
    help_text = settings.META[settings.FIRST_TOKEN_WAIT][1]
    for old in ("30 s at least", "120 s for thinking models", "2,000 tokens", "drops it and asks the next",
                "20 s at least", "60 s for thinking"):
        assert old not in help_text, old
