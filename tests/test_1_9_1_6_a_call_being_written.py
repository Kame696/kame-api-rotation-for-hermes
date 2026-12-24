"""1.9.1.6 in Hermes: what the race may do while a tool call is being written (review of 2026-12-23, F1 to F6).

Waiting for the whole call (``test_1_9_1_6_frozen_tool_call``) kept the race open for as long as the call takes, and five rules
made for a reply nobody had begun went on working in it: the dead connection's ceiling, the request beside a silent
reply on keys that cost money, the closing of the others, the judging of a loser, and the first word taught to the model.

Real time, the constants shortened."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from tests.test_1_9_1_5_walk_fan import (ENTRY, MAIN, NEW, NEW_ENTRY, SILENT, Fan, R, decide, free, fresh, rows_of, run,
                                         timetable, transport, usually, walk_mod)
from tests.test_1_9_1_6_frozen_tool_call import END, HALF, REST, calls_shown

_ = fresh                           # the fixture
MORE = R.chunk(tools=R.tool_call("", "i"))


def thought(text="hm"):
    delta = SimpleNamespace(role=None, content=None, tool_calls=None, reasoning_content=text)
    return SimpleNamespace(id="c", model="m", usage=None,
                           choices=[SimpleNamespace(index=0, delta=delta, finish_reason=None)])


@pytest.fixture(autouse=True)
def short(fresh, monkeypatch):
    monkeypatch.setattr(walk_mod, "GIVE_WAY_S", 0.5)
    monkeypatch.setattr(walk_mod, "ASK_AGAIN_S", 0.9)
    monkeypatch.setattr(decide, "_race_leg", timetable())


def paid(monkeypatch):
    """Keys nobody called free, and a second request as soon as the first is late."""
    for name in ("COLD_LEG_S", "COLD_LEG_REASONING_S", "COLD_LATE_S", "MIN_COPY_GAP_S"):
        monkeypatch.setattr(decide, name, 0.2)


def closing(call):
    """When each request of ``call`` was closed, by its place, filled while the reply goes on."""
    at = {}

    def look():
        until = time.monotonic() + 8.0
        while time.monotonic() < until:
            for i, (_m, _k, s) in enumerate(list(call.streams)):
                if s.response.closed.is_set():
                    at.setdefault(i, time.monotonic())
            time.sleep(0.05)
    threading.Thread(target=look, daemon=True).start()
    return at


def test_a_call_that_pauses_is_no_dead_connection_however_old_its_request(fresh, monkeypatch):
    """F1: past the ceiling (600 s) one pause of 6 s ended it, and the reply began again from zero."""
    monkeypatch.setattr(decide, "leg_ceiling_s", lambda *_a: 1.0)
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, HALF, 2.6, REST, END], NEW: SILENT})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}' and call.models().count(MAIN) == 1, call.asked


def test_a_local_model_that_thought_first_is_no_dead_connection_either(fresh, monkeypatch):
    """F1: with the answer watch off, the guard of a thought went on judging the call that followed it."""
    monkeypatch.setattr(decide, "leg_ceiling_s", lambda *_a: 1.0)
    monkeypatch.setattr(fresh, "_quiet_bound", lambda *_a: 0.5)
    monkeypatch.setattr(fresh, "_answer_quiet_s", lambda _call: 0.0)
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, thought(), 0.1, HALF, 2.6, REST, END], NEW: SILENT})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}' and len(call.asked) == 1, call.asked


def test_a_call_that_pauses_on_a_paid_key_asks_for_nothing_beside_it(fresh, monkeypatch):
    """F2: a healthy call is silent for up to 44 s; a second request there is money, and it could take the reply."""
    paid(monkeypatch)
    call = Fan({(MAIN, 0): [0.1, HALF, 1.8, REST, END], MAIN: SILENT, NEW: ("fast", 0.2)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}' and R.shown(out) == ""
    assert len(call.asked) == 1, call.asked


def test_the_paid_requests_beside_a_call_close_when_it_begins_after_a_thought(fresh, monkeypatch):
    """F3: the model that thought first was the race's favourite already, so nothing marked the beginning of its call."""
    paid(monkeypatch)
    monkeypatch.setattr(fresh, "_quiet_bound", lambda *_a: 0.4)
    call = Fan({(MAIN, 0): [0.1, thought(), 1.8, HALF, 1.4, REST, END], MAIN: SILENT, NEW: SILENT})
    closed = closing(call)
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}' and len(call.streams) >= 2, call.asked
    ends = [round(closed[i] - started, 2) for i in range(1, len(call.streams))]
    assert max(ends) < times[-1] - started - 0.8, f"closed at {ends}: at the call's first piece, not at its end"


@pytest.mark.parametrize("piece", [thought(), MORE], ids=["thinking", "writing"])
def test_a_model_that_spoke_in_time_is_no_failure_when_another_finishes_first(fresh, monkeypatch, piece):
    """F5: a race lasts as long as the call now, so every loser was older than its slowest first word."""
    free(fresh)
    usually(ENTRY, 1.0)
    usually(NEW_ENTRY, 1.0)
    monkeypatch.setattr(decide, "_race_leg", timetable((), (0.0,)))
    notes, real = [], transport.HEALTH.note
    monkeypatch.setattr(transport.HEALTH, "note", lambda i, ok, **k: (notes.append((i, ok)), real(i, ok, **k))[1])
    call = Fan({(MAIN, 0): [0.5, piece] + [0.2, piece] * 20 + [REST, END],
                NEW: [0.2, HALF] + [0.2, MORE] * 7 + [REST, END]})
    _out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert next(r for r in rows_of(call) if r.get("leg_outcome") == "won")["entry"] == NEW_ENTRY
    assert (ENTRY, False) not in notes, notes


def test_a_model_that_began_and_froze_is_a_failure_when_another_answers(fresh, monkeypatch):
    """Not a word for ``ASK_AGAIN_S`` in the middle of its call: what 10 of his 41 requests did on 2026-12-21."""
    free(fresh)
    usually(ENTRY, 0.3)
    monkeypatch.setattr(decide, "_race_leg", timetable((), (0.3,)))
    notes, real = [], transport.HEALTH.note
    monkeypatch.setattr(transport.HEALTH, "note", lambda i, ok, **k: (notes.append((i, ok)), real(i, ok, **k))[1])
    call = Fan({(MAIN, 0): [0.1, HALF, 12.0, REST, END], NEW: ("fast", 1.4)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and (ENTRY, False) in notes, notes


def test_the_winner_is_taught_its_own_first_word(fresh, monkeypatch):
    """F6: the first piece of another model's frozen call counted as the winner's first word."""
    free(fresh)
    monkeypatch.setattr(decide, "_race_leg", timetable((), (0.3,)))
    taught, real = [], transport.HEALTH.note_first_word
    monkeypatch.setattr(transport.HEALTH, "note_first_word",
                        lambda i, r, s, **k: (taught.append((i, s)), real(i, r, s, **k))[1])
    whole = R.chunk(tools=R.tool_call("search", '{"q": "rome"}'))
    call = Fan({(MAIN, 0): [0.5, HALF, 12.0, REST, END], NEW: [1.2, whole, 0.1, END]})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "rome"}'
    assert [i for i, _s in taught] == [NEW_ENTRY] and taught[0][1] >= 1.1, taught
