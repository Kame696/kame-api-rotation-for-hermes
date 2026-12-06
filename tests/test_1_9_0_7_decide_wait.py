"""1.9.0.7 S2 ``_wait``: never idle (PLAN_1.9.0.7.md section 0 rule 1, 1.5).

Whenever a candidate is usable and no leg is open, the action is ``send``. A wait happens only when every candidate is
blocked; it ends at the soonest end (a lock, a copy gap, a probe, a key rest, a bucket reset), and ``blocking`` says
what holds the reply and whether Clear pool can help (it never clears the lock or the day)."""
from __future__ import annotations

import random

from decide_under_test import (D, GOOGLE, H, KEYS, M35, M36, M37, M38, OTHER, FakeStats, VClock, call, ledger,
                               other, owner, refuse, send)

USABLE = {"lead", "healthy", "cold", "sick"}


def _random_world(rng):
    clk = VClock(t=1000.0 + rng.uniform(0, 500))
    ldg = D.Ledger(clk, clk.wall)
    keys = KEYS[: rng.choice((1, 2, 3, 15))]
    cands = owner(keys=keys)
    if rng.random() < 0.3:
        cands.append(other())
    if rng.random() < 0.2:
        cands = cands[:1]
    conv = "conv-1"
    now = clk()
    for _ in range(rng.randrange(0, 12)):
        c = rng.choice(cands)
        k = rng.choice(c.keys)
        kind = rng.choice((D.DAY_SPENT, D.MINUTE_SPENT, D.MODEL_BUSY, D.IDENTICAL_LOCK, D.DEAD_CONNECTION,
                           D.MODEL_MISSING))
        at = now - rng.uniform(0, 200)
        ldg.sent(c.entry, k, conv, c.domain, at=at - 0.5)
        ldg.refused(D.Refusal(kind, c.entry, k, at, retry_after_s=rng.choice((None, 5.0, 30.0)),
                              bucket=rng.choice((None, "gemini-3.6-flash"))), conv, c.domain)
    for _ in range(rng.randrange(0, 3)):
        c = rng.choice(cands)
        ldg.sent(c.entry, rng.choice(c.keys), conv, c.domain, at=now - rng.uniform(0, 3))
    rates = {c.entry: (rng.randrange(0, 11), 10) for c in cands if rng.random() < 0.5}
    words = {c.entry: [rng.uniform(1, 60) for _ in range(10)] for c in cands if rng.random() < 0.5}
    return clk, ldg, cands, FakeStats(rates, words), conv


def test_never_idle_whenever_a_candidate_is_usable_and_no_leg_is_open_the_action_is_send():
    rng = random.Random(1907)
    errors = D.INTERNAL_ERRORS["n"]
    sends = waits = 0
    for _ in range(3000):
        clk, ldg, cands, stats, conv = _random_world(rng)
        cs = call(conv=conv, at=clk())
        now = clk()
        a = D.next_action(cs, cands, ldg, stats, now)
        ranked = D.rank(cands, ldg, stats, now, call=cs)
        # decisions/0003: the copy gap counts this call's copies on the candidate's own model only
        free = [c for c, why in ranked
                if why in USABLE and ldg.copy_gap_until(c.domain, conv, now, c.entry, cs.started_at) <= now]
        if free:
            assert a.do == "send", (a, [(c.entry, why) for c, why in ranked])
            assert a.entry in {c.entry for c in free}
            sends += 1
        else:
            assert a.do in ("wait", "send", "raise")
            if a.do == "wait":
                assert a.until > now
                waits += 1
    assert sends > 500 and waits > 200
    assert D.INTERNAL_ERRORS["n"] == errors


def test_the_wait_ends_at_the_soonest_end():
    ldg, clk = ledger()
    now = clk()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", now), "c", GOOGLE)                          # +60
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, M38, "k00", now - 30.0), "c", "lock.example")     # +10
    cands = [owner()[0], D.Candidate(M38, "lock.example", keys=KEYS)]
    a = D.next_action(call(conv="c", at=now), cands, ldg, FakeStats(), now)
    assert a.do == "wait" and abs(a.until - (now + 10.0)) < 1e-9


