"""1.9.1.6 in Hermes: a tool call that begins and freezes no longer holds the reply.

His Hermes, 2026-12-21: 10 of the 41 requests that spoke began a tool call and went silent; the first piece of the call had
closed every other request, so the reply waited for the 45 s cut, 451 s in all, though the user had been shown nothing.
Now a tool call wins when it is whole. Until then the requests on free keys stay open beside it, one that shows text takes
the reply after ``GIVE_WAY_S`` of silence, and after ``ASK_AGAIN_S`` the reply asks beside it. Nothing silent is cut for it
(RULES I2), and Hermes only ever gets one whole call. Agent Zero's twin: test_v1_9_1_5_walk_hold.

Real time, the constants shortened."""
from __future__ import annotations

import threading
import time

import pytest

from tests.test_1_9_1_5_walk_fan import (ENTRY, KEYS, MAIN, NEW, SILENT, Fan, R, decide, free, fresh, rows_of, run,
                                         timetable, walk_mod)

_ = fresh                           # the fixture
GIVE_WAY, ASK_AGAIN = 0.5, 0.9
HALF = R.chunk(tools=R.tool_call("search", '{"q": "par'))
REST = R.chunk(tools=R.tool_call("", 'is"}'))
END = R.chunk(finish="tool_calls")


@pytest.fixture(autouse=True)
def short(fresh, monkeypatch):
    monkeypatch.setattr(walk_mod, "GIVE_WAY_S", GIVE_WAY, raising=False)
    monkeypatch.setattr(walk_mod, "ASK_AGAIN_S", ASK_AGAIN, raising=False)


def race(monkeypatch, copies=(), others=()):
    monkeypatch.setattr(decide, "_race_leg", timetable(copies, others))


def calls_shown(out):
    """The pieces of tool calls Hermes got, joined: one whole call, or nothing."""
    return "".join(t.function.arguments for c in out for ch in getattr(c, "choices", None) or []
                   for t in ch.delta.tool_calls or [])


def test_a_frozen_call_gives_way_to_one_that_spoke(fresh, monkeypatch):
    race(monkeypatch, others=(0.0,))
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, HALF, 12.0, REST, END], NEW: ("fast", 0.4)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and calls_shown(out) == "", "nothing of the frozen call reaches Hermes"
    assert 0.1 + GIVE_WAY <= times[-1] - started < 1.6, "after the short silence, not the 12 s of the call"


def test_with_nobody_beside_it_another_is_asked_and_the_frozen_one_is_not_cut(fresh, monkeypatch):
    race(monkeypatch, others=(0.3,))
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, HALF, 1.6, REST, END], NEW: SILENT})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    asked = [t for t, m, _k in call.asked if m == NEW]
    assert asked and 0.1 + ASK_AGAIN <= asked[0] - started < 1.6, "asked once the call was silent for a while"
    assert calls_shown(out) == '{"q": "paris"}', "the silent one went on and is the reply (I2)"
    assert times[-1] - started < 2.4


def test_the_one_asked_beside_a_frozen_call_answers(fresh, monkeypatch):
    race(monkeypatch, others=(0.3,))
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, HALF, 12.0, REST, END], NEW: ("fast", 0.3)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and calls_shown(out) == ""
    assert times[-1] - started < 2.4


def test_a_call_that_is_being_written_keeps_the_reply(fresh, monkeypatch):
    race(monkeypatch, others=(0.0,))
    free(fresh)
    steps = [0.1, HALF] + [0.2, R.chunk(tools=R.tool_call("", "i"))] * 5 + [0.2, END]
    call = Fan({(MAIN, 0): steps, NEW: ("fast", 0.4)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "" and calls_shown(out) == '{"q": "pariiiii', "his own model, while it works"
    assert next(r for r in rows_of(call) if r.get("leg_outcome") == "won")["entry"] == ENTRY


def test_the_first_whole_call_wins(fresh, monkeypatch):
    race(monkeypatch, copies=(0.0,))
    free(fresh)
    other = R.chunk(tools=R.tool_call("search", '{"q": "rome"}'))
    call = Fan({(MAIN, 0): [0.1, HALF, 12.0, REST, END], (MAIN, 1): [0.3, other, 0.1, END]})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "rome"}', "whole, and only that one"
    assert times[-1] - started < 1.4


def test_a_broken_call_gives_way_at_once(fresh, monkeypatch):
    race(monkeypatch, others=(0.0,))
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, HALF, 0.45, ConnectionError("reset by peer")], NEW: ("fast", 0.3)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and calls_shown(out) == ""
    assert times[-1] - started < 1.3 and call.models().count(NEW) == 1, "the answer at hand, no new request"


