"""1.9.0.7 S1, the stalled call (MECHANISMS M6, decisions/0005): the owner's live A/B of 2026-12-04, his keys and list.

In Google's storm the main answered a 503 at once, then 3.8 and 3.7 said nothing for 120 s (the A/B client's timeout)
while 3.6 answered in about 1 s: the new build's first word came at 123.2 s, 1.9.0.6's at 48.7 s, 1.9.0.4's at 10.0 s.
L2 wanted the third model at 24 s, but L6 (a fresh leader's one charged leg), L5 (the call's two Google copies in 60 s)
and then L8 (the main's probe took the third slot) held it until a hung request ended. The same shape was seen live in
checkpoint 69 (3.8 silent 47 s, 3.7 28 s, 3.6 answered at 100 s; test_1_9_0_7_decide_fast_refusal).

S1: a streaming call whose every open leg is silent past twice its own late point (STALL_LATE_X x L2's ``late_s``) asks
its next model as a lead is asked (L1): held only by the per-model copy gap and the lock, never by L5's count of the
call's own copies, L6 (spare, share) or L8. At most MAX_STALL_LEGS such legs per call (one until decisions/0008, now
three, each once every open leg, the newest stall leg too, is silent past that point), and never into a domain
that refused the conversation's copies as identical in the last LOCK_MEMORY_S (it would renew the lock). Nothing is
cut (L7, REJECTED R3); a call that does not stream is never stalled (its silence is its whole answer being written).
The bounds come from the simulator (decisions/0005): at 1x the late point S1 lost an answer and spent 25% more."""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M35, M36, M37, M38, OTHER, FakeStats, call, ledger, other, owner, \
    refuse, send


def _until_send(cs, ldg, cands, stats, limit_s=300.0, step=None):
    """Follow the core's waits until it sends (None past the limit). ``step``: look again at least this often, as
    both ports do (they ask the core again every second)."""
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(min(a.until - ldg.clock(), step) if step else a.until - ldg.clock())
    return None


def _history(ldg, entry=H, calls=40):
    """Past lead calls of ``entry`` (long ago, another conversation): room for legs under the 10% share."""
    for n in range(calls):
        ldg.sent(entry, "k14", f"past-{n}", GOOGLE, at=ldg.clock() - 5000.0 + n)


def _hung_main_then_walk(cs, ldg, cands, stats, t0, limit_s=300.0):
    """The main leads and never says a word; every later send is noted, (seconds after t0, model, why)."""
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, ldg.clock()))
    asked = []
    while True:
        a = _until_send(cs, ldg, cands, stats, limit_s=limit_s)
        if a is None:
            return asked
        asked.append((round(ldg.clock() - t0, 6), a.entry, a.why))
        send(cs, ldg, a)


def test_the_live_storm_asks_the_third_model_at_twice_the_late_point_not_after_a_hung_request_ends():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    main = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert main.entry == H
    clk.advance(1.0)
    refuse(cs, ldg, main, D.MODEL_BUSY)                      # the main's 503, 1 s after the call's start
    lead = _until_send(cs, ldg, cands, stats)
    assert (lead.entry, lead.role) == (M38, "lead")
    hung38 = send(cs, ldg, lead)                              # 3.8: never a word
    # decisions/0008 (R7): the main's first 503 asks its other key beside 3.8; in this storm it is refused too (a
    # second 503: the walk goes on as before)
    second = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    assert (second.entry, second.role, second.why) == (H, D.PROBE, D.WHY_SECOND_KEY), second
    clk.advance(1.0)
    refuse(cs, ldg, second, D.MODEL_BUSY)
    a = _until_send(cs, ldg, cands, stats)
    assert (a.entry, a.role, a.why) == (M37, "leg", "trigger")
    assert clk() - hung38.started_at == pytest.approx(D.COLD_LATE_S)
    hung37 = send(cs, ldg, a)                                 # 3.7: never a word
    b = _until_send(cs, ldg, cands, stats)
    # before S1: the main's probe at 61 s (L5), and 3.6 only once a hung request ended (121.6 s live)
    assert (b.entry, b.role, b.why) == (M36, "leg", D.WHY_STALL), b
    assert clk() - hung37.started_at == pytest.approx(D.STALL_LATE_X * D.COLD_LATE_S)
    assert clk() - t0 == pytest.approx(1.0 + (1 + D.STALL_LATE_X) * D.COLD_LATE_S)      # 37 s, not 121.6 s
    assert D.STALL_LATE_X == 2.0


def test_a_call_sends_at_most_max_stall_legs_each_once_the_newest_is_late():
    """S1's bound (MAX_STALL_LEGS): on the simulator a stall leg at every late point cost more requests for no faster
    first word (decisions/0005), so each waits until every open leg, the newest stall leg too, is silent past twice its
    late point. decisions/0008: with ONE such leg a call whose every request hung sent nothing for 79 s (live A/B
    2026-12-06); now up to three, then L8 holds again and a hung request frees its slot when it ends."""
    ldg, clk = ledger()
    _history(ldg)                                             # room under the share: L5 and L8 are what is tested
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    asked = _hung_main_then_walk(cs, ldg, cands, stats, t0)
    late, x = D.COLD_LATE_S, D.STALL_LATE_X
    assert asked == [(late, M38, "trigger"), (late + x * late, M37, D.WHY_STALL),
                     (late + 2 * x * late, M36, D.WHY_STALL), (late + 3 * x * late, M35, D.WHY_STALL)], asked
    assert cs.stalls == D.MAX_STALL_LEGS == 3 and len(cs.legs) == D.MAX_LEGS + 2


