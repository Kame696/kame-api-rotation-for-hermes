"""1.9.1.9: a Reserve is asked only for a trouble of NOW (the owner's real use, 2026-12-29 18:51).

A storm at 13:07 marked five models overloaded. At 18:51 the marks were old and the models only waited to be asked again, but
the first turn counted as empty: the Lite, marked Reserve, answered 7 steps of 7 and the five were never asked.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, FakeStats, VClock
from test_1_9_1_8_turns import A, B, BUSY, L1, L2, M, MUTE, run, world

LITES = (L1, L2)
STORM = world(main=BUSY, a=BUSY, b=BUSY)
HOURS = 5.6 * 3600


def later(now, gap=HOURS):
    """The second reply: a storm marked every model, then ``gap`` seconds passed."""
    return run(None, reserve=LITES, steps=2, worlds=[STORM, now], gap=gap)[1]


def first(sent, *models):
    return min([t for t, e, _r in sent if e in models], default=None)


def test_the_storm_itself_goes_to_the_reserve_once_every_other_refused():
    (won, at), sent = run(STORM, reserve=LITES)[0]
    assert won in LITES and at < 8.0
    assert {M, A, B} <= {e for t, e, _r in sent if t <= first(sent, *LITES)}


def test_marks_hours_old_are_no_trouble_the_main_is_asked_and_answers():
    (won, _at), sent = later(world())
    assert won == M and first(sent, *LITES) is None


def test_marks_hours_old_and_the_main_busy_now_the_others_answer():
    (won, _at), sent = later(world(main=BUSY, a=("ok", 2.0), b=("ok", 2.0)))
    assert won in (A, B) and first(sent, *LITES) is None


@pytest.mark.parametrize("fresh", [True, False], ids=["no mark", "old marks"])
def test_a_silent_main_the_others_are_asked_before_the_reserve(fresh):
    now = world(main=MUTE, a=("ok", 2.0), b=("ok", 2.0))
    (won, at), sent = run(now, reserve=LITES)[0] if fresh else later(now)
    assert won in (A, B) and first(sent, *LITES) is None and at <= 5.0


@pytest.mark.parametrize("fresh", [True, False], ids=["no mark", "old marks"])
def test_everybody_silent_every_other_was_asked_and_the_reserve_leaves_by_five_seconds(fresh):
    now = world(main=MUTE, a=MUTE, b=MUTE)
    (won, at), sent = run(now, reserve=LITES)[0] if fresh else later(now)
    assert won in LITES and first(sent, *LITES) <= 5.1 and at <= 7.0
    assert {M, A, B} <= {e for t, e, _r in sent if t < first(sent, *LITES)}


def test_every_other_refuses_now_the_reserve_does_not_wait_five_seconds_more():
    (won, at), sent = later(STORM)
    assert won in LITES and first(sent, *LITES) <= 5.1
    assert {M, A, B} <= {e for t, e, _r in sent if t <= first(sent, *LITES)}


@pytest.mark.parametrize("old_marks", [False, True])
def test_his_list_six_models_and_the_lite_all_silent(old_marks):
    """Six unmarked models, one Reserve, 14 keys: each of the six is asked once before the Reserve leaves at 5 s."""
    clk = VClock()
    led, names = D.Ledger(clk, clk.wall), ["g:m%d" % i for i in range(6)]
    keys = tuple("k%d" % i for i in range(14))
    stats = FakeStats({e: (18, 20) for e in names + [L1]}, {e: [2.0, 2.5, 3.0, 3.5, 4.0] for e in names + [L1]})
    cands = [D.Candidate(entry=e, domain="d", keys=keys, main=e == names[0], turn=int(e == L1)) for e in names + [L1]]
    if old_marks:
        for e in names:
            led.refused(D.Refusal(D.MODEL_BUSY, e, keys[0], at=clk()), "x", "d", 14)
        clk.advance(HOURS)
    cs, t0, sent = D.CallState(conv="c", started_at=clk(), fan=D.fan_copies(True, False, 3)), clk(), []
    while clk() - t0 < 6 and L1 not in [e for _t, e in sent]:
        act = D.next_action(cs, cands, led, stats, clk())
        if act.do == "send":
            cs.open(act, act.key, clk())
            led.sent(act.entry, act.key, cs.conv, act.domain, at=clk(), role=act.role, bucket=act.bucket, lead=None)
            sent.append((round(clk() - t0, 1), act.entry))
        else:
            clk.advance(max(1e-6, act.until - clk()))
    assert sent[-1][1] == L1 and 4.9 <= sent[-1][0] <= 5.1, sent
    assert {e for _t, e in sent[:-1]} == set(names), sent


@pytest.mark.parametrize("keys", [1, 2, 3])
def test_few_keys_the_others_are_asked_first_and_the_reserve_leaves_by_five_seconds(keys):
    (won, _at), sent = run(world(main=MUTE, a=MUTE, b=MUTE), reserve=LITES, keys=keys)[0]
    assert won in LITES and first(sent, *LITES) <= 5.1, sent
    assert {M, A, B} <= {e for t, e, _r in sent if t < first(sent, *LITES)}, sent
    (won, _at), sent = run(world(main=MUTE, a=("ok", 2.0), b=("ok", 2.0)), reserve=LITES, keys=keys)[0]
    assert won in (A, B) and first(sent, *LITES) is None, sent


#: a reply whose main answered in 4.6 s and left the other two marked overloaded: no silence to remember
TIRED = world(main=("ok", 4.6), a=BUSY, b=BUSY)


def test_most_refuse_and_the_main_is_silent_the_reserve_waits_the_time_the_main_usually_takes():
    """``_opens_at`` (``_most_in_trouble``, ``_left``): sooner than 5 s, never before a good model had its usual time (3.3 s)."""
    now = world(main=MUTE, a=BUSY, b=BUSY)
    (won, at), sent = run(None, reserve=LITES, steps=2, worlds=[TIRED, now])[1]
    assert won in LITES and 3.2 <= first(sent, *LITES) <= 3.6 and at < 5.2, sent


def test_most_refuse_and_a_good_main_answers_in_its_usual_time_the_reserve_is_not_asked():
    """His Agent Zero, 2026-12-29 20:27: two good models, four overloaded; the Reserve answered 7 steps of 7."""
    (won, _at), sent = run(None, reserve=LITES, steps=2, worlds=[TIRED, world(main=("ok", 2.8), a=BUSY, b=BUSY)])[1]
    assert won == M and first(sent, *LITES) is None, sent


def test_right_after_a_reply_where_all_failed_for_five_seconds_the_reserve_starts_the_next():
    """The two above began with such a reply until 2026-12-30, and wanted the usual time (3.3 s) after it too. Live that day it
    was the storm itself (15 steps of 32) and cost 3 s of every one: ``test_1_9_1_9_reserve_remembers.py``. From the owner's word of
    16:52 on nothing is waited: a main that is back is heard beside it, and leads the reply after."""
    storm = world(main=MUTE, a=BUSY, b=BUSY)
    (won, at), sent = run(None, reserve=LITES, steps=2, worlds=[storm, storm])[1]
    assert won in LITES and first(sent, *LITES) == 0.0 and at < 2.0, sent
    back = world(main=("ok", 2.8), a=BUSY, b=BUSY)
    _one, two, three = run(None, reserve=LITES, steps=3, worlds=[storm, back, back], hear=True)
    assert two[0][0] in LITES and three[0][0] == M and first(three[1], *LITES) is None, (two, three)
