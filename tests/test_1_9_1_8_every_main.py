"""1.9.1.8 block G, Hermes: every kind of main against every function (REJECTED W37: every proof used the owner's own setup, a
main with keys and a list of six, so an account and a picked model stayed wrong for eleven versions).

One row per kind of chat: who may answer and in which turn, what heads the menu, what the events say, what the agent is told.
With the real Hermes and fake providers: ``research/1.9.1.8/proto/real_hermes.py``. Agent Zero: ``tests/test_v1_9_1_8_every_main.py``."""
from __future__ import annotations

import time

import pytest

from test_1_9_1_8_chats import C, CHAIN, CODEX, E, LIST, MAIN, PICK, S, V, _setup, ask, events, mod, names  # noqa: F401

LANES, W, A = mod("lanes"), mod("core.walk"), mod("core.awareness")
KINDS = {                # the chat runs on ..., is it an account
    "settings' main": (MAIN, False), "a model picked in the chat": (PICK, False), "a model of the list": (LIST, False),
    "an account": (CODEX, True), "a local model": ("ollama:qwen3:8b", True),
}


@pytest.fixture(autouse=True)
def lanes(monkeypatch, tmp_path):
    monkeypatch.setattr(LANES, "_path", lambda: tmp_path / "lanes.json")
    LANES.forget()
    yield
    LANES.forget()


def on(chat, entry, outside):
    ask(chat, entry)
    if outside:
        C.CHATS.outside(entry)


@pytest.mark.parametrize("kind", list(KINDS))
@pytest.mark.parametrize("reserve", [False, True])
def test_every_function_follows_the_chat(monkeypatch, kind, reserve):
    model, outside = KINDS[kind]
    monkeypatch.setattr(V, "_chat", lambda: "a")
    LANES.set_reserve(model, reserve)            # a mark on the chat's own model changes nothing of it
    on("a", model, outside)
    on("b", PICK, False)                         # another chat at the same time, on another model
    # the menu and the buttons
    head = S.headed(S._fallback_view([])["entries"], C.CHATS.model("a"), [])
    assert head[0]["identity"] == model and head[0]["role"] == "primary" and head[0].get("account", False) is outside
    assert LIST in [i for i, _role in names(head)] and [i for i, _r in names(head)].count(model) == 1
    # the agent, with the message and in the tool
    entries, pools, _answers = V._views("a")
    listed = A.models(entries, pools, time.time(), CHAIN._same)
    assert listed[0]["identity"] == model and listed[0]["account"] is outside
    assert ("the user's account" in A.line(listed, [], time.time())) is outside
    assert A.about("now", {"now": time.time(), "listed": listed}).splitlines()[1].startswith("1. " + A.model_name(model))
    # the hand-over: from an account KAME serves the list; the model a turn began on is never a reserve
    if not outside:
        made = [W._Entry(n, n, n, "gemini", "", "g", ["k"], True, True, False, n == model, "x") for n in dict.fromkeys((model, MAIN, LIST))]
        W._in_turns(made)
        assert [e.candidate().turn for e in made] == [0] * len(made)


@pytest.mark.parametrize("kind", ["an account", "a local model"])
def test_what_kame_does_not_carry_leaves_a_trace_and_the_list_goes_on(kind):
    model, _outside = KINDS[kind]
    provider, name = model.split(":", 1)
    told = len(events(E.SURFACED))
    ask("a", model)
    C.on_error(session_id="a", provider=provider, model=name, started_at=1.0, ended_at=2.0, status_code=429, reason="rate_limit")
    ask("a", LIST)
    assert C.CHATS.handed_from("a")[0] == model and len(events(E.SURFACED)) == told + 1


def test_one_model_and_no_list(monkeypatch):
    monkeypatch.setattr(CHAIN, "read", lambda home=None: (MAIN, ()))
    LANES.set_reserve(MAIN, True)
    on("a", MAIN, False)
    assert names(S.headed(S._fallback_view([])["entries"], MAIN, [])) == [(MAIN, "primary")]
    made = [W._Entry(MAIN, MAIN, MAIN, "gemini", "", "g", ["k"], True, True, False, True, "x")]
    W._in_turns(made)
    assert made[0].candidate().turn == 0, "marked and alone: it still answers"


def test_a_restart_in_the_middle(monkeypatch):
    """Nothing is known of the chat until its next request; the settings' main heads it, as before 1.9.1.8, and then the chat's."""
    monkeypatch.setattr(V, "_chat", lambda: "a")
    on("a", CODEX, True)
    C.CHATS.clear()
    assert V._views("a")[0][0]["identity"] == MAIN
    assert V._views("a", "gemini-3.8-flash")[0][0]["identity"] == LIST, "Hermes gives the model's name with the message"
    on("a", CODEX, True)
    assert V._views("a")[0][0]["identity"] == CODEX
