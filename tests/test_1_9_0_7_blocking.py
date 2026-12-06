"""1.9.0.7 H11: what is blocking a reply, and what Clear pool clears.

When no model of the list can be asked now, the panel says why for the open chat - the decision core's
``blocking()`` through ``state.blocking_view()`` - in the words of ``fixtures/blocking_words_1907.json``: the lock,
every model busy, the day spent, or keys resting (the only one Clear pool can help). Clear pool clears KAME's own
memory (key rests, busy states, probe backoffs) and never the identical-payload lock or the day's quota."""
from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R

decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
state = importlib.import_module(f"{R.PACKAGE}.state")
control = importlib.import_module(f"{R.PACKAGE}.control")
facade = importlib.import_module(f"{R.PACKAGE}.facade")
store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")

HERE = Path(__file__).resolve().parent
GOOGLE = "generativelanguage.googleapis.com"
KEYS = tuple(f"k{i:02d}" for i in range(4))
OWNER = ("gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash", "gemini:gemini-3.7-flash",
         "gemini:gemini-3.6-flash", "gemini:gemini-3.5-flash")


class Clock:
    def __init__(self):
        self.mono, self.wall = 5_000.0, 1_795_655_580.0

    def clock(self):
        return self.mono

    def walltime(self):
        return self.wall + (self.mono - 5_000.0)


@pytest.fixture()
def world(monkeypatch):
    c = Clock()
    ldg = decide.Ledger(c.clock, c.walltime)
    cands = [decide.Candidate(e, GOOGLE, keys=KEYS, main=(i == 0)) for i, e in enumerate(OWNER)]
    monkeypatch.setattr(state, "session_id", lambda: "S1")
    state._blocked.clear()
    yield SimpleNamespace(c=c, ldg=ldg, cands=cands)
    state._blocked.clear()


def _view(w):
    state.note_blocking(w.cands, "conv", w.ldg)
    return state.blocking_view()


def test_the_words_are_the_shared_fixture():
    rows = json.loads((HERE / "fixtures" / "blocking_words_1907.json").read_text(encoding="utf-8"))["blocking"]
    assert {r["kind"]: r["template"] for r in rows} == state.BLOCKING_WORDS
    for r in rows:
        f = r["fields"]
        assert state.BLOCKING_WORDS[r["kind"]].format(**f) == r["text"]


def test_the_lock_says_so_and_clear_pool_cannot_help(world):
    world.ldg.refused(decide.Refusal(decide.IDENTICAL_LOCK, OWNER[0], "k00", world.c.mono), "conv", GOOGLE)
    view = _view(world)
    assert view["kind"] == "lock" and view["clear_pool_helps"] is False
    assert view["text"].startswith("Google is refusing repeated copies of this conversation for a moment - KAME asks "
                                   "again in ") and view["text"].endswith("s. Clear pool cannot help.")


def test_every_model_busy_says_how_many(world):
    for e in OWNER:
        world.ldg.refused(decide.Refusal(decide.MODEL_BUSY, e, "k00", world.c.mono), "conv", GOOGLE)
    view = _view(world)
    assert view["kind"] == "busy"
    assert view["text"].startswith("Every model of your list is overloaded right now (5 of 5) - KAME asks again in ")


def test_the_day_spent_names_the_model_and_the_time(world):
    for e in OWNER:
        for k in KEYS:
            world.ldg.refused(decide.Refusal(decide.DAY_SPENT, e, k, world.c.mono), "conv", GOOGLE)
    view = _view(world)
    assert view["kind"] == "day" and view["clear_pool_helps"] is False
    assert view["text"].startswith("Today's free quota is used on 4 of 4 keys for gemini-")
    assert "(back at " in view["text"] and view["text"].endswith("). Clear pool cannot help.")


def test_resting_keys_are_the_one_thing_clear_pool_helps(world):
    w = world
    w.cands = [decide.Candidate(OWNER[3], GOOGLE, keys=("k00", "k01"), main=True)]
    for k in ("k00", "k01"):
        w.ldg.refused(decide.Refusal(decide.MINUTE_SPENT, OWNER[3], k, w.c.mono, retry_after_s=20.0), "conv", GOOGLE)
    view = _view(w)
    assert view["kind"] == "rests" and view["clear_pool_helps"] is True
    assert view["text"] == ("2 keys are resting on the provider's own time (back in 20s). Clear pool lets KAME try "
                            "them now; the provider may refuse again.")


