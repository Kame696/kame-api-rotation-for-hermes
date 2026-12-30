"""1.9.1.8 block A (the owner, 2026-12-27): KAME follows the model picked in each chat, and an account leaves its trace.

With another model picked in the chat, the menu, its buttons, the quota advice, the voice list and the background jobs went on
naming the settings' main; with a Codex login as the main nothing was written at all.
"""
from __future__ import annotations

import importlib
import shutil
import subprocess
import sys
import types
from collections import deque
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

T, _C = G.load_plugin(ROOT / "hermes-kame-api-rotation")
mod = lambda name: importlib.import_module(f"{G.PACKAGE}.{name}")  # noqa: E731
C, S, V, L, E = mod("chats"), mod("state"), mod("self_view"), mod("listen"), mod("core.events")
CHAIN, TIMINGS = mod("core.fallback_chain"), mod("timings")
KAME = next(c for c in vars(T).values() if isinstance(c, type) and "_chat_buckets" in vars(c))
MAIN, LIST, PICK, CODEX = "gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash", "gemini:gemini-3.6-flash", "openai-codex:gpt-6.1-sol"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    C.CHATS.clear()
    E.EVENTS.clear()
    monkeypatch.setattr(CHAIN, "read", lambda home=None: (MAIN, (LIST,)))
    rows = []
    monkeypatch.setattr(TIMINGS, "record", lambda **kw: rows.append(kw))
    yield rows
    C.CHATS.clear()


def ask(chat, entry, turn="t1", **kw):
    provider, model = entry.split(":", 1)
    C.on_pre_api_request(session_id=chat, provider=provider, model=model, turn_id=turn, **kw)


def names(entries):
    return [(e["identity"], e["role"]) for e in entries]


# -- which model each chat runs on -------------------------------------------------------------------------------------------
def test_each_chat_keeps_its_own_model():
    ask("a", PICK), ask("b", CODEX)
    assert (C.CHATS.model("a"), C.CHATS.model("b"), C.CHATS.newest()) == (PICK, CODEX, CODEX)
    ask("a", PICK, "t2")
    assert C.CHATS.newest() == PICK and C.heads(MAIN) == [PICK, MAIN]
    assert C.CHATS.model("nobody") == "" and C.CHATS.view() == {"a": PICK, "b": CODEX}


def test_the_chats_model_is_the_one_its_turn_began_on():
    ask("a", CODEX)
    ask("a", LIST)                                   # the same turn, on the model Hermes moved to
    assert C.CHATS.model("a") == CODEX
    ask("a", LIST, "t2")                             # the next turn begins there: that is its model now
    assert C.CHATS.model("a") == LIST


@pytest.mark.parametrize("platform", ["subagent", "cron", "curator"])
def test_a_job_is_nobodys_pick(platform):
    ask("job", PICK, platform=platform)
    assert C.CHATS.newest() == "" and C.heads(MAIN) == [MAIN]


def test_the_memory_is_bounded_and_ages():
    now = [1000.0]
    chats = C.Chats(clock=lambda: now[0])
    for i in range(C.MAX_CHATS + 9):
        chats.asked(f"c{i}", "gemini", f"m{i}", "t")
        chats.carried(f"gemini:m{i}")
    assert len(chats._rows) == len(chats._carried) == C.MAX_CHATS
    now[0] += C.IN_USE_S + 1
    chats.asked("new", "gemini", "n", "t")
    assert chats.recent() == {"gemini:n"}


# -- what the screens and the jobs read of it -----------------------------------------------------------------------------------
def test_the_list_as_a_chat_walks_it():
    main = S._fallback_view([])["entries"]
    assert names(S.headed(main, "", [])) == names(S.headed(main, MAIN, [])) == [(MAIN, "primary"), (LIST, "fallback")]
    assert names(S.headed(main, PICK, [])) == [(PICK, "primary"), (MAIN, "main"), (LIST, "fallback")]
    assert names(S.headed(main, LIST, [])) == [(LIST, "primary"), (MAIN, "main")]
    C.CHATS.outside(CODEX)
    # 1.9.1.9 (the owner, 2026-12-30, point 421): until then "Hermes goes from an account to the list", and the menu hid the main
    assert names(S.headed(main, CODEX, [])) == [(CODEX, "primary"), (MAIN, "main"), (LIST, "fallback")]


