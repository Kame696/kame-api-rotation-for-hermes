"""1.9.1.6: the model that mostly answers is not left out for a minute while the reply hangs on one that mostly refuses.

The owner's Hermes, 2026-12-23 09:59:21, a new chat's first message in a storm: the main was refused on two keys within 4 s,
every other model was refused too, and one request to a model that mostly refuses stayed silent. The main, busy twice, was due
60 s after its last refusal (PROBE_S); asked then, it answered in 10.6 s. With no request open the core asks again within
RETRY_CAP_S; one silent request to a poor model was enough to lose that. Ten of his 393 steps since 12-20 had it, 20 to 76 s
each (research/1.9.1.6/best_model_left_out_2026_12_23.py). Asked within five minutes of a refusal, a model that mostly answers
refused again about three times in ten, one that mostly refuses 75 to 97 in a hundred (storm_rate_2026_12_23.py): so only the
first kind comes back early. One core in both ports (guard G5).
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M35, M36, M37, M38, send

from test_1_9_1_5_fan import stats_of, used
from test_1_9_1_5_race import setup, start

REST = (M38, M37, M36, M35)
LATER = 2 * D.RETRY_CAP_S      # the times before this rule: 29 to 60 s in these scenes


def the_storm(main=(7, 10), silent=(0, 7), refusals=2, seconds=70.0, **kw):
    """The 09:59 reply: the main's first ``refusals`` requests and every request to the others are refused after 1 s, but the
    first to 3.7, slow by habit, which stays silent as does the main's next. The day is two requests a key old, as his was: a
    request beside the reply is dear. The main's next one: (seconds after its last refusal, the request, the silent one)."""
    stats = stats_of(5.0, 5.0)
    stats.words[M37] = [40.0] * 10
    stats.rates = {H: main, **{e: (0, 7) for e in REST}, M37: silent}
    ldg, clk, cands, stats, cs = setup(stats=stats, hours=19.0, **kw)
    used(ldg, 2)
    end, mains, quiet, told = clk() + seconds, [], None, clk()
    lead = start(cs, ldg, cands, stats)
    assert lead.entry == H
    mains.append(lead)
    while clk() < end:
        for leg in list(cs.legs):
            if leg.entry == M37 and quiet is None:
                quiet = leg
            if leg is quiet or any(leg is x for x in mains[refusals:]) or clk() - leg.started_at < 1.0 - 1e-6:
                continue
            D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, leg.entry, leg.key, clk()), leg=leg, domain=GOOGLE)
            told = clk() if leg.entry == H else told
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            leg = send(cs, ldg, a)
            if leg.entry == H:
                mains.append(leg)
                if len(mains) == refusals + 1:
                    return round(clk() - told, 1), leg, quiet
        else:
            clk.advance(min(max(a.until - clk(), 0.01), 0.1))
    return None, None, quiet


def test_it_is_asked_again_as_soon_as_with_nothing_open():
    after, leg, quiet = the_storm()
    assert quiet is not None, "the reply hangs on one silent request"
    assert after is not None and after <= D.RETRY_CAP_S + 1.0, after
    assert leg.role == D.PROBE, "heard to its end, as any busy model asked again"


@pytest.mark.parametrize("main", [(3, 10), (0, 7), (0, 0)])
def test_one_that_mostly_refuses_or_that_nobody_knows_keeps_its_clock(main):
    """Its next refusal is nearly sure: 75 to 97 in a hundred."""
    after, _leg, _quiet = the_storm(main=main)
    assert after is None or after > LATER, after


def test_beside_a_model_that_mostly_answers_nothing_changes():
    """The reply already waits on a good one."""
    after, _leg, _quiet = the_storm(silent=(8, 10))
    assert after is None or after > LATER, after


def test_whoever_turned_the_extra_requests_off_keeps_the_old_clock():
    after, _leg, _quiet = the_storm(fan=0)
    assert after is None or after > LATER, after
