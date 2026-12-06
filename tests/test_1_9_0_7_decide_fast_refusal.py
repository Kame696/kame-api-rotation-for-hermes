"""1.9.0.7 (STATE 70): a lead or leg refused within FAST_REFUSAL_S does not count toward the call's copies cap (L5).

The owner's live first turn (checkpoint 69): the main model answered a 503 at +4 s, 3.8 led and stayed silent for
about 47 s, then 3.7 for about 28 s, and 3.6 answered at 100 s. No leg went beside the silent 3.8: the main's refused
request was the call's first Google copy, 3.8 the second, and MAX_COPIES_60S (2) held every leg until 60 s after the
first. A request refused at the door within a few seconds was not a copy the provider worked on; it no longer fills
the cap. The 2 s copy gap, the cap for copies that ran, and the lock rules are unchanged.
"""
from __future__ import annotations

from decide_under_test import D, GOOGLE, H, M37, M38, FakeStats, call, ledger, owner, refuse, send


def _until_send(cs, ldg, cands, stats, limit_s=120.0):
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(a.until - ldg.clock())
    return None


def test_the_live_first_turn_a_fast_503_then_a_silent_model_gets_a_leg_by_about_15_s():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    main = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert main.entry == H
    clk.advance(4.0)
    refuse(cs, ldg, main, D.MODEL_BUSY)                       # the main's 503 at +4 s
    lead = _until_send(cs, ldg, cands, stats)
    assert (lead.entry, lead.role) == (M38, "lead")
    silent = send(cs, ldg, lead)                              # 3.8: silent from here on
    # decisions/0008 (R7): the main's first 503 asks its other key beside 3.8. Refused at the door too (a second 503,
    # as 57% of them on his storm days), it is no copy of the call either, so it holds no leg below
    second = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    assert (second.entry, second.role, second.why) == (H, D.PROBE, D.WHY_SECOND_KEY), second
    clk.advance(1.0)
    refuse(cs, ldg, second, D.MODEL_BUSY)
    leg = _until_send(cs, ldg, cands, stats)
    assert leg is not None and leg.do == "send" and leg.role == "leg", leg
    assert leg.entry not in (H, M38) and leg.entry == M37     # a different, healthy model
    assert clk() - t0 <= 16.0, clk() - t0                     # by about 15 s, not at 60 s
    assert clk() - silent.started_at <= D.COLD_LATE_S + 1e-9


def test_a_slow_refusal_still_fills_the_cap():
    """A copy that ran (refused after FAST_REFUSAL_S) still counts: the cap of B0.3/B0.4 C4 is unchanged for it."""
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    main = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    clk.advance(D.FAST_REFUSAL_S + 10.0)
    refuse(cs, ldg, main, D.MODEL_BUSY)
    send(cs, ldg, _until_send(cs, ldg, cands, stats))
    assert len(cs.copies) == 2
    # decisions/0008 section 7: the main's other key, its first 503 this call, is held by the copy gap only, never by
    # the call's copies, so it goes beside 3.8 at once (his Agent Zero: a 7.4 s 503 held it 60 s, 41 s to the word)
    second = _until_send(cs, ldg, cands, stats)
    assert second is not None and (second.entry, second.role, second.why) == (H, D.PROBE, D.WHY_SECOND_KEY), second
    assert abs(clk() - (t0 + D.FAST_REFUSAL_S + 10.0)) < 1e-9
    send(cs, ldg, second)
    leg = _until_send(cs, ldg, cands, stats)
    # the slow copy still counts: two copies in 60 s hold a leg while the lead is within twice its late point. Once
    # the lead (3.8, cold) is silent past that, the call is stalled and asks on as a lead would (S1, live A/B
    # 2026-12-04), no longer at the 60 s window's end
    assert leg is not None and (leg.role, leg.why) == ("leg", D.WHY_STALL)
    assert abs(clk() - (t0 + D.FAST_REFUSAL_S + 10.0 + D.STALL_LATE_X * D.COLD_LATE_S)) < 1e-9


def test_a_fast_identical_lock_still_counts():
    """An identical-payload 429 is the very risk the cap guards: it counts however fast it came."""
    cs = call(at=1000.0)
    act = D.Action("send", entry=H, role="lead", domain=GOOGLE)
    cs.open(act, "k00", 1000.0)
    cs.refused(D.Refusal(D.IDENTICAL_LOCK, H, "k00", 1001.0))
    assert len(cs.copies) == 1
    cs.open(act, "k01", 1003.0)
    cs.refused(D.Refusal(D.MODEL_BUSY, H, "k01", 1004.0))
    assert len(cs.copies) == 1                                  # the fast 503 left no copy


def test_a_fast_refused_probe_still_counts():
    """A probe is optional: a spent model's keys are not probed one after another inside the window."""
    cs = call(at=1000.0)
    cs.open(D.Action("send", entry=M38, role="probe", domain=GOOGLE), "k02", 1000.0)
    cs.refused(D.Refusal(D.DAY_SPENT, M38, "k02", 1000.5))
    assert len(cs.copies) == 1