def test_the_snapshot_names_the_model_of_each_chat():
    ask("a", PICK), ask("b", CODEX)
    C.CHATS.outside(CODEX)
    view = S._chats_view([])
    assert view["models"] == {"a": PICK, "b": CODEX}
    assert (view["rows"][PICK]["account"], view["rows"][CODEX]["account"]) == (False, True)


def test_the_quota_advice_is_about_the_chats_model(monkeypatch):
    told = []
    monkeypatch.setattr(mod("core.aux_budget"), "suggest", lambda models, primary, chain, source, since: told.append((primary, chain)))
    binding = types.SimpleNamespace(quota_use_view=lambda: {"models": {"x": 1}, "since": 0.0})
    S._quota_use_view(binding)
    ask("a", PICK)
    S._quota_use_view(binding)
    assert told == [(MAIN, [LIST]), (PICK, [LIST])]


def test_the_background_jobs_keep_off_the_chats_models():
    ledger = types.SimpleNamespace(bucket_of=lambda name: name)
    assert KAME._chat_buckets(None, ledger) == {MAIN, LIST}
    ask("a", PICK), ask("b", CODEX)
    assert KAME._chat_buckets(None, ledger) == {MAIN, LIST, PICK, CODEX}


def test_the_voice_tries_the_chats_gemini_first(monkeypatch):
    monkeypatch.setattr(L, "_never_switch", lambda: False)
    monkeypatch.setattr(CHAIN, "entry_source", lambda entry, home=None: None)
    before = [m for m, _i in L._candidates("chosen", "")]
    ask("a", PICK)
    assert before[1:] == ["gemini-4-hydrogen", "gemini-3.8-flash"]
    assert [m for m, _i in L._candidates("chosen", "")][1:] == ["gemini-3.6-flash", "gemini-4-hydrogen", "gemini-3.8-flash"]


def test_the_agent_is_told_the_model_of_its_chat(monkeypatch):
    monkeypatch.setattr(V, "_chat", lambda: "a")
    first = lambda model="": V._views("a", model)[0][0]["identity"]  # noqa: E731
    assert first() == MAIN
    ask("a", CODEX)
    assert first() == first("gpt-6.1-sol") == CODEX
    assert first("gemini-3.8-flash") == LIST, "picked since the last message"
    assert first("never-heard-of") == MAIN


# -- an account --------------------------------------------------------------------------------------------------------------
class Binding:
    def __init__(self):
        self.replies = deque(maxlen=50)


def answered(binding, entry=CODEX, chat="b", at=1000.0, **kw):
    provider, model = entry.split(":", 1)
    C.on_answered(binding, session_id=chat, provider=provider, model=model, started_at=at, first_chunk_at=at + 1.5, ended_at=at + 4, **kw)


def events(kind):
    return [e for e in E.EVENTS.recent(50) if e["kind"] == kind]


def test_an_account_that_answered_is_told_once(_setup):
    binding, told = Binding(), len(events(E.ANSWERED))
    ask("b", CODEX)
    answered(binding)
    row, = binding.replies
    assert (row["model"], row["for"], row["chat"], row["account"], row["first_s"], row["total_s"]) == ("gpt-6.1-sol", "", "b", True, 1.5, 4.0)
    assert len(events(E.ANSWERED)) == told + 1
    assert [(r["entry"], r["outcome"], r["role"]) for r in _setup] == [(CODEX, "answered", "account")]
    assert C.CHATS.is_outside(CODEX)


