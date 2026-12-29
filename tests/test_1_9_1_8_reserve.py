"""1.9.1.8 block C (owner point 401): the "Reserve" mark. A model with it answers when the models without it cannot, or take
more than 5 s; the core's half is test_1_9_1_8_turns.py, here is what Hermes' port stores, hands to the core and shows."""
from __future__ import annotations

import importlib
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

T, _C = G.load_plugin(ROOT / "hermes-kame-api-rotation")
mod = lambda name: importlib.import_module(f"{G.PACKAGE}.{name}")  # noqa: E731
LANES, W, D, C, L, CONTROL, CHAIN = (mod(n) for n in ("lanes", "core.walk", "core.decide", "chats", "listen", "control", "core.fallback_chain"))
MAIN, A, LITE = "gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash", "gemini:gemini-3.5-flash-lite"
ROWS = [{"provider": "gemini", "model": n.split(":")[1]} for n in (A, LITE)]


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(LANES, "_path", lambda: tmp_path / "lanes.json")
    LANES.forget()
    C.CHATS.clear()
    yield tmp_path
    LANES.forget()
    C.CHATS.clear()


def entries(*names, main=MAIN):
    return [W._Entry(n, n + ":global", n, "gemini", "", "g", ["k"], True, True, False, n == main, "x") for n in names]


def turns(out):
    W._in_turns(out)
    return [e.candidate().turn for e in out]


def test_no_mark_no_turn():
    assert turns(entries(MAIN, A, LITE)) == [0, 0, 0]


def test_the_marked_model_waits_for_the_second_turn(home):
    ok, said = LANES.set_reserve(LITE.upper(), True)
    assert ok and said == f"{LITE} is a reserve: it answers when the others cannot, or take more than 5 s"
    assert json.loads((home / "lanes.json").read_text(encoding="utf-8"))["reserve"] == [LITE]
    assert turns(entries(MAIN, A, LITE)) == [0, 0, 1]
    assert LANES.view()["reserve"] == [LITE]
    assert LANES.set_reserve(LITE, False)[0] and turns(entries(MAIN, A, LITE)) == [0, 0, 0]
    assert LANES.set_reserve("no provider", True) == (False, "which model?")


def test_the_model_of_the_chat_is_never_a_reserve():
    LANES.set_reserve(LITE, True)
    assert turns(entries(LITE, MAIN, A, main=LITE)) == [0, 0, 0]


def test_a_marked_model_hermes_came_to_from_an_account_still_is():
    LANES.set_reserve(LITE, True)
    C.CHATS.asked("", "openai-codex", "gpt", "t")
    C.CHATS.refused("", "openai-codex:gpt", "its limit was reached")
    C.CHATS.asked("", "gemini", "gemini-3.5-flash-lite", "t")
    assert turns(entries(LITE, A, main=LITE)) == [1, 0]


def test_all_marked_the_main_has_its_five_seconds():
    LANES.set_reserve(A, True), LANES.set_reserve(LITE, True)
    assert turns(entries(MAIN, A, LITE)) == [0, 1, 1]


def test_an_unreadable_mark_changes_nothing(monkeypatch):
    monkeypatch.setattr(LANES, "reserved", lambda _i: 1 / 0)
    assert turns(entries(MAIN, A)) == [0, 0]


def test_the_menu_names_the_reserve_last():
    clock = [100.0]
    ledger = D.Ledger(lambda: clock[0], lambda: clock[0])
    cands = [D.Candidate(LITE, "g", keys=("k",), main=False, turn=1), D.Candidate(A, "g", keys=("k",), main=False)]
    assert D.next_lead(cands, ledger, None, 100.0) == A
    assert D.next_lead(cands[:1], ledger, None, 100.0) == LITE


def test_the_voice_goes_to_a_marked_model_last(monkeypatch):
    monkeypatch.setattr(L, "_never_switch", lambda: False)
    monkeypatch.setattr(CHAIN, "read", lambda home=None: (LITE, (MAIN, A)))
    monkeypatch.setattr(CHAIN, "entry_source", lambda entry, home=None: None)
    LANES.set_reserve(LITE, True)
    assert [m.split("-", 1)[1] for m, _i in L._candidates("a-chosen", "")] == ["chosen", "4-hydrogen", "3.8-flash", "3.5-flash-lite"]


def test_the_page_sets_it():
    assert CONTROL._lanes("reserve", {"model": LITE, "on": True})[0] and LANES.reserved(LITE + ":global")
    assert not LANES.pinned(LITE) and not LANES.reserved("")


# -- presets --------------------------------------------------------------------------------------------------------------
def saved(monkeypatch, **more):
    monkeypatch.setattr(LANES, "set_main_list", lambda rows, seen=None: (True, "", rows))
    return LANES.save_preset("Mine", {"fallbacks": ROWS, "secondary": {}, **more})


def test_a_preset_brings_its_marks_back_and_leaves_the_others(monkeypatch):
    LANES.set_reserve(LITE, True), LANES.set_reserve("groq:llama", True)
    assert saved(monkeypatch, reserve=[LITE])[0]
    LANES.set_reserve(LITE, False), LANES.set_reserve(A, True)
    assert LANES._view_presets(LANES.load(), ROWS)[0]["modified"]
    assert LANES.apply_preset("Mine")[0]
    assert LANES.load()["reserve"] == [LITE, "groq:llama"]
    assert not LANES._view_presets(LANES.load(), ROWS)[0]["modified"]


def test_a_preset_of_an_older_version_says_nothing_of_marks(monkeypatch):
    LANES.set_reserve(LITE, True)
    saved(monkeypatch)
    assert LANES.apply_preset("Mine")[0] and LANES.load()["reserve"] == [LITE]
    assert not LANES._view_presets(LANES.load(), ROWS)[0]["modified"]
