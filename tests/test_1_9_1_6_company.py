"""1.9.1.6 (owner points 243, 244): the reply leaves with company when the day has room for it.

His Agent Zero, 2026-12-23 08:09-08:31: 8 of the 10 seconds of a step were the winning request's own silence, and the first request
beside it left 7 to 13 s in (``hermes/research/1.9.1.6/a0_step_anatomy.py``). Asked at Google in the same minutes, two requests from the
start brought the first word in 5.3 s on average, a second one after 5 s in 6.8 (``second_draw_probe.py``, ``second_draw_policy.py``).

So while the list has twice what a busy day still asks, and the reply's model is late one time in ten, a request
leaves with it (COMPANY of them at three times): another model first, then another key. What a day leaves unused is worth nothing at its end.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, owner
from test_1_9_1_5_fan import ends_in, play, start, used

ALL = (H, M38, M37, M36, M35)
#: A slow hour: usually 5 to 7 s, one reply in ten far later (hydrogen and helium in his Agent Zero).
SLOW = [4.0, 4.0, 5.0, 5.0, 6.0, 6.0, 7.0, 8.0, 14.0, 25.0]


def scene(main=SLOW, second=SLOW, others=(40.0,) * 10, hours=10.0, fan=D.FAN_COPIES, spent=0, marks=True, rates=None, **kw):
    ldg, clk = ledger()
    if marks:
        ends_in(ldg, hours, KEYS, ALL)
    for e in ALL:
        used(ldg, spent, entry=e)
    words = {H: main, M38: second, M37: others, M36: others, M35: others}
    stats = FakeStats(words={e: list(w) for e, w in words.items() if w}, rates=rates or {e: (10, 10) for e in ALL})
    cands, cs = owner(keys=KEYS, entries=ALL), call(at=clk(), fan=fan, **kw)
    start(cs, ldg, cands, stats)
    return ldg, clk, cands, stats, cs


def at_once(*args, **kw):
    ldg, _clk, cands, stats, cs = scene(*args, **kw)
    return [(e, role) for t, e, role, _k in play(cs, ldg, cands, stats, 0.5)], cs


def test_with_room_in_the_day_the_reply_leaves_with_another_model_and_another_key():
    asked, cs = at_once()
    assert asked == [(M38, D.FAN), (H, D.FAN)], asked
    assert len({x.key for x in cs.legs if x.entry == H}) == 2, "each on a key of its own"


def test_with_less_room_one_leaves_with_it_and_the_other_model_goes_first():
    """Two keys in five gone and twenty hours left: 900 requests for 300 replies is three times, 700 is twice."""
    assert at_once(hours=23.0, spent=10)[0] == [(M38, D.FAN)]


def test_few_keys_keep_their_day():
    """Three keys on five models, a day just begun: 300 requests, what a busy day's replies ask."""
    ldg, _clk = ledger()
    ends_in(ldg, 23.0, KEYS[:3], ALL)
    stats = FakeStats(words={e: list(SLOW) for e in ALL}, rates={e: (10, 10) for e in ALL})
    assert D._company(owner(keys=KEYS[:3], entries=ALL), ldg, stats)[0] <= 0


def test_a_model_the_others_need_not_wait_for_keeps_its_own_day():
    """Under FAN_PURSE of its day a model gives none of it to the company, however much the others have."""
    ldg, clk = ledger()
    ends_in(ldg, 10.0, KEYS, ALL)
    used(ldg, 15, entry=M38)
    stats = FakeStats(words={e: list(SLOW) for e in ALL}, rates={e: (10, 10) for e in ALL})
    number, room = D._company(owner(keys=KEYS, entries=ALL), ldg, stats)
    assert number == D.COMPANY and M38 not in room and H in room


def test_the_company_never_holds_a_place_of_the_next_model():
    _asked, cs = at_once()
    assert len(cs.own_legs()) == 1


def test_a_day_the_replies_still_need_is_kept():
    """Seventeen of each key's twenty are gone and ten hours are left: the replies come first."""
    assert at_once(spent=17)[0] == []


def test_a_main_that_is_never_late_goes_alone():
    assert at_once(main=[5.0] * 10)[0] == []


@pytest.mark.parametrize("why, kw", [
    ("extra requests turned off", {"fan": 0}),
    ("keys nobody called free: a bill would grow", {"marks": False}),
])
def test_when_it_goes_as_before(why, kw):
    assert at_once(**kw)[0] == [], why


def test_with_models_nobody_has_timed_the_old_rule_decides(monkeypatch):
    new_user = {"main": None, "second": None, "others": None}
    now = at_once(**new_user)[0]
    monkeypatch.setattr(D, "COMPANY", 0)
    assert now == at_once(**new_user)[0]


def test_a_model_that_mostly_refuses_is_no_company_and_no_room():
    rates = {e: (1, 10) for e in ALL}
    rates[H] = (10, 10)
    asked, _cs = at_once(rates=rates)
    assert M38 not in [e for e, _r in asked], asked


def test_company_refused_as_overloaded_brings_no_burst_of_the_same_model():
    ldg, clk, cands, stats, cs = scene()
    play(cs, ldg, cands, stats, 0.5)
    copy = next(x for x in cs.legs if x.entry == H and x.role == D.FAN)
    r = D.Refusal(D.MODEL_BUSY, H, copy.key, clk())
    cs.refused(r)
    ldg.refused(r, "t", GOOGLE)
    later = play(cs, ldg, cands, stats, 3.0)
    assert H not in [e for _t, e, _r, _k in later], later


def test_a_very_big_prompt_still_goes_one_at_a_time():
    assert at_once(tokens=D.FAN_BIG_TOKENS)[0] == []