def test_a_call_left_open_by_the_end_of_the_stream_gives_way_too(fresh, monkeypatch):
    race(monkeypatch, others=(0.0,))
    free(fresh)
    call = Fan({(MAIN, 0): [0.1, HALF, 0.45], NEW: ("fast", 0.3)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and calls_shown(out) == ""
    assert times[-1] - started < 1.3


def test_on_keys_nobody_called_free_the_others_close_as_before(fresh, monkeypatch):
    """Their words would cost money: a second request is open only because the first was silent, and ends at its sign."""
    for name in ("COLD_LEG_S", "COLD_LEG_REASONING_S", "COLD_LATE_S", "MIN_COPY_GAP_S"):
        monkeypatch.setattr(decide, name, 0.2)
    race(monkeypatch)
    call = Fan({(MAIN, 0): [0.8, HALF, 0.8, REST, END], MAIN: SILENT, NEW: SILENT})
    seen = []
    out, err, stuck, started, times = run(fresh, watched(call, 1.2, seen))
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}' and len(call.streams) >= 2, call.asked
    assert seen == [True] * (len(call.streams) - 1), "closed at the first piece of the call, not at its end"


def watched(call, after, seen):
    """``call``, noting ``after`` seconds from now whether every request but the first was closed by then."""
    def look():
        time.sleep(after)
        seen.extend(s.response.closed.is_set() for _m, _k, s in call.streams[1:])
    threading.Thread(target=look, daemon=True).start()
    return call


def test_the_users_own_wait_limit_does_not_end_a_call_being_written(fresh, monkeypatch):
    """The first piece of the call used to end the wait; the limit is for a reply nobody has begun."""
    race(monkeypatch)
    free(fresh)
    real = walk_mod.Walk.race

    def with_limit(self, *a, **kw):
        self.cs.max_wait_s = 0.6
        return real(self, *a, **kw)
    monkeypatch.setattr(walk_mod.Walk, "race", with_limit)
    call = Fan({(MAIN, 0): [0.1, HALF, 1.6, REST, END], MAIN: SILENT, NEW: SILENT})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}'


def test_with_the_answer_watch_off_nothing_is_asked_beside_a_silent_call(fresh, monkeypatch):
    """A model on his own machine, or the user's ``KAME_ANSWER_QUIET_S`` 0: silence there is a slow computer."""
    race(monkeypatch, others=(0.3,))
    free(fresh)
    monkeypatch.setattr(fresh, "_answer_quiet_s", lambda _call: 0.0)
    call = Fan({(MAIN, 0): [0.1, HALF, 1.6, REST, END], NEW: ("fast", 0.1)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "paris"}' and call.models() == [MAIN]


def test_the_silence_limit_still_cuts_a_call_with_nobody_beside_it(fresh, monkeypatch):
    """As in 1.9.1.5: cut at the answer limit, asked again whole."""
    race(monkeypatch)
    free(fresh)
    monkeypatch.setattr(fresh, "_answer_quiet_s", lambda _call: 0.7)
    whole = [0.1, R.chunk(tools=R.tool_call("search", '{"q": "rome"}')), END]
    call = Fan({(MAIN, 0): [0.1, HALF, 12.0, REST, END], NEW: whole})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert calls_shown(out) == '{"q": "rome"}' and times[-1] - started < 2.0


def test_text_wins_at_its_first_word_as_before(fresh, monkeypatch):
    race(monkeypatch, copies=(0.0,))
    free(fresh)
    call = Fan({(MAIN, 0): [0.2, R.chunk("one "), 0.3, R.chunk("two", finish="stop")], MAIN: SILENT})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    first = next(t for t, c in zip(times, out) if R.shown([c]))
    assert R.shown(out) == "one two" and first - started < 0.6
    assert all(s.response.closed.is_set() for _m, k, s in call.streams if k != call.asked[0][2])
    assert len(KEYS) == 14
