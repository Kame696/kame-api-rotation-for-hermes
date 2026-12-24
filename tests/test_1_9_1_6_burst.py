"""1.9.1.6, section 3: a burst of copies left before the first of them could teach anything.

The owner's Agent Zero, 2026-12-21, a Google storm: 13 requests to one model in 1.1 s; its first refusal took 2.2 s; 11 were
refused, each one of the day's twenty. ``_storm`` acts on a refusal, and copies leave 0.1 s apart, so none had arrived. His
refusals take 1.0 to 3.5 s (median) to arrive, and held to three silent requests of one model for 3 s, 15% of his extra
requests would have stayed in, 6% of those winners (research/1.9.1.6/copies_and_refusal_times.py). Another model is asked
in the meantime as always. The core is one file in both ports (guard G5).
"""
from __future__ import annotations

from collections import Counter

from decide_under_test import D, GOOGLE, H, M36, M38

from test_1_9_1_5_fan import JUMPY, ends_in, play, setup, start, stats_of

MANY = tuple(f"key:{i:02d}" for i in range(14))


def a_day_with_plenty(cross=False):
    """The day ends in half an hour with most of it left: the race may spend, which is when it burst."""
    ldg, clk, cands, stats, cs = setup(JUMPY, keys=MANY, marks=False, cross=cross)
    ends_in(ldg, 0.5, keys=MANY, entries=(H, M38, M36) if cross else (H,))
    lead = start(cs, ldg, cands, stats)
    return ldg, clk, cands, stats, cs, lead


def to(asked, entry, before):
    return [t for t, e, _role, _k in asked if e == entry and t < before]


def test_three_silent_requests_of_one_model_are_enough_for_a_while():
    ldg, _clk, cands, stats, cs, _lead = a_day_with_plenty()
    asked = play(cs, ldg, cands, stats, 12.0)
    leaves = [0.0] + to(asked, H, 12.0)
    for t in leaves:
        assert sum(1 for x in leaves if t <= x < t + D.COPIES_HEAR_S) <= D.COPIES_UNHEARD, leaves
    assert len(leaves) > D.COPIES_UNHEARD, "after a while with nothing heard it asks again"


def test_the_first_refusal_teaches_the_next_copies():
    """Refused busy at 2.2 s, as his: with two of them still silent, no other copy of that model leaves."""
    ldg, clk, cands, stats, cs, lead = a_day_with_plenty()
    play(cs, ldg, cands, stats, 2.2)
    refusal = D.Refusal(D.MODEL_BUSY, H, lead.key, clk())
    D.note_refusal(cs, ldg, refusal, leg=lead, domain=GOOGLE)
    assert not to(play(cs, ldg, cands, stats, 20.0), H, 20.0)


def test_a_key_that_is_only_spent_leaves_its_place_to_the_next():
    """A refusal of one key's day says something of that key: another key is asked at once, as before."""
    ldg, clk, cands, stats, cs, _lead = a_day_with_plenty()
    play(cs, ldg, cands, stats, 1.0)
    copy = next(x for x in cs.legs if x.role == D.FAN)
    D.note_refusal(cs, ldg, D.Refusal(D.DAY_SPENT, H, copy.key, clk(), free="*", limit=20), leg=copy, domain=GOOGLE)
    assert to(play(cs, ldg, cands, stats, 0.5), H, 0.5)


def test_the_other_models_are_asked_meanwhile():
    ldg, _clk, cands, _stats, cs, _lead = a_day_with_plenty(cross=True)
    stats = stats_of(JUMPY, others_s=3.0)
    first = Counter(e for t, e, _r, _k in play(cs, ldg, cands, stats, D.COPIES_HEAR_S) if t < D.COPIES_HEAR_S)
    assert first[H] <= D.COPIES_UNHEARD - 1 and first[M38] + first[M36] >= 1, first
