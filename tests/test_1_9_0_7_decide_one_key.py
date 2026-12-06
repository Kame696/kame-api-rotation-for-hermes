"""1.9.0.7, one key (decisions/0006): a stalled call asks again on the key it already uses.

1.9.0.7 as built sent a one-key user no second request while a stream said nothing: L8 keeps every leg of a call on a
key of its own, S1 too, so the silent request waited for the dead-connection ceiling, max(600 s, 3 x p95)
(decisions/0004 kept it as a known cost). 1.9.0.6 sent one: a model of the list on the same key at its late point, or
the same model again when its first-word wait ran out (120 s for a thinking Gemini model). RULES P3 and P4 overrule the
known cost; the marketing study's promise (DIFFERENTIATORS A2) was found false against this code on 2026-12-05.

S1 now asks on a key the call already uses when no target has a free key: the next model of the list first, the same
model when nothing else is usable; once per call, never for a call that does not stream, never into lock memory. L8
still holds every other leg: on one key every leg spends the same 20-a-day quota (B0.4 N4: legs there cost 15% more
requests and lost answers). Two requests of one call can then share a model and a key, so the call's ``sign``,
``close`` and ``refused`` take the port's own leg (``leg=``).

decisions/0007 (2026-12-06, the Agent Zero comparator ``fewkeys``, one key and a list of five, 12 seeds: p90 first
word 45.5 s vs 1.9.0.6's 26.9 s): on a reused key the stall point is the late point itself (REUSE_STALL_X), where L2
would have sent its leg had there been a free key, not twice it; and a stall request refused at the door (a 503 in a
second) gives its turn back, so the next model is asked. With both, p90 25.5 s and 1.88 requests a reply (1.9.0.6 2.91).
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M37, M38, FakeStats, call, ledger, owner, send

ONE = ("k00",)
STALL_S = D.REUSE_STALL_X * D.COLD_LATE_S


def _until_send(cs, ldg, cands, stats, limit_s=300.0, step=None):
    """Follow the core's waits until it sends (None past the limit); ``step``: look again at least this often."""
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(min(a.until - ldg.clock(), step) if step else a.until - ldg.clock())
    return None


def _silent_main(cands, **kw):
    """A call whose main leads on the one key and never says a word."""
    ldg, clk = ledger()
    stats = FakeStats()
    cs = call(at=clk(), **kw)
    main = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert (main.entry, main.key) == (H, "k00")
    return ldg, clk, cs, main, stats


def test_one_key_and_a_list_asks_the_next_model_on_that_key_at_the_stall_point():
    cands = owner(keys=ONE)
    ldg, clk, cs, main, stats = _silent_main(cands)
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None, "a one-key call waited for the dead-connection ceiling"
    assert (a.entry, a.key, a.keys, a.role, a.why) == (M38, "k00", ONE, D.LEG, D.WHY_STALL), a
    assert clk() - main.started_at == pytest.approx(STALL_S)          # 12 s cold, not 600 s
    assert D.REUSE_STALL_X == 1.0


def test_one_key_and_one_model_asks_that_model_again_on_that_key_at_the_stall_point():
    cands = owner(keys=ONE, entries=(H,))
    ldg, clk, cs, main, stats = _silent_main(cands)
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None, "one key and one model waited for the dead-connection ceiling"
    assert (a.entry, a.key, a.role, a.why) == (H, "k00", D.LEG, D.WHY_STALL), a
    assert clk() - main.started_at == pytest.approx(STALL_S)


def test_a_free_key_still_goes_first():
    """Reuse is the last resort: a model with a free key takes the leg (L2 and S1 as before)."""
    cands = [D.Candidate(H, GOOGLE, keys=("k00", "k01"), main=True, reasoning=True),
             D.Candidate(M38, GOOGLE, keys=("k00",), reasoning=True),
             D.Candidate(M37, GOOGLE, keys=("k01",), reasoning=True)]
    ldg, _clk, cs, _main, stats = _silent_main(cands)
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.key, a.keys) == (M37, "k01", ("k01",)), a


def test_one_key_sends_one_stall_request_at_most():
    for entries in ((H,), (H, M38, M37)):
        cands = owner(keys=ONE, entries=entries)
        ldg, _clk, cs, _main, stats = _silent_main(cands)
        send(cs, ldg, _until_send(cs, ldg, cands, stats))
        assert _until_send(cs, ldg, cands, stats, limit_s=D.LEG_CEILING_MIN_S - STALL_S - 1.0) is None, entries
        # decisions/0008: up to MAX_STALL_LEGS on fresh keys; on a key the call already uses, its first stall leg only
        assert cs.stalls == D.MAX_REUSE_STALLS == 1 and len(cs.legs) == 2


def test_a_stall_request_refused_at_the_door_gives_its_turn_back():
    """decisions/0007: on one key the stall request is the reply's only help. Refused at once (a 503 in a second), it
    never was the reply's path, so the next model of the list takes the turn on that key. Before, the turn was spent
    and the reply waited for its silent request."""
    cands = owner(keys=ONE, entries=(H, M38, M37))
    ldg, clk, cs, main, stats = _silent_main(cands)
    stall = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    assert (stall.entry, stall.key, cs.stalls) == (M38, "k00", 1)
    clk.advance(1.0)
    busy = D.Refusal(D.MODEL_BUSY, M38, "k00", clk())
    ldg.refused(busy, cs.conv, GOOGLE)
    assert cs.refused(busy, leg=stall) is stall and cs.stalls == 0
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.key, a.why) == (M37, "k00", D.WHY_STALL), a


