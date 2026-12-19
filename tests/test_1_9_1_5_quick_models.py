"""1.9.1.5 (owner points 160, 161): the quick models of the user's list.

His weather request of 12-17 waited 104 of its 120 s for the first word, four times, with one model asked at a time. Two
Flash models that are not lite answered in 1-4 s in the same minutes his six were refused or silent for 10-60 s
(hermes/research/1.9.1.5, quick1.jsonl). Whole tasks through this core on those waits (task_sim.py): 170 s of waiting with
1.9.1.3 and his list, 70 with the fan, 9 with a quick model at the end of the list. What that takes of the core:

 - Among models that usually speak within QUICK_S the list's order stands: the user's smartest of those that answer now.
 - Beside a leader at least twice as slow a quick model leaves with the request itself, and the leader's copies wait.
 - A model of the list nobody has timed is asked beside a silent reply: it was asked last, so it was never timed.

All on keys the provider itself called free, and nothing of it holds back what the reply would have asked anyway (R17).
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, owner, send
from test_1_9_1_5_fan import play, told_free, used

SLOW = 17.0


def stats_of(rates=None, **usual):
    """Usual first words by model (``h``, ``m38`` ...); SLOW when not named, ``None`` never timed."""
    names = {"h": H, "m38": M38, "m37": M37, "m36": M36, "m35": M35}
    words = {e: [usual.get(n, SLOW)] * 10 for n, e in names.items() if usual.get(n, SLOW) is not None}
    good = {e: (10, 10) for e in words}
    return FakeStats(words=words, rates={**good, **(rates or {})})


def setup(stats, marks=True, fan=D.FAN_COPIES, keys=KEYS):
    ldg, clk = ledger()
    if marks:
        told_free(ldg, keys)
        for e in (M38, M37, M36, M35):
            told_free(ldg, keys, entries=(e,))
    cs, cands = call(at=clk(), fan=fan), owner(keys=keys)
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    return ldg, clk, cands, cs, lead


def order(stats, ldg=None, clk=None):
    if ldg is None or clk is None:
        ldg, clk = ledger()
    return [c.entry for c, why in D.rank(owner(), ldg, stats, clk()) if why in D.USABLE]


# ------------------------------------------------------------------------------------------------- the list's order
def test_among_quick_models_the_list_order_stands():
    assert order(stats_of(m38=3.5, m37=2.0, m36=1.0)) == [H, M38, M37, M36, M35]


def test_a_slower_model_goes_by_its_speed_behind_the_quick_ones():
    assert order(stats_of(m38=5.0, m37=4.5, m36=3.9, m35=1.0)) == [H, M36, M35, M37, M38]


def test_a_quick_model_that_keeps_failing_is_still_last():
    assert order(stats_of(m38=1.0, m37=9.0, rates={M38: (1, 10)})) == [H, M37, M36, M35, M38]


# ------------------------------------------------------------------------------- it leaves with the request
def test_a_quick_model_leaves_with_a_slow_main():
    stats = stats_of(h=12.0, m35=2.4)
    ldg, _clk, cands, cs, _lead = setup(stats)
    asked = play(cs, ldg, cands, stats, 4.9)
    assert asked[0][:3] == (0.0, M35, D.LEG), asked
    assert [(t, e) for t, e, role, _k in asked if role == D.FAN] == [(4.8, M35)] * 4, \
        "the copies wait while the model about to speak is not late, and then they are its own"
    assert len({k for _t, _e, _r, k in asked}) == len(asked), "every request on a key of its own"


@pytest.mark.parametrize("why, kw, usual, at", [
    ("keys nobody called free", {"marks": False}, 12.0, 2.4),
    ("a call that sends no copies", {"fan": 0}, 12.0, 2.4),
    ("a main that is not twice as slow", {}, 4.0, 4.8),
])
def test_else_it_joins_when_it_did(why, kw, usual, at):
    stats = stats_of(h=usual, m35=2.4)
    ldg, _clk, cands, cs, _lead = setup(stats, **kw)
    asked = play(cs, ldg, cands, stats, 9.0)
    assert next(t for t, e, r, _k in asked if e == M35 and r == D.LEG) == at, (why, asked)


def test_a_quick_model_that_often_fails_holds_nothing():
    stats = stats_of(h=12.0, m35=2.4, rates={M35: (6, 10)})
    ldg, _clk, cands, cs, _lead = setup(stats)
    asked = play(cs, ldg, cands, stats, 1.0)
    assert [a[1:3] for a in asked] == [(M35, D.LEG), (M35, D.FAN), (M35, D.FAN)], asked      # still the first to speak


def test_refused_at_once_it_is_replaced_and_the_copies_leave():
    stats = stats_of(h=12.0, m35=2.4)
    ldg, clk, cands, cs, _lead = setup(stats)
    quick = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert quick.entry == M35
    clk.advance(0.5)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, M35, quick.key, clk()), leg=quick, domain=GOOGLE)
    asked = play(cs, ldg, cands, stats, 0.1)
    assert asked[0][2] == D.LEG and asked[0][1] not in (H, M35), asked
    assert [e for _t, e, r, _k in asked if r == D.FAN] == [M35, M35], asked      # one 503 is sporadic (R7), two a storm


def test_once_it_won_it_leads_and_the_main_is_asked_again_later():
    stats = stats_of(h=12.0, m35=2.4)
    ldg, clk, cands, cs, _lead = setup(stats)
    quick = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    D.note_win(cs, cands, ldg, stats, M35, quick.key, clk.advance(2.4))
    assert order(stats, ldg, clk)[:2] == [M35, H]
    clk.advance(D.SLOW_S[0] + 1.0)
    assert order(stats, ldg, clk)[0] == H


def test_the_smartest_quick_model_is_the_one_that_leaves():
    """3.7 usually speaks at 3 s and 3.5 at 1: his list has 3.7 first."""
    stats = stats_of(h=12.0, m37=3.0, m35=1.0)
    ldg, _clk, cands, cs, _lead = setup(stats)
    assert play(cs, ldg, cands, stats, 0.5)[0][1] == M37


# ------------------------------------------------------------------------------- a model nobody has timed
def tries(asked):
    return [(t, e) for t, e, r, _k in asked if r == D.FAN and e == M35]


def test_a_model_never_timed_is_asked_beside_a_silent_reply():
    stats = stats_of(h=12.0, m35=None)
    ldg, _clk, cands, cs, _lead = setup(stats)
    asked = play(cs, ldg, cands, stats, 40.0)
    assert tries(asked) == [(2.0, M35)], asked
    leg = next(x for x in cs.legs if x.why == D.WHY_TRY)
    assert leg.copy and leg.asked_at == leg.started_at, "it is timed from its own start"


def test_the_try_moves_nobody_else():
    """The reply's other requests leave when they did with that model known to be slow (R17)."""
    times = []
    for m35 in (SLOW, None):
        stats = stats_of(h=12.0, m35=m35)
        ldg, _clk, cands, cs, _lead = setup(stats)
        times.append([(t, r) for t, e, r, _k in play(cs, ldg, cands, stats, 40.0) if e in (M38, M37, M36)])
    assert times[0] and times[0] == times[1]


