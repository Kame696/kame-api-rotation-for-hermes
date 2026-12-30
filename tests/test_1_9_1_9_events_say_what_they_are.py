"""1.9.1.9: an Event names a model as the rest of the page does, and calls only a rest a rest.

Seen in the owner's Hermes, 2026-12-30 11:12, with an Anthropic account picked in the chat and at its limit:
"gemini-helium:global was busy a moment ago - asked again beside gemini-4-hydrogen:global", and "rested 1s" on the
account's refusal, where 0.8 s is how long the refusal took. An answer's own time read "rested" as well.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import h1905

HERE = Path(__file__).resolve().parent


@pytest.fixture()
def events():
    module = h1905.sub("core.events")
    module.EVENTS.clear()
    yield module
    module.EVENTS.clear()


def test_the_sentence_has_the_models_own_name(events):
    transport = h1905.sub("transport")
    call = SimpleNamespace(channel="main", identity="gemini:gemini-4-hydrogen:global")
    transport._emit(call, "switch", identity="gemini:gemini-helium:global", key="key:abc123",
                    reason="gemini-helium:global was busy a moment ago - asked again beside gemini-4-hydrogen:global; "
                           "the first to answer is shown")
    row = events.EVENTS.recent(1)[0]
    assert row["reason"] == ("gemini-helium was busy a moment ago - asked again beside gemini-4-hydrogen; "
                             "the first to answer is shown")
    assert row["identity"] == "gemini:gemini-helium:global"          # the pool is still the pool


def test_a_models_own_tag_stays(events):
    transport = h1905.sub("transport")
    transport._emit(SimpleNamespace(channel="main", identity="ollama:llama3:8b"), "switch", identity="ollama:llama3:8b",
                    reason="llama3:8b could not answer - model-a:free is answering")
    assert events.EVENTS.recent(1)[0]["reason"] == "llama3:8b could not answer - model-a:free is answering"


@pytest.mark.parametrize("kind, said", [("answered", "in "), ("recovery", "after "), ("surfaced", "after "), ("wait", "for "),
                                        ("handover", "back in "), ("rotation", "rested "), ("quarantine", "rested ")])
def test_the_terminal_calls_only_a_rest_a_rest(events, kind, said):
    menu = h1905.sub("menu")
    events.EVENTS.add(kind, identity="anthropic:claude-sonnet-5-6", reason="x", seconds=8.0)
    text = menu.MenuCommand.events(SimpleNamespace(_alive=lambda: ""), 1)
    assert said in text.splitlines()[-1]
    assert ("rested" in text) == (said == "rested ")


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_page_calls_only_a_rest_a_rest():
    done = subprocess.run(["node", str(HERE / "ui_event_time_1919.mjs")], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_page_and_the_terminal_use_the_same_words(events):
    page = (HERE.parent / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")
    line = next(x for x in page.splitlines() if x.startswith("const TIME_WORDS = {"))
    said = dict(part.strip().split(": ") for part in line[line.index("{") + 1:line.index("}")].split(","))
    assert {kind: word.strip("'") for kind, word in said.items()} == events.TIME_WORDS