def test_every_key_and_model_spent_waits_for_the_retest_and_says_when():
    ldg, clk = ledger()
    cands = owner(keys=("k00", "k01"))
    for c in cands:
        for k in ("k00", "k01"):
            ldg.refused(D.Refusal(D.DAY_SPENT, c.entry, k, clk(), retry_after_s=12 * 3600.0), "c", GOOGLE)
    a = D.next_action(call(conv="c", at=clk()), cands, ldg, FakeStats(), clk())
    assert a.do == "wait" and abs(a.until - (clk() + D.DAILY_COOLDOWN_S)) < 1e-6     # the re-test, not the 12 h
    b = D.blocking(cands, ldg, "c", clk())
    assert (b.kind, b.clear_pool_helps, b.n, b.m) == ("day", False, 2, 2)
    assert abs(b.until - a.until) < 1e-6 and b.entry == H


def test_blocking_names_the_lock_and_clear_pool_cannot_help():
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, H, "k00", clk()), "c", GOOGLE)
    b = D.blocking(owner(), ldg, "c", clk())
    assert (b.kind, b.clear_pool_helps) == ("lock", False)
    assert abs(b.until - (clk() + D.LOCK_HOLD_S)) < 1e-9
    assert D.blocking(owner() + [other()], ldg, "c", clk()) is None     # another domain answers: nothing blocks


def test_blocking_names_every_model_busy():
    ldg, clk = ledger()
    for e in (H, M38, M37, M36, M35):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk()), "c", GOOGLE)
    b = D.blocking(owner(), ldg, "c", clk())
    assert (b.kind, b.clear_pool_helps, b.n, b.m) == ("busy", False, 5, 5)
    # the soonest retry, on the retry path's cap (30 s until decisions/0007, then 10 s)
    assert abs(b.until - (clk() + min(D.PROBE_S[0], D.RETRY_CAP_S))) < 1e-9


def test_blocking_names_resting_keys_and_clear_pool_helps_there_only():
    ldg, clk = ledger()
    cands = [D.Candidate(M36, GOOGLE, keys=("k00", "k01"), main=True)]
    for k in ("k00", "k01"):
        ldg.refused(D.Refusal(D.MINUTE_SPENT, M36, k, clk(), retry_after_s=40.0), "c", GOOGLE)
    b = D.blocking(cands, ldg, "c", clk())
    assert (b.kind, b.clear_pool_helps, b.n, b.m) == ("rests", True, 2, 2)
    assert D.BLOCKING_KINDS == ("lock", "busy", "day", "rests")


def test_with_nothing_usable_every_busy_model_is_asked_again_within_the_retry_cap():
    """B0.4 C6: when no leg is open and nothing is usable or due, the probe schedule is capped at RETRY_CAP_S (120 s):
    hydrogen's calm windows (mean 122 s pooled, 63 s on 11-25) are missed by steps of 480-900 s.
    STATE 73: the cap is 30 s (a live storm of every model left the reply idle for minutes at 120 s).
    decisions/0007 (2026-12-06): 10 s. One busy model alone (comparator ``single``, 12 seeds) answered 93.4% at 30 s,
    below 1.9.0.6's 94.2%, and 97.9% at 10 s, with 4.9 requests a reply (1.9.0.6: 18.8)."""
    assert D.RETRY_CAP_S == 10.0 and D.ONLY_RETRY_S == (15.0, 30.0, 60.0, 120.0, 120.0)
    for cands in (owner(), owner()[:1]):
        ldg, clk = ledger()
        for _ in range(5):
            for c in cands:
                ldg.refused(D.Refusal(D.MODEL_BUSY, c.entry, "k00", clk()), "c", GOOGLE)
        last = clk()
        cs = call(conv="c", at=clk())
        a = D.next_action(cs, cands, ldg, FakeStats(), clk())
        assert a.do == "wait" and abs(a.until - (last + D.RETRY_CAP_S)) < 1e-9, a          # B0.3: + 900 s
        b = D.blocking(cands, ldg, "c", clk())
        assert b.kind == "busy" and abs(b.until - a.until) < 1e-9
        clk.advance(a.until - clk())
        c = D.next_action(cs, cands, ldg, FakeStats(), clk())
        assert (c.do, c.entry, c.role) == ("send", H, "retry")
        assert D.blocking(cands, ldg, "c", clk()) is None