def test_one_key_never_stalls_a_call_that_does_not_stream():
    """Its silence is its whole answer being written (S1)."""
    cands = owner(keys=ONE)
    ldg, _clk, cs, _main, stats = _silent_main(cands, stream=False)
    assert _until_send(cs, ldg, cands, stats) is None


def test_no_reuse_before_the_stall_point_or_after_a_first_sign():
    cands = owner(keys=ONE)
    ldg, clk, cs, main, stats = _silent_main(cands)
    clk.advance(STALL_S - 1.0)
    cs.sign(H, "k00", clk())                                         # its reasoning began at 11 s
    assert _until_send(cs, ldg, cands, stats) is None


def test_one_key_stall_request_waits_lock_memory_after_an_identical_refusal():
    """A copy sent while Google still refuses this conversation's copies may renew the lock (decisions/0005)."""
    cands = owner(keys=ONE)
    ldg, clk, cs, main, stats = _silent_main(cands)
    clk.advance(1.0)
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, M37, "k00", clk()), cs.conv, GOOGLE)
    refused_at = clk()
    a = _until_send(cs, ldg, cands, stats, step=1.0)
    assert a is not None and (a.entry, a.key, a.why) == (M38, "k00", D.WHY_STALL), a
    assert 0.0 <= clk() - (refused_at + D.LOCK_MEMORY_S) < 1.0 + 1e-9


def test_two_requests_on_one_model_and_key_are_told_apart_by_their_leg():
    """One key, one model: the stall request has the main's model and key. Without ``leg`` the stall request's 503
    closed the main's hung request and left the dead one open."""
    cands = owner(keys=ONE, entries=(H,))
    ldg, clk, cs, main, stats = _silent_main(cands)
    stall = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    clk.advance(1.0)
    assert cs.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), leg=stall) is stall
    assert len(cs.legs) == 1 and cs.legs[0] is main


def test_an_answer_sent_before_a_day_refusal_leaves_the_key_spent():
    """One key, one model: the main took the day's last request, the stall request on the same key is refused for
    the day, then the main answers. Its request left before the refusal, so it says nothing about the day after it:
    the key stays spent until its re-test. Before, that answer woke the key and the next call asked it again (the
    simulator, one key: ``spent_again`` 5 of 100 sessions on ``quota``, 3 on ``replay``)."""
    cands = owner(keys=ONE, entries=(H,))
    ldg, clk, cs, main, stats = _silent_main(cands)
    stall = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    clk.advance(1.0)
    day = D.Refusal(D.DAY_SPENT, H, "k00", clk(), bucket=H.split(":", 1)[1])
    ldg.refused(day, cs.conv, GOOGLE)
    assert cs.refused(day, leg=stall) is stall
    clk.advance(5.0)
    cs.sign(H, "k00", clk(), leg=main)
    D.note_win(cs, cands, ldg, stats, H, "k00", clk(), first_word_s=clk() - main.started_at)
    assert ldg.spent("k00", ldg.bucket_of(H))
    assert D.next_action(call(conv="conv-2", at=clk()), cands, ldg, stats, clk()).do != "send"


def test_an_answer_sent_after_a_day_refusal_still_wakes_the_key():
    """The rule it narrows: a request that left after the refusal and answers proves the day is back."""
    cands = owner(keys=ONE, entries=(H,))
    ldg, clk = ledger()
    day = D.Refusal(D.DAY_SPENT, H, "k00", clk(), bucket=H.split(":", 1)[1])
    ldg.refused(day, "conv-0", GOOGLE)
    clk.advance(1.0)
    cs = call(at=clk())
    later = cs.open(D.Action("send", entry=H, key="k00", role=D.LEAD, why=D.LEAD, domain=GOOGLE), "k00", clk())
    clk.advance(3.0)
    cs.sign(H, "k00", clk(), leg=later)
    D.note_win(cs, cands, ldg, FakeStats(), H, "k00", clk(), first_word_s=3.0)
    assert not ldg.spent("k00", ldg.bucket_of(H))


def test_sign_and_close_name_their_own_leg():
    cs = call(at=1000.0)
    first = cs.open(D.Action("send", entry=H, key="k00", role=D.LEAD, why=D.LEAD, domain=GOOGLE), "k00", 1000.0)
    second = cs.open(D.Action("send", entry=H, key="k00", role=D.LEG, why=D.WHY_STALL, domain=GOOGLE), "k00", 1024.0)
    cs.sign(H, "k00", 1025.0, leg=second)
    assert (first.first_sign_at, second.first_sign_at) == (None, 1025.0)
    assert D.overdue_legs(cs, FakeStats(), 1000.0 + D.LEG_CEILING_MIN_S) == [first]
    assert cs.close(H, "k00", leg=first) is first and len(cs.legs) == 1 and cs.legs[0] is second
    # without a leg, the first of that model and key, as before
    third = cs.open(D.Action("send", entry=H, key="k00", role=D.LEG, why=D.WHY_STALL, domain=GOOGLE), "k00", 1030.0)
    assert cs.close(H, "k00") is second and cs.legs == [third]
