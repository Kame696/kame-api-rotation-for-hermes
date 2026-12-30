"""1.9.0.7: the Hermes-side request on Kame696/kame-api-rotation-for-hermes#3 (catalog).

1. ``voice.py`` imported ``tools.tts_tool_providers.DEFAULT_GEMINI_TTS_MODEL``, internal to Hermes (moved to
   ``speech.synthesis.providers``, importable through v0.26 only). KAME uses a constant of its own for the default
   speech model; no file of the package imports either module.
2. ``plugin.yaml`` bounds the Hermes versions it was checked on: ``requires_hermes: ">=0.21.6,<0.27.0"`` (the lower
   bound kept from the catalog entry); the catalog entry draft says the same."""
from __future__ import annotations

import ast
import importlib
import re
import sys
import types
from pathlib import Path

from tests import test_1_8_2_5_stream_race as R

PACKAGE = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
ENTRY = Path(__file__).resolve().parents[1] / "deliverables" / "1.9.0.7" / "catalog-entry.yaml"
voice = importlib.import_module(f"{R.PACKAGE}.voice")
INTERNAL_SPEECH = ("tools.tts_tool_providers", "speech.synthesis.providers", "speech.synthesis")


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            yield node.module


def test_no_file_imports_hermes_internal_speech_modules():
    found = [(p.relative_to(PACKAGE).as_posix(), m) for p in sorted(PACKAGE.rglob("*.py"))
             if "__pycache__" not in p.parts for m in _imports(p)
             if any(m == bad or m.startswith(bad + ".") for bad in INTERNAL_SPEECH)]
    assert found == [], found


def test_the_default_transcription_model_is_kames_own():
    # the same rule for listening: listen.py read its default from Hermes' private agent.auxiliary_client table
    assert "agent.auxiliary_client" not in (PACKAGE / "listen.py").read_text(encoding="utf-8").replace(
        "``agent.auxiliary_client.", "")
    listen = importlib.import_module(f"{R.PACKAGE}.listen")
    assert listen._default_model() == listen.FALLBACK_MODEL == "gemini-3.5-flash-lite"      # 1.9.1.8: measured, 2.6 s against 16 s and refusals


def test_the_default_speech_model_is_kames_own(monkeypatch):
    fake = types.ModuleType("tools.tts_tool_providers")
    fake.DEFAULT_GEMINI_TTS_MODEL = "a-host-value-kame-must-not-read"
    monkeypatch.setitem(sys.modules, "tools.tts_tool_providers", fake)
    assert voice._default_model() == voice.DEFAULT_MODEL == "gemini-3.8-flash-lite-tts"      # 1.9.1.8: measured, 3.4 s against 22 to 40 s


def _requires(text):
    match = re.search(r'^requires_hermes:\s*"([^"]+)"\s*$', text, re.M)
    return match.group(1) if match else ""


def test_the_manifest_bounds_the_hermes_versions():
    # 1.9.0.9: the request it answers, an upper bound at all, is unchanged; the bound is the next major. <0.27.0 made
    # Hermes 1.0.0 skip the plugin silently for two days (owner, 2026-12-11: "updates must not destroy my plugin")
    spec = _requires((PACKAGE / "plugin.yaml").read_text(encoding="utf-8"))
    assert spec == ">=0.21.6,<2.0.0", spec


def test_the_catalog_entry_says_the_same_bounds():
    if not ENTRY.is_file():                      # the catalog draft is a build note, not in the public repository
        import pytest
        pytest.skip("catalog entry draft not shipped")
    assert _requires(ENTRY.read_text(encoding="utf-8")) == ">=0.21.6,<0.27.0"
