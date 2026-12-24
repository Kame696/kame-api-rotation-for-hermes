"""1.9.1.7 (owner point 304; his Hermes, 2026-12-24 19:09): with every key's day over and nothing open, a reply goes on asking.

Google serves a free key past its first daily refusal (40 of the 309 requests sent so that day were answered), so 1.9.1.5
asks such keys again, one at a time (``_spent_again``). But a model that had also said "busy" in the reply, or whose keys the
race had walked, was left out even with nothing open. Every model of his list had said both: no request left for 19
minutes, and a new reply was answered by the third key. Those two marks are about requests BESIDE a reply (``_storm``,
REJECTED R15); a reply with nothing open is never silent (RULES P2): ``_spent_from`` says from when, ``_spent_due`` which key.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M38, call, ledger, owner, send
from test_1_9_1_5_fan import DAY, start, stats_of
from test_1_9_1_5_race import ALL, fast, setup, spend


def busy(ldg, cs, clk, entries=ALL, times=1):
    """The models say "overloaded" to this reply, on a key each time."""
    for e in entries:
        for k in KEYS[:times]:
            D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, e, k, clk()), domain=GOOGLE)
            clk.advance(1.0)


def answer_with(ldg, cs, clk, leg, kind):
    clk.advance(0.5)
    D.note_refusal(cs, ldg, D.Refusal(kind, leg.entry, leg.key, clk(), free="*", limit=DAY,
                                      retry_after_s=34900.0 if kind == D.DAY_SPENT else None), leg=leg, domain=GOOGLE)


def evening(ldg, clk, cands, stats, cs, minutes=25.0, says=lambda n: D.DAY_SPENT):
    """The reply asks for ``minutes``, every request refused: [(when, model, key)]."""
    asked, t0 = [], clk()
    while clk() - t0 < minutes * 60.0:
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            assert not cs.legs, "one at a time (R15)"
            leg = send(cs, ldg, a)
            asked.append((clk() - t0, a.entry, leg.key))
            answer_with(ldg, cs, clk, leg, says(len(asked)))
        else:
            assert a.do == "wait", a
            clk.advance(max(0.05, a.until - clk()))
    return asked


def longest_silence(asked, minutes=25.0):
    at = [0.0] + [t for t, _e, _k in asked] + [minutes * 60.0]
    return max(b - a for a, b in zip(at, at[1:]))


# ---------------------------------------------------------------------------------------------------- his evening
@pytest.mark.parametrize("times", [1, 4, 14])
def test_every_model_busy_and_every_day_over_is_not_a_silence(times):
    ldg, clk, cands, stats, cs = setup()
    busy(ldg, cs, clk, times=times)
    spend(ldg)
    asked = evening(ldg, clk, cands, stats, cs)
    assert asked and asked[0][0] <= D.SPENT_AGAIN_S + 1.0, asked[:1]
    assert longest_silence(asked) <= D.SPENT_AGAIN_MAX_S + 1.0
    assert {e for _t, e, _k in asked} == set(ALL), "every model of the list has its turn"


def test_it_asks_as_a_new_reply_would():
    """Stop and send again brought his answer in 5 s: the reply that waits must do no worse."""
    counts = []
    for told in (False, True):
        ldg, clk, cands, stats, cs = setup()
        if told:
            busy(ldg, cs, clk)
        spend(ldg)
        counts.append(len(evening(ldg, clk, cands, stats, cs)))
    assert counts[1] == pytest.approx(counts[0], rel=0.1), counts


def test_the_keys_the_race_walked_are_asked_again_too():
    ldg, clk, cands, stats, cs = setup(entries=(H, M38))
    spend(ldg, (H, M38))
    cs.raced_keys = {H: D.DAY_WALK_KEYS, M38: D.DAY_WALK_KEYS}
    a = D.next_action(cs, cands, ldg, stats, clk.advance(D.SPENT_AGAIN_S + 1.0))
    assert (a.do, a.entry, a.why) == ("send", H, D.WHY_AGAIN), a


# ----------------------------------------------------------------------------------------------- and never a burst
def test_a_model_that_says_busy_is_left_alone_for_ten_seconds():
    """The pace of a busy list with quota (``RETRY_CAP_S``), whatever the number of keys."""
    ldg, clk, cands, stats, cs = setup(entries=(H,))
    spend(ldg, (H,))
    asked = evening(ldg, clk, cands, stats, cs, minutes=5.0, says=lambda n: D.MODEL_BUSY)
    gaps = [b[0] - a[0] for a, b in zip(asked, asked[1:])]
    assert len(asked) > 10 and min(gaps) >= D.RETRY_CAP_S, (len(asked), min(gaps))


def test_a_busy_model_does_not_hold_the_others():
    ldg, clk, cands, stats, cs = setup(entries=(H, M38))
    spend(ldg, (H, M38), ago=60.0)
    first = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert first.entry == H
    answer_with(ldg, cs, clk, first, D.MODEL_BUSY)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert (a.do, a.entry, a.why) == ("send", M38, D.WHY_AGAIN), a


def test_one_key_resting_after_its_503_is_asked_when_the_rest_ends():
    """One key, its day over, then "overloaded": the port rests it 30 s. Its next turn is then, not at the hour's end."""
    ldg, clk, cands, stats, cs = setup(entries=(H,), keys=KEYS[:1])
    spend(ldg, (H,), KEYS[:1], ago=60.0)
    leg = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    answer_with(ldg, cs, clk, leg, D.MODEL_BUSY)
    ldg._rests[(KEYS[0], H)] = clk() + 30.0
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "wait" and a.until - clk() <= 30.1, (a, a.until - clk())
    a = D.next_action(cs, cands, ldg, stats, clk.advance(30.2))
    assert (a.do, a.why, a.keys) == ("send", D.WHY_AGAIN, (KEYS[0],)), a


def test_after_an_identical_refusal_it_waits_the_hold_and_no_more():
    """The lock's hold is 40 s and its memory 120 s: awake at 40 s, the reply found nothing it might ask and took the hour."""
    ldg, clk, cands, stats, cs = setup()
    spend(ldg, ago=300.0)
    leg = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    answer_with(ldg, cs, clk, leg, D.IDENTICAL_LOCK)
    told = clk()
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "wait" and a.until - told == pytest.approx(D.LOCK_HOLD_S, abs=0.1), (a, told)
    a = D.next_action(cs, cands, ldg, stats, clk.advance(D.LOCK_HOLD_S + 0.1))
    assert (a.do, a.why) == ("send", D.WHY_AGAIN), a


# ------------------------------------------------------------------------------------------- what does not change
def test_beside_a_silent_reply_a_busy_models_spent_key_still_waits():
    ldg, clk, cands, stats, cs = setup(stats=fast(m38=1.0))
    spend(ldg, (M38,), ago=60.0)
    busy(ldg, cs, clk, (M38,))
    start(cs, ldg, cands, stats)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert (a.entry, a.why) != (M38, D.WHY_AGAIN), a


def test_a_key_nobody_called_free_keeps_its_hour():
    ldg, clk = ledger()
    cands, stats, cs = owner(keys=KEYS[:1], entries=(H,)), stats_of(12.0), call(at=clk(), fan=D.FAN_COPIES)
    busy(ldg, cs, clk, (H,))
    ldg.refused(D.Refusal(D.DAY_SPENT, H, KEYS[0], clk()), "c", GOOGLE)
    a = D.next_action(cs, cands, ldg, stats, clk.advance(60.0))
    assert a.do == "wait" and a.until - clk() > 600.0, a
