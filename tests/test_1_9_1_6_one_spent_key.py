"""1.9.1.6: one key whose day is over does not leave the reply alone on the next key of the same model.

The owner's Hermes, 2026-12-23 09:48:55, "como estao as minhas chaves?": the main's first key was refused for its day after
0.6 s and the reply went on to the main's next key, which stayed silent. Every other model was marked busy. The first request
beside it left 45 s later, though twelve more keys of the main were free: the race left out a model refused for its day on the
reply's own path, for D1 walks that one; but D1 walks it only while no request to it is out. A copy refused for the day never
closed the race to its model (test_1_9_1_5_race, "costs its model no place"). One core in both ports (guard G5).
"""
from __future__ import annotations

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, send

from test_1_9_1_5_fan import DAY, stats_of
from test_1_9_1_5_race import setup, start

REST = (M38, M37, M36, M35)


def the_reply(spent=1, keys=KEYS, seconds=60.0, first_word=5.0, over=0):
    """The 09:48 reply: the main's first ``spent`` requests are refused for the day after 0.6 s, its later ones stay silent,
    every request to another model is refused busy after 0.7 s. ``over`` keys of the main were over before it began. The main's
    requests, (seconds after the start, role, key)."""
    stats = stats_of(first_word, 5.0)
    stats.rates = {H: (7, 10), **{e: (0, 7) for e in REST}}
    ldg, clk, cands, stats, cs = setup(stats=stats, keys=keys)
    for e in REST:
        for k in keys[-2:]:
            ldg.refused(D.Refusal(D.MODEL_BUSY, e, k, clk() - 60.0), "before", GOOGLE)
        assert ldg.model_state(e)["state"] == "busy"
    for k in keys[:over]:
        ldg.refused(D.Refusal(D.DAY_SPENT, H, k, clk() - 60.0, free="*", limit=DAY, retry_after_s=68000.0), "before", GOOGLE)
    began, mains = clk(), []
    lead = start(cs, ldg, cands, stats)
    assert lead.entry == H
    mains.append(lead)
    while clk() < began + seconds:
        for leg in list(cs.legs):
            age = clk() - leg.started_at
            if leg.entry != H and age >= 0.7 - 1e-6:
                D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, leg.entry, leg.key, clk()), leg=leg, domain=GOOGLE)
            elif any(leg is x for x in mains[:spent]) and age >= 0.6 - 1e-6:
                D.note_refusal(cs, ldg, D.Refusal(D.DAY_SPENT, H, leg.key, clk(), free="*", limit=DAY,
                                                  retry_after_s=68000.0), leg=leg, domain=GOOGLE)
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            leg = send(cs, ldg, a)
            if leg.entry == H:
                mains.append(leg)
        else:
            clk.advance(min(max(a.until - clk(), 0.01), 0.1))
    return [(round(x.started_at - began, 1), x.role, x.key) for x in mains]


def test_the_next_key_does_not_wait_alone():
    first, second, *beside = the_reply()
    assert second[0] <= 1.5, "the main's next key at once, as before"
    assert beside and beside[0][0] - second[0] <= 15.0, (first, second, beside)
    assert len({k for _t, _r, k in (first, second, *beside)}) == 2 + len(beside), "each on a key of its own"


def test_as_soon_as_when_the_key_was_over_before_the_reply():
    """The same day left, so the same price: a refusal inside the reply costs its own 0.6 s and no company."""
    before, inside = the_reply(spent=0, over=1), the_reply()
    assert abs((inside[2][0] - inside[1][0]) - (before[1][0] - before[0][0])) <= 0.3, (before, inside)


def test_the_last_free_key_is_not_spent_on_company():
    """L2's: a key answers one request at a time."""
    assert len(the_reply(keys=KEYS[:3])) <= 3