def test_no_text_when_nothing_blocks(world):
    assert _view(world) is None
    state._blocked.clear()
    assert state.blocking_view() is None, "no reply waits in this chat"
    world.ldg.refused(decide.Refusal(decide.IDENTICAL_LOCK, OWNER[0], "k00", world.c.mono), "conv", GOOGLE)
    state.note_blocking(world.cands, "conv", world.ldg)
    monkey_other = state._blockings_view()
    assert set(monkey_other) == {"S1"}, "keyed by conversation, like the activities"


def test_clear_pool_keeps_the_lock_and_the_day(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    store = facade.TRANSPORT.ledger_store
    store.configure(tmp_path / "ledger")
    ldg = store.ledger()
    now = ldg.clock()
    ldg.refused(decide.Refusal(decide.IDENTICAL_LOCK, OWNER[0], "k00", now), "conv", GOOGLE)
    for k in KEYS:
        ldg.refused(decide.Refusal(decide.DAY_SPENT, OWNER[1], k, now), "conv", GOOGLE)
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, OWNER[2], "k00", now), "conv", GOOGLE)
    ldg.refused(decide.Refusal(decide.MINUTE_SPENT, OWNER[3], "k01", now, retry_after_s=50.0), "conv", GOOGLE)
    bucket = ldg.bucket_of(OWNER[3])
    assert ldg.rest_until("k01", bucket) > now and ldg.model_state(OWNER[2])["state"] == "busy"
    ok, _detail = control._apply("clear_pool", "", None)
    assert ok, _detail
    assert ldg.lock_until(GOOGLE, "conv", now) > now, "the provider's lock is never cleared"
    assert all(ldg.spent(k, ldg.bucket_of(OWNER[1])) for k in KEYS), "nor the day's quota"
    assert ldg.model_state(OWNER[2])["state"] == "ok", "KAME's busy state is"
    assert ldg.rest_until("k01", bucket) <= now, "and KAME's key rests"
    store.configure(tmp_path / "ledger-after")


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_panel_reads_the_open_chats_blocking():
    done = subprocess.run(["node", str(HERE / "ui_blocking.mjs")], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_walk_waiting_blocked_publishes_its_blocking(monkeypatch, tmp_path):
    """The shipped path: a chat reply on a list where every model is busy says so for its conversation."""
    from tests.test_1_9_0_7_foreign_handover import ALL_GEMINI, Storm, Clock as FakeClock
    chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text(ALL_GEMINI, encoding="utf-8")
    R.settings.forget()
    chain_mod.forget()
    clock = FakeClock()
    fake_time = SimpleNamespace(time=clock.time, monotonic=clock.monotonic, time_ns=clock.time_ns, sleep=clock.sleep,
                                strftime=__import__("time").strftime, localtime=__import__("time").localtime,
                                gmtime=__import__("time").gmtime, perf_counter=__import__("time").perf_counter)
    monkeypatch.setattr(R.carousel_mod, "time", fake_time)
    monkeypatch.setattr(R.transport, "time", fake_time)
    monkeypatch.setattr(state, "session_id", lambda: "S9")
    state._blocked.clear()
    t = R.transport.KameTransport(engine=R.carousel_mod.Carousel())
    call = Storm(clock, calm_at=clock.now + 600.0)
    seen = {}

    def go():
        for _item in t.stream(call):
            pass
    th = threading.Thread(target=go, daemon=True)
    th.start()
    for _ in range(2000):
        view = state._blockings_view().get("S9")
        if view:
            seen.update(view)
            break
        th.join(0.005)
    call.closed = True
    th.join(10.0)
    R.settings.forget()
    chain_mod.forget()
    assert seen.get("kind") == "busy", seen
    assert seen["text"].startswith("Every model of your list is overloaded right now (5 of 5)")
