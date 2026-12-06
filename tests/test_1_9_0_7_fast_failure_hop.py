"""1.9.0.7 - a fast failure that is not "busy" on the main model (a dead connection, an empty 200).

decisions/0003: two copies of one call's request on one model leave ``MIN_COPY_GAP_S`` apart, and another model
leaves at once. So after a failure that reached Google in an instant (a connection dropped before its first byte,
an empty answer), the main model's next key may leave only after the gap, while the list's next model is free:
the reply goes there at once (never idle, P2), with no race beside it, and the main model is NOT marked busy (the
next reply starts on it again, R1). A one-model list waits for the gap and asks the main's next key. A refusal at the
quota check (a 429) never reached the lock check: it is not a copy, and the next key leaves at once
(``test_1_8_4_3_busy_cross.py::test_a_failure_that_is_not_busy_does_not_race_the_retry[a_429_per_minute_throttle]``).

Replaces two 1.9.0.6 pins (tests/RETIRED_1_9_0_7.md, GAP_NEXT_MODEL): the next key of the same model at once after
a dead connection (busy_cross ``a_timeout_of_ours``), and an empty 200 on a list passed on as nothing
(never_end ``test_an_empty_200_is_passed_on_as_today_and_raises_nothing``).
"""
from __future__ import annotations

import importlib

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.h1901 import (  # noqa: F401
    G, G2, KEYS, NO_LIST, SAME_ONLY, SeqCall, chunk, guard, reasons, run, setup, transport)

D = importlib.import_module(f"{R.PACKAGE}.core.decide")
COPY_GAP = "copy_gap"          # the core's wait reason for the copy gap (decide.py _next_action)


@pytest.fixture()
def acts(monkeypatch):
    """Every decision of the core, as (now, do, why, entry, until). The owner's 8 GB PC stalls threads for seconds
    when memory runs out (48 MB free measured 2026-12-03, and the first call in a process pays its imports), so the
    timing claims are read on the core's own clock: which way it went, and whether it waited with nothing to wait for."""
    log = []
    real = D.next_action

    def spy(cs, cands, ledger, stats, now):
        a = real(cs, cands, ledger, stats, now)
        log.append((now, a.do, a.why, a.entry, a.until))
        return a
    monkeypatch.setattr(D, "next_action", spy)
    return log


def sends(log):
    return [i for i, a in enumerate(log) if a[1] == "send"]


def idle_without_reason(log, gap_from=None):
    """Waits that had nothing to wait for: before the next send, a wait for the copy gap when ``gap_from`` is None
    (the next model is free at once), or a wait decided after the gap from ``gap_from`` had already passed."""
    out = []
    for now, do, why, _entry, _until in log:
        if do == "send":
            break
        if do != "wait":
            continue
        if gap_from is None and why == COPY_GAP:
            out.append((now, why))
        elif gap_from is not None and why == COPY_GAP and now >= gap_from + D.MIN_COPY_GAP_S:
            out.append((now, why))
    return out


def dropped():
    return [TimeoutError("timed out")]          # our own read timeout, at once: a dead connection


def empty():
    return [0.01, R.chunk(None, finish="stop")]


def answer(text):
    return [0.05, chunk(text + " "), chunk("done", finish="stop")]


def test_a_fast_dead_connection_on_the_main_hops_to_the_next_model_at_once(guard, tmp_path, acts):
    setup(tmp_path, SAME_ONLY)
    call = SeqCall(by_model={G: [dropped(), answer("main")], G2: [answer("next")]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.err is None and res.shown == "next done", (res.err, res.shown)
    assert [m for m, _, _ in call.opened] == [G, G2], "the next model alone, no race beside it"
    first, second = sends(acts)[:2]
    assert acts[second][3].endswith(G2), acts[second]
    assert not idle_without_reason(acts[first + 1:second]), acts        # never idle while the main waits its gap
    assert not any("said it is busy" in r for r in reasons()), reasons()
    again = SeqCall(by_model={G: [answer("main again")], G2: [answer("next")]}, keys=KEYS)
    res2 = run(guard, again, cap=8.0)
    assert res2.shown == "main again done" and [m for m, _, _ in again.opened] == [G], \
        "one dropped connection never marks the main busy: the next reply starts on it (R1)"


def test_with_one_model_the_main_s_next_key_answers_after_the_gap(guard, tmp_path, acts):
    setup(tmp_path, NO_LIST)
    call = SeqCall(by_model={G: [dropped(), answer("second key")]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.err is None and res.shown == "second key done", (res.err, res.shown)
    assert [m for m, _, _ in call.opened] == [G, G]
    assert len({k for _, k, _ in call.opened}) == 2, "the next key, not the dropped one"
    first, second = sends(acts)[:2]
    assert acts[second][0] - acts[first][0] >= D.MIN_COPY_GAP_S - 0.05, acts     # the gap is kept
    assert not idle_without_reason(acts[first + 1:second], gap_from=acts[first][0]), acts   # and not one wait more


def test_an_empty_200_on_every_key_of_one_model_is_passed_on_and_raises_nothing(guard, tmp_path, acts):
    """Advisory in Hermes (``fails_turn`` False) and never seen in the owner's logs: passed on, never an error."""
    setup(tmp_path, NO_LIST)
    call = SeqCall(by_model={G: [empty()] * 8}, keys=KEYS)
    res = run(guard, call, cap=30.0)
    assert res.err is None and not res.cut, (res.err, res.cut)
    assert res.shown == ""
    # each key once, one copy gap apart (decisions/0003) and not one wait more, then the empty answer goes on
    at = sends(acts)
    assert 1 < len(at) <= len(KEYS), acts
    assert len({k for _, k, _ in call.opened}) == len(call.opened), "each key once"
    for a, b in zip(at, at[1:]):
        assert acts[b][0] - acts[a][0] >= D.MIN_COPY_GAP_S - 0.05, acts
        assert not idle_without_reason(acts[a + 1:b], gap_from=acts[a][0]), acts


def test_an_empty_200_on_the_main_lets_the_next_model_answer(guard, tmp_path, acts):
    setup(tmp_path, SAME_ONLY)
    call = SeqCall(by_model={G: [empty()] * 4, G2: [answer("next")]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.err is None and res.shown == "next done", (res.err, res.shown)
    assert [m for m, _, _ in call.opened][:2] == [G, G2]
    first, second = sends(acts)[:2]
    assert not idle_without_reason(acts[first + 1:second]), acts
