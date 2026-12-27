"""1.9.0.7 S1 in the Hermes walk (decisions/0005): the owner's live A/B of 2026-12-04, on the real transport.

The main answered a 503 at once, then 3.8 and 3.7 said nothing while 3.6 answered in about 1 s; the reply's first word
came at 123.2 s, when a hung request ended. A stalled call (every open request silent past twice its late point) now
asks its next model past the share, the call's copies cap and the core's three-request cap, up to MAX_STALL_LEGS
times per call (one until decisions/0008, 2026-12-06), each once the newest is silent past that point. The user's
``hedge_max_legs`` still holds it when the user lowered it. The late point is shortened to 0.3 s here; the 60 s copy
window and the 10% share are the real ones, so only S1 can send the third model before a minute."""
from __future__ import annotations

import importlib
import threading
import time

from tests import test_1_8_2_5_stream_race as R
from tests import test_1_9_0_7_walk_stream as WS
from tests.test_1_9_0_7_walk_stream import Owner

decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
fresh = WS.fresh

H, M38, M37, M36, M35 = ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash",
                         "gemini-3.5-flash")
LATE = 0.3


def _short_late(monkeypatch):
    for name in ("COLD_LEG_S", "COLD_LEG_REASONING_S", "COLD_LATE_S"):
        monkeypatch.setattr(decide, name, LATE)


def _run(t, call, limit):
    """``WS.run`` that also returns the thread, so a reply left waiting is closed and joined by the test."""
    out, err = [], []

    def go():
        try:
            for item in t.stream(call):
                out.append(item)
        except BaseException as exc:  # noqa: BLE001
            err.append(exc)
    started = time.monotonic()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(limit)
    return out, err, th.is_alive(), started, th


def _sent_at(call, started):
    return {m: at - started for at, m, _k in call.asked}


def test_the_live_storm_answers_from_the_third_model_before_a_hung_request_ends(fresh, monkeypatch):
    _short_late(monkeypatch)
    call = Owner({H: ("503",), M38: ("silent", 30.0), M37: ("silent", 30.0), M36: ("fast", 0.1)})
    out, err, stuck, started, th = _run(fresh, call, limit=10.0)
    try:
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-3.6-flash here"
        assert call.models() == [H, M38, M37, M36], call.models()
        t = _sent_at(call, started)
        # 3.7 at 3.8's late point; 3.6 once both are silent past twice theirs. The answer inside the 10 s limit is the
        # upper bound: the hung requests end at 30 s and the copy window is 60 s. (7 runs: 3.6 left 0.64-0.71 s after
        # 3.7; once the loaded 8 GB PC added 4.5 s, so no tighter wall-clock bound.)
        assert t[M36] - t[M37] >= decide.STALL_LATE_X * LATE - 0.05, t
    finally:
        call.closed = True
        th.join(5.0)


def test_a_cap_the_user_lowered_still_holds_the_stall_leg(fresh, monkeypatch):
    _short_late(monkeypatch)
    monkeypatch.setenv("KAME_HEDGE_MAX_LEGS", "2")
    R.settings.forget()
    call = Owner({H: ("503",), M38: ("silent", 30.0), M37: ("silent", 30.0), M36: ("fast", 0.1)})
    out, err, stuck, _started, th = _run(fresh, call, limit=4.0)
    try:
        assert stuck and not err and R.shown(out) == "", (err, R.shown(out))
        assert call.models() == [H, M38, M37], call.models()
    finally:
        call.closed = True
        th.join(5.0)


def test_a_call_whose_every_request_hangs_asks_on_until_a_model_answers(fresh, monkeypatch):
    """decisions/0008: with one stall leg, 3.5 waited for a hung request to end (79 s live, 2026-12-06). Now the next
    stall leg leaves once the newest is silent past twice its late point, up to MAX_STALL_LEGS."""
    _short_late(monkeypatch)
    call = Owner({H: ("503",), M38: ("silent", 30.0), M37: ("silent", 30.0), M36: ("silent", 30.0),
                  M35: ("fast", 0.1)})
    out, err, stuck, started, th = _run(fresh, call, limit=25.0)     # below the 30 s a silent request lasts
    try:
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-3.5-flash here"
        assert call.models() == [H, M38, M37, M36, M35], call.models()
        t = _sent_at(call, started)
        assert t[M35] - t[M36] >= decide.STALL_LATE_X * LATE - 0.05, t
    finally:
        call.closed = True
        th.join(5.0)