def test_a_quick_leader_is_given_its_time_before_a_try():
    """It speaks at 3 s: a try at 2 s would be one request more for nothing on every reply."""
    stats = stats_of(h=3.0, m35=None)
    ldg, _clk, cands, cs, _lead = setup(stats)
    assert tries(play(cs, ldg, cands, stats, 10.0)) == [(6.0, M35)]


@pytest.mark.parametrize("why, kw, usual", [
    ("a quick model is in the list", {}, {"m36": 2.0}),
    ("it failed lately", {}, {"rates": {M35: (0, 1)}}),
    ("keys nobody called free", {"marks": False}, {}),
    ("a small pool", {"keys": KEYS[:3]}, {}),
    ("a call that sends no copies", {"fan": 0}, {}),
])
def test_when_it_is_not_tried(why, kw, usual):
    stats = stats_of(h=12.0, m35=None, **usual)
    ldg, _clk, cands, cs, _lead = setup(stats, **kw)
    assert not tries(play(cs, ldg, cands, stats, 30.0)), why


def test_its_refusal_is_its_models_alone():
    stats = stats_of(h=12.0, m35=None)
    ldg, clk, cands, cs, _lead = setup(stats)
    play(cs, ldg, cands, stats, 2.5)
    leg = next(x for x in cs.legs if x.why == D.WHY_TRY)
    assert D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, M35, leg.key, clk()), leg=leg, domain=GOOGLE)
    assert ldg.model_state(M35)["state"] == "busy" and ldg.model_state(H)["state"] == "ok"
    assert all(r == D.FAN and e == H for _t, e, r, _k in play(cs, ldg, cands, stats, 2.0)), "nothing replaces it"


def test_a_try_that_answers_first_leads_the_next_reply():
    stats = stats_of(h=12.0, m35=None)
    ldg, clk, cands, cs, _lead = setup(stats)
    play(cs, ldg, cands, stats, 2.5)
    leg = next(x for x in cs.legs if x.why == D.WHY_TRY)
    D.note_win(cs, cands, ldg, stats, M35, leg.key, clk.advance(1.5))
    assert order(stats, ldg, clk)[0] == M35


# ------------------------------------------------------------------------------------- the quick model's own day
@pytest.mark.parametrize("sent, times", [(0, [0.0, 0.0, 4.0, 4.0, 8.0, 8.0]), (12, [6.0, 10.0])])
def test_past_half_its_day_a_quick_model_is_copied_only_when_late(sent, times):
    """A copy at once saves a third of a second on a model that speaks at 3 s, and spends its day twice as fast."""
    stats = stats_of(h=3.0)
    ldg, clk = ledger()
    told_free(ldg)
    used(ldg, sent)
    cs, cands = call(at=clk(), fan=D.FAN_COPIES), owner()
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert [t for t, e, r, _k in play(cs, ldg, cands, stats, 13.0) if r == D.FAN and e == H] == times
