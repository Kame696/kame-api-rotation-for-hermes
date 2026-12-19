"""1.9.1.5 (owner points 139, 151): a silent leader gets a quicker model of the user's list sooner, on free keys.

A model whose usual first word is at most half the leader's has joined at its own usual first word since 1.9.0.4, whatever
the 10% share says. One that is quicker by less waited for the leader's tail trigger. On keys its provider called free
(the fan's marks: no bill grows) it joins once the leader has been silent for twice the quicker model's usual time.
No model is named in the code: any provider, by learned speed. With no quicker model, or on keys nobody called free,
nothing is added.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M36, M37, M38, FakeStats, call, ledger, owner, send

QUICK = "gemini:any-quicker-model"


def _cands(**kw):
    return owner(entries=(H, M38, M37, M36, QUICK), **kw)


def _share_spent(ldg, entry=H, calls=40):
    """The owner's day: the leader's 10% of extra requests is already used."""
    for n in range(calls):
        ldg.sent(entry, "k14", f"past-{n}", GOOGLE, at=ldg.clock() - 5000.0 + n)
        if n % 4 == 0:
            ldg.sent(M36, "k13", f"past-{n}", GOOGLE, at=ldg.clock() - 4999.5 + n, role=D.LEG, lead=entry)
    assert not ldg.leg_budget_ok(entry)


def _told_free(ldg, entry=QUICK):
    for k in KEYS:
        ldg.refused(D.Refusal(D.DAY_SPENT, entry, k, ldg.clock() - 7200.0, free="*", limit=500), "old", GOOGLE)


def _stats(main_s, quick_s=2.0, others_s=17.0):
    words = {QUICK: [quick_s] * 10, M38: [others_s] * 10, M37: [others_s] * 10, M36: [others_s] * 10}
    if main_s is not None:
        words[H] = [main_s] * 10
    return FakeStats(words=words, rates={e: (10, 10) for e in words})


def _second(main_s, free=True, fan=0, sign_at=None, quick_s=2.0, limit_s=60.0):
    """The second request of a reply whose first one stays silent: (seconds, model, why)."""
    ldg, clk = ledger()
    _share_spent(ldg)
    if free:
        _told_free(ldg)
    cs, cands, stats, t0 = call(at=clk(), fan=fan), _cands(), _stats(main_s, quick_s), clk()
    leg = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    while clk() - t0 < limit_s:
        if sign_at is not None and clk() - t0 >= sign_at:
            cs.sign(leg.entry, leg.key, clk(), leg=leg)
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            return round(clk() - t0, 3), a.entry, a.why
        step = min(a.until, t0 + limit_s)
        if sign_at is not None and clk() - t0 < sign_at:
            step = min(step, t0 + sign_at)
        clk.advance(step - clk())
    return None


@pytest.mark.parametrize("free", [True, False])
@pytest.mark.parametrize("main_s", [14.6, 4.0, None])
def test_a_model_twice_as_quick_joins_at_its_own_usual_time_as_before(main_s, free):
    assert _second(main_s, free) == (2.0, QUICK, D.WHY_SPEED)


def test_a_model_quicker_by_less_joins_at_twice_its_usual_time_on_free_keys():
    assert _second(3.0) == (4.0, QUICK, D.WHY_SPEED)


def test_on_keys_nobody_called_free_it_waits_as_before():
    """1.9.1.4's own times, run on its core: the share is spent, so the trigger at 6 s is held until the stall point."""
    assert _second(3.0, free=False) == (18.0, QUICK, D.WHY_STALL)


def test_a_slower_model_adds_nothing():
    at, _entry, why = _second(1.0, limit_s=300.0)
    assert why != D.WHY_SPEED and at >= 2.0 * D.LATE_MIN_S


def test_a_reply_that_started_to_speak_gets_no_extra_request():
    assert _second(3.0, sign_at=1.0) is None


def test_a_quick_model_that_leads_a_storm_and_hangs_gets_a_copy_in_seconds():
    """The main is busy, the quick model leads: 4 s of its silence is late for it, and its free keys carry a copy."""
    ldg, clk = ledger()
    _told_free(ldg)
    for e in (H, M38, M37, M36):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k14", clk() - 1.0), "other", GOOGLE)
    cs, cands, stats = call(at=clk(), fan=4), _cands(), _stats(14.6)
    lead = D.next_action(cs, cands, ldg, stats, clk())
    assert lead.entry == QUICK
    send(cs, ldg, lead)
    t0 = clk()
    while True:
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            break
        clk.advance(a.until - clk())
    assert (clk() - t0, a.entry, a.role) == (4.0, QUICK, D.FAN) and a.key != lead.key