def test_beside_a_working_reply_a_probe_keeps_its_long_schedule():
    """B0.4 C6: the cap is for the retry path only; beside an open reply R6 keeps PROBE_S."""
    ldg, clk = ledger()
    cands = [c for c in owner() if c.entry in (H, M36)]
    for _ in range(3):
        ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "c", GOOGLE)
    last = clk()
    assert ldg.model_state(H)["probe_due"] == last + D.PROBE_S[2] == last + 120.0   # STATE 73: PROBE_S from 30 s
    cs = call(conv="c", at=clk())
    a = D.next_action(cs, cands, ldg, FakeStats(), clk())
    assert (a.entry, a.role) == (M36, "lead")
    send(cs, ldg, a)
    while True:
        b = D.next_action(cs, cands, ldg, FakeStats(), clk())
        if b.do == "send" and b.why == D.WHY_SAME_MODEL:
            # decisions/0004: the cold leader gets one backup key at its cold trigger (as 1.9.0.6); the probe's
            # schedule, the promise here, is untouched by it
            assert (b.entry, b.role) == (M36, "leg") and clk() - last < D.PROBE_S[2]
            send(cs, ldg, b)
            continue
        if b.do != "wait":
            break
        clk.advance(b.until - clk())
    # decisions/0008: 3.6's every request is silent and it already races, so its due main is the stall leg, asked as
    # a lead is (before, its R6 probe). Section 8 (his Hermes, 12-06 17:43): a stalled call's targets fall due on the
    # retry path's cap, so the main goes at the stall point, not at its 120 s step; before it, beside the reply, R6
    # kept PROBE_S: nothing was sent to the main at the cap (10 s), the loop above would have stopped there
    assert (b.do, b.entry, b.role, b.why) == ("send", H, "leg", D.WHY_STALL)
    assert abs(clk() - (last + D.STALL_LATE_X * D.COLD_LATE_S)) < 1e-9           # 24 s, not 120 s
    assert clk() - last > D.RETRY_CAP_S


def test_no_blocking_when_something_is_usable():
    ldg, clk = ledger()
    assert D.blocking(owner(), ldg, "c", clk()) is None


def test_clear_pool_clears_kames_own_rests_and_busy_states_never_the_lock_or_the_day():
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.MINUTE_SPENT, M36, "k00", clk(), retry_after_s=40.0), "c", GOOGLE)
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "c", GOOGLE)
    ldg.refused(D.Refusal(D.DAY_SPENT, M38, "k01", clk()), "c", GOOGLE)
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, M37, "k02", clk()), "c", GOOGLE)
    ldg.clear_pool()
    assert ldg.rest_until("k00", M36) == 0.0
    assert ldg.model_state(H)["state"] == "ok"
    assert ldg.spent("k01", M38)
    assert ldg.lock_until(GOOGLE, "c", clk()) == clk() + D.LOCK_HOLD_S


def test_an_internal_error_answers_a_short_wait_and_is_counted():
    class Broken:
        def answer_rate(self, entry):
            raise RuntimeError("boom")

        def first_word_q(self, entry, q):
            raise RuntimeError("boom")

    ldg, clk = ledger()
    before = D.INTERNAL_ERRORS["n"]
    cs = call(at=clk())
    a = D.next_action(cs, "not a list of candidates", ldg, FakeStats(), clk())
    assert (a.do, a.why) == ("wait", "internal") and abs(a.until - (clk() + 0.5)) < 1e-9
    assert D.INTERNAL_ERRORS["n"] == before + 1
    # a stats object that fails is read as "nothing known", never as an error
    b = D.next_action(cs, owner(), ldg, Broken(), clk())
    assert b.do == "send"
    ldg.refused("junk", "c", GOOGLE)            # a port's bad input never raises
    ldg.sent(None, None, None, None)
    assert D.blocking("junk", ldg, "c", clk()) is None