def test_no_stall_leg_while_any_open_leg_is_within_its_late_point():
    """A warm leader (late point 8 s) and a cold leg (12 s): the call is stalled only once the leg is past twice its
    late point too."""
    ldg, clk = ledger()
    _history(ldg)
    stats = FakeStats(words={H: [1.0] * 10})                  # tail trigger 2 s, late point 8 s
    cands = owner()
    t0 = clk()
    cs = call(at=t0)
    asked = _hung_main_then_walk(cs, ldg, cands, stats, t0, limit_s=100.0)
    assert asked[0] == (2.0, M38, "trigger")
    assert asked[1] == (2.0 + D.STALL_LATE_X * D.COLD_LATE_S, M37, D.WHY_STALL), asked    # not at 4 s (L5), 60 s


def test_a_first_sign_stops_the_stall():
    ldg, clk = ledger()
    _history(ldg)
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    leg = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    cs.sign(leg.entry, leg.key, clk() + 1.0)                  # the leg's first sign (reasoning) 1 s after it left
    clk.advance(1.0)
    assert _until_send(cs, ldg, cands, stats, limit_s=200.0) is None


def test_a_call_that_does_not_stream_is_never_stalled():
    """Its silence is its whole answer being written: L5 still holds the third request until 60 s."""
    ldg, clk = ledger()
    _history(ldg)
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0, stream=False)
    asked = _hung_main_then_walk(cs, ldg, cands, stats, t0, limit_s=100.0)
    assert asked[:2] == [(D.COLD_LATE_S, M38, "trigger"), (D.COPY_WINDOW_S, M37, "trigger")], asked
    assert all(why != D.WHY_STALL for _t, _m, why in asked)


def test_a_stall_leg_never_goes_into_a_lock_and_prefers_another_domain():
    ldg, clk = ledger()
    _history(ldg)
    stats = FakeStats()
    cands = owner() + [other()]
    t0 = clk()
    cs = call(at=t0)
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    first = _until_send(cs, ldg, cands, stats)
    assert first.domain == OTHER                              # L3: another lock domain first
    send(cs, ldg, first)
    clk.advance(5.0)
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, M37, "k09", clk()), cs.conv, GOOGLE)   # Google holds this conversation
    locked_at = clk()
    a = _until_send(cs, ldg, cands, stats, limit_s=D.LOCK_HOLD_S - 2.0, step=1.0)
    assert a is None, a                                       # stalled, but every usable model is in the lock
    b = _until_send(cs, ldg, cands, stats, step=1.0)
    assert (b.domain, b.role) == (GOOGLE, "leg") and ldg.lock_until(GOOGLE, cs.conv, clk()) == 0.0
    assert clk() - (locked_at + D.LOCK_HOLD_S) < 1.0 + 1e-9  # at the lock's end
    assert b.why != D.WHY_STALL                               # L2's own leg there; a stall leg waits LOCK_MEMORY_S


def test_a_stall_leg_waits_lock_memory_after_an_identical_refusal():
    """A copy sent while Google still refuses this conversation's copies may renew the lock (12-85% refused up to
    120 s after the last refused one, fake_google LOCK_P); on the simulator stall legs sent then made the lock streaks
    longer (decisions/0005). So the stall leg leaves only LOCK_MEMORY_S after the identical refusal."""
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()                       # no history: the share holds L2's second leg
    t0 = clk()
    cs = call(at=t0)
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))           # the main: never a word
    a = _until_send(cs, ldg, cands, stats)
    assert (a.entry, a.why) == (M38, "trigger")
    send(cs, ldg, a)                                                      # 3.8: never a word
    clk.advance(1.0)
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, M37, "k09", clk()), cs.conv, GOOGLE)
    refused_at = clk()
    b = _until_send(cs, ldg, cands, stats, step=1.0)
    assert (b.entry, b.why) == (M37, D.WHY_STALL), b
    assert 0.0 <= clk() - (refused_at + D.LOCK_MEMORY_S) < 1.0 + 1e-9


def test_a_stall_leg_needs_no_spare_and_no_share_as_a_lead_needs_none():
    """L6 makes an optional leg wait for spare and share; a stalled call's leg is the reply's path, as a lead is."""
    ldg, clk = ledger()
    for k in ("k00", "k01", "k02", "k03"):
        for _ in range(18 if k != "k00" else 21):
            ldg.sent(M37, k, "old", GOOGLE, at=clk() - 3000)
    ldg.refused(D.Refusal(D.DAY_SPENT, M37, "k00", clk() - 2999, bucket="gemini-3.7-flash"), "old", GOOGLE)
    cands = [c for c in owner(keys=("k00", "k01", "k02", "k03")) if c.entry in (H, M38, M37)]
    assert ldg.spare(M37, ("k00", "k01", "k02", "k03")) < D.SPARE_SHARE
    t0 = clk()
    cs = call(at=t0)
    asked = _hung_main_then_walk(cs, ldg, cands, FakeStats(), t0, limit_s=100.0)
    assert asked == [(D.COLD_LATE_S, M38, "trigger"),
                     (D.COLD_LATE_S + D.STALL_LATE_X * D.COLD_LATE_S, M37, D.WHY_STALL)], asked
    assert M36 not in [m for _t, m, _w in asked] and M35 not in [m for _t, m, _w in asked]