def test_what_kame_carried_is_never_told_twice(monkeypatch, _setup):
    binding = Binding()
    C.CHATS._clock, before = (lambda: 1000.5), C.CHATS._clock
    try:
        C.CHATS.carried(PICK + ":global")
        answered(binding, PICK)
        C.on_error(session_id="b", provider="gemini", model="gemini-3.6-flash", started_at=1000.0, status_code=503)
    finally:
        C.CHATS._clock = before
    assert not binding.replies and not _setup and not C.CHATS.is_outside(PICK)


@pytest.mark.parametrize("reason,status,why", [
    ("rate_limit", 429, "its limit was reached"), (None, 429, "its limit was reached"), ("overloaded", 529, "it was overloaded"),
    (types.SimpleNamespace(value="auth"), 401, "its login was refused"), ("something new", None, "it failed"), (None, True, "it failed")])
def test_why_an_account_refused(reason, status, why):
    assert C.why_of(reason, status) == why


def test_the_reply_after_an_account_says_who_and_why(_setup):
    told = len(events(E.SURFACED))
    ask("b", CODEX)
    C.on_error(session_id="b", provider="openai-codex", model="gpt-6.1-sol", started_at=1000.0, ended_at=1001.0, status_code=429, reason="rate_limit")
    assert C.CHATS.handed_from("b") == ("", ""), "Hermes may still ask the account again"
    ask("b", LIST)
    assert C.CHATS.handed_from("b") == (CODEX, "its limit was reached")
    assert C.CHATS.handed_from("other") == ("", "") and len(events(E.SURFACED)) == told + 1
    ask("b", CODEX, "t2")
    assert C.CHATS.handed_from("b") == ("", ""), "the next message begins again"
    assert _setup[0]["outcome"] == "failed" and _setup[0]["status_code"] == 429


def test_kames_own_row_names_the_account_it_answered_for(monkeypatch):
    monkeypatch.setattr(V, "_chat", lambda: "b")
    monkeypatch.setattr(V, "answered", lambda *a, **k: None)
    ask("b", CODEX)
    C.on_error(session_id="b", provider="openai-codex", model="gpt-6.1-sol", started_at=1000.0, status_code=429)
    ask("b", LIST)
    kame = KAME.__new__(KAME)
    kame.replies = deque(maxlen=50)
    kame._tally = lambda *a, **k: None
    call = types.SimpleNamespace(identity=LIST, channel="main", task="chat", _kame_started=None)
    kame._after_answer(call, LIST, types.SimpleNamespace(first_text_at=None, first_sign_at=None))
    row, = kame.replies
    assert (row["model"], row["for"], row["why"], row["chat"]) == ("gemini-3.8-flash", "gpt-6.1-sol", "its limit was reached", "b")
    assert "back_to" not in row and "switched" not in row, "the selector of an account is Hermes' own business"


def test_nothing_here_can_cost_a_reply(monkeypatch):
    monkeypatch.setattr(C.CHATS, "asked", lambda *a: 1 / 0)
    monkeypatch.setattr(C.CHATS, "is_carried", lambda *a: 1 / 0)
    ask("a", PICK)
    answered(None)
    C.on_error(provider="x", model="y")

    class Refuses:
        def register_hook(self, *a):
            raise ValueError("no such hook")
    C.register(Refuses(), lambda: False)


def test_the_hooks_stay_quiet_with_kame_off():
    hooks = {}
    off = [True]
    C.register(types.SimpleNamespace(register_hook=lambda name, fn: hooks.update({name: fn})), lambda: off[0])
    hooks["pre_api_request"](session_id="a", provider="gemini", model="gemini-3.6-flash", turn_id="t")
    assert C.CHATS.model("a") == ""
    off[0] = False
    hooks["pre_api_request"](session_id="a", provider="gemini", model="gemini-3.6-flash", turn_id="t")
    assert C.CHATS.model("a") == PICK and set(hooks) == {"pre_api_request", "api_request_error"}


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_screen_follows_the_chat():
    result = subprocess.run(["node", str(Path(__file__).with_name("ui_chat_model_1918.mjs"))], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
