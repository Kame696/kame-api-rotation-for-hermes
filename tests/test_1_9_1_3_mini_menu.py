"""1.9.1.3 (owner points 134-138): Hermes' mini menu and the names it saves.

The node check holds the menu's cases; the Python side holds what the backend writes: a list row never keeps KAME's
routing suffix ``:global`` (Google answers 404 to ``gemini-3.5-flash-lite:global``), a 404 of such a name tells how to
fix it, and the live line lists every model asked now, only the winner once one answered."""
from __future__ import annotations

import shutil
import subprocess
import types
from pathlib import Path

import pytest

from tests import test_1_9_0_7_aux_buckets as B

R = B.R


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_mini_menu_1913():
    script = Path(__file__).with_name("ui_mini_menu_1913.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def _import(sub):
    import importlib

    return importlib.import_module(f"{R.PACKAGE}.{sub}")


def test_a_saved_row_drops_the_routing_suffix():
    lanes = _import("lanes")
    assert lanes.clean_row("gemini/gemini-3.5-flash-lite:global") == {"provider": "gemini", "model": "gemini-3.5-flash-lite"}
    assert lanes.clean_row({"provider": "gemini", "model": "gemini-3.5-flash-lite:GLOBAL"})["model"] == "gemini-3.5-flash-lite"
    # a model's own colon tag is its name: kept
    assert lanes.clean_row("ollama/llama3:8b")["model"] == "llama3:8b"
    assert lanes.clean_row("openrouter/some-model:free")["model"] == "some-model:free"
    assert lanes.clean_row("gemini/:global") is None
    assert [r["model"] for r in lanes.clean_list(["gemini/m:global", "gemini/m"])] == ["m"]


def test_a_404_of_a_routed_name_says_how_to_fix_it():
    mm = _import("core.model_missing")
    found = mm.detect(404, "models/gemini-3.5-flash-lite:global is not found for API version v1beta, "
                           "or is not supported for generateContent.")
    assert found == {"written": "gemini-3.5-flash-lite:global", "suggestion": "gemini-3.5-flash-lite"}
    line = mm.line({"written": found["written"], "provider": "gemini", "suggestion": found["suggestion"]})
    assert "remove ':global'" in line and "'gemini-3.5-flash-lite'" in line
    # the old cases read as before
    assert mm.detect(404, "Model 'gemini-3.7.3.6' not found. Did you mean 'gemini-3.7-flash'?") == \
        {"written": "gemini-3.7.3.6", "suggestion": "gemini-3.7-flash"}
    assert mm.detect(503, "models/x:global is not found") is None


def test_the_live_line_lists_every_model_asked_and_only_the_winner_after(monkeypatch):
    walk = _import("core.walk")
    lead = types.SimpleNamespace(entry="gemini:main", ident="gemini:main:global")
    side = types.SimpleNamespace(entry="gemini:fb", ident="gemini:fb:global")
    published = []
    fake_t = types.SimpleNamespace(_publish=lambda binding, activity: published.append(activity))
    monkeypatch.setattr(walk, "_t", lambda: fake_t)
    me = types.SimpleNamespace(
        cs=types.SimpleNamespace(legs=[types.SimpleNamespace(entry="gemini:main"), types.SimpleNamespace(entry="gemini:fb")]),
        entries={"gemini:main": lead, "gemini:fb": side},
        call=types.SimpleNamespace(attach_response=lambda r: None),
        home_ident="gemini:main:global", t=object(), won=None, _last_entry=None,
        _activity={"kind": "beside", "identity": "gemini:fb:global", "asking": ["gemini:main:global", "gemini:fb:global"]},
    )
    assert walk.Walk._asking(me, side) == ["gemini:main:global", "gemini:fb:global"]
    me.cs.legs = []
    assert walk.Walk._asking(me, side) == ["gemini:fb:global"]
    walk.Walk._win(me, lead, None)
    assert published and published[-1]["asking"] == ["gemini:main:global"]
    assert published[-1]["identity"] == "gemini:fb:global", "the live sentence itself is unchanged"
    # nothing published yet: the win publishes nothing and never raises
    published.clear()
    me._activity = None
    walk.Walk._win(me, side, None)
    assert published == []
    me.cs = None
    assert walk.Walk._asking(me, side) == []
