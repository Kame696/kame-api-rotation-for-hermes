"""1.9.0.7 S2 ``_rank``: the ranked list (PLAN_1.9.0.7.md 1.3, R1-R6).

R1 the main model first while its state is ok; R2 warm healthy models by E = median first word / rate; R3 cold models
in list order; R4 warm sick models by E (never cut: capacity of last resort); R5 the exclusions, each with its reason;
R6 a busy model whose probe is due is asked as a probe leg only when it would lead; else, beside a leader not marked
busy, as a leg in its calm place when a leg is due (L2, L9, S1; 2026-12-05), and when nothing else is usable as a retry
(role ``retry``)."""
from __future__ import annotations

import pytest

from decide_under_test import (D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, other, owner,
                               refuse, send)


OWNER_ORDER = (H, M38, M37, M36, M35)


def _order(cands, ldg, stats, now, cs=None):
    return [(c.entry, why) for c, why in D.rank(cands, ldg, stats, now, call=cs or call(at=now))]


def _words(median, n=10):
    return [median * f for f in (0.5, 0.7, 0.9, 1.0, 1.0, 1.0, 1.1, 1.4, 2.0, 3.0)][:n]


def test_r1_the_main_model_leads_while_its_state_is_ok_even_cold():
    ldg, clk = ledger()
    stats = FakeStats(rates={M36: (9, 10)}, words={M36: _words(2.0)})
    order = _order(owner(), ldg, stats, clk())
    assert order[0] == (H, "lead")
    assert order[1] == (M36, "healthy")


def test_r1_a_main_model_with_a_poor_record_still_leads_while_it_is_not_busy():
    ldg, clk = ledger()
    stats = FakeStats(rates={H: (3, 10), M36: (9, 10)}, words={H: _words(5.7), M36: _words(2.0)})
    assert _order(owner(), ldg, stats, clk())[0] == (H, "lead")


def test_r2_warm_healthy_models_by_median_over_rate():
    ldg, clk = ledger()
    stats = FakeStats(rates={M38: (10, 10), M37: (5, 10), M36: (6, 10)},
                      words={M38: _words(20.0), M37: _words(2.0), M36: _words(5.0)})
    # E: 3.8 = 20/(11/12) = 21.8; 3.7 = 2/(6/12) = 4.0; 3.6 = 5/(7/12) = 8.6
    order = _order(owner(), ldg, stats, clk())
    assert [e for e, why in order if why == "healthy"] == [M37, M36, M38]


def test_r3_cold_models_follow_in_list_order():
    ldg, clk = ledger()
    stats = FakeStats(rates={M36: (8, 10)}, words={M36: _words(4.0)})
    order = _order(owner(), ldg, stats, clk())
    assert order == [(H, "lead"), (M36, "healthy"), (M38, "cold"), (M37, "cold"), (M35, "cold")]


def test_r3_cold_models_by_their_rate_then_list_order():
    """B0.4 C5: after the storms first call (H, 3.8 and 3.7 one 503 each, 3.6 one answer, 3.5 never asked) the cold
    order is 3.6, 3.5, then 3.8, 3.7 (rate (a+1)/(n+2), list order on ties): for the lead, the legs and the retries."""
    stats = FakeStats(rates={H: (0, 1), M38: (0, 1), M37: (0, 1), M36: (1, 1)})
    ldg, clk = ledger()
    assert _order(owner(), ldg, stats, clk()) == [(H, "lead"), (M36, "cold"), (M35, "cold"), (M38, "cold"),
                                                  (M37, "cold")]
    # the lead and the legs while H, 3.8 and 3.7 are busy
    for e in (H, M38, M37):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk()), "x", GOOGLE)
    cs, cands = call(at=clk()), owner()
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert (a.entry, a.role) == (M36, "lead")
    send(cs, ldg, a)
    clk.advance(D.COLD_LATE_S)
    b = D.next_action(cs, cands, ldg, stats, clk())
    assert (b.entry, b.role) == (M35, "leg")
    # the retries, when every model is busy and due: the main, then the same cold order
    ldg2, clk2 = ledger()
    for e in OWNER_ORDER:
        ldg2.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk2()), "x", GOOGLE)
    clk2.advance(D.PROBE_S[0])
    assert [e for e, why in _order(owner(), ldg2, stats, clk2())] == [H, M36, M35, M38, M37]
    cs2 = call(at=clk2())
    c = D.next_action(cs2, owner(), ldg2, stats, clk2())
    assert (c.entry, c.role) == (H, "retry")
    refuse(cs2, ldg2, send(cs2, ldg2, c), D.MODEL_BUSY)
    cs2.legs.clear()
    clk2.advance(D.MIN_COPY_GAP_S)
    d = D.next_action(cs2, owner(), ldg2, stats, clk2())
    assert (d.entry, d.role) == (M36, "retry")


def test_r6_a_cold_busy_model_ranked_above_a_cold_leader_is_probed_beside_it():
    """B0.4 C5: R6 asks "would it rank above the leader, calm" with R3's order, so a cold model is probed back too
    (B0.3 probed only warm healthy ones: after one calm 503, 3.6 was never asked again while 3.5 could answer)."""
    for rate, probed in (((2, 3), True), ((0, 3), False)):
        ldg, clk = ledger()
        stats = FakeStats(rates={M38: rate})
        cands = [c for c in owner() if c.entry in (H, M38, M37)]
        for _ in range(3):
            ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "x", GOOGLE)        # H due only after 240 s
        ldg.refused(D.Refusal(D.MODEL_BUSY, M38, "k00", clk()), "x", GOOGLE)
        clk.advance(D.PROBE_S[0])
        cs = call(at=clk())
        a = D.next_action(cs, cands, ldg, stats, clk())
        assert (a.entry, a.role) == (M37, "lead")                 # 3.8 is probe-due but 3.7 is usable
        send(cs, ldg, a)
        clk.advance(D.MIN_COPY_GAP_S)
        b = D.next_action(cs, cands, ldg, stats, clk())
        if probed:
            assert (b.do, b.entry, b.role) == ("send", M38, "probe")
        else:
            assert not (b.do == "send" and b.entry == M38)


def test_r4_warm_sick_models_come_last_by_e_and_stay_on_the_list():
    ldg, clk = ledger()
    stats = FakeStats(rates={M38: (0, 10), M37: (1, 10), M36: (5, 10), M35: (5, 10)},
                      words={M38: _words(69.4, 1), M37: _words(55.4), M36: _words(5.2), M35: _words(19.2)})
    order = _order(owner(), ldg, stats, clk())
    assert order[:3] == [(H, "lead"), (M36, "healthy"), (M35, "healthy")]
    assert [e for e, why in order[3:]] == [M37, M38]           # 3.8 has no median: last
    assert all(why == "sick" for e, why in order[3:])


def test_the_owners_five_day_rates_put_3_6_before_3_8_and_3_7():
    """Study "Sick models stay on the path": 3.7 answered 3.7% and 3.8 6.8% of tries, 3.6 50%; 1.9.0.6 walked them
    first."""
    ldg, clk = ledger()
    stats = FakeStats(rates={H: (3, 10), M38: (1, 10), M37: (0, 10), M36: (5, 10), M35: (5, 10)},
                      words={H: _words(5.7), M38: _words(69.4), M37: _words(55.4), M36: _words(5.2),
                             M35: _words(19.2)})
    entries = [e for e, _ in _order(owner(), ldg, stats, clk())]
    assert entries.index(M36) < entries.index(M38) and entries.index(M36) < entries.index(M37)
    assert entries[:2] == [H, M36]


def test_r5_every_exclusion_has_its_reason():
    ldg, clk = ledger()
    now = clk()
    cs = call(at=now, tokens=500_000)
    cands = owner() + [D.Candidate("gemini:gemini-9-tiny", GOOGLE, keys=KEYS, window=100_000),
                       D.Candidate("oauth:far", "far.example", keys=("x",), servable=False),
                       D.Candidate("gemini:gemini-3.9-flash", GOOGLE, keys=KEYS),
                       other(entry="other:m1", keys=("o1",)),
                       D.Candidate("other:m2", "lock.example", keys=("o2",)),
                       other(entry="other:m3", keys=("o3",))]
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", now), "x", GOOGLE)
    ldg.refused(D.Refusal(D.MODEL_MISSING, M38, "k00", now), "x", GOOGLE)
    for k in KEYS:
        ldg.refused(D.Refusal(D.DAY_SPENT, M36, k, now, bucket="gemini-3.6-flash"), "x", GOOGLE)
    ldg.refused(D.Refusal(D.TOO_BIG, M37, "k00", now, tokens=480_000), "x", GOOGLE)
    ldg.refused(D.Refusal(D.MINUTE_SPENT, "other:m1", "o1", now, retry_after_s=30.0), "x", "api.other.example")
    cs.refusals.append(D.Refusal(D.REQUEST_FAULT, "gemini:gemini-3.9-flash", "k01", now))
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, "other:m2", "o2", now), cs.conv, "lock.example")
    reasons = dict(_order(cands, ldg, FakeStats(), now, cs))
    # B0.6: 3.6's day spent on every key leaves 3.5 usable (each model is its own quota)
    assert reasons == {H: "busy", M38: "missing", M36: "spent", M35: "cold", M37: "window",
                       "gemini:gemini-9-tiny": "window", "oauth:far": "foreign",
                       "gemini:gemini-3.9-flash": "refused", "other:m1": "resting", "other:m2": "lock",
                       "other:m3": "cold"}


def test_r6_a_main_model_whose_probe_is_due_joins_as_a_probe_leg():
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "x", GOOGLE)
    clk.advance(D.PROBE_S[0])
    cs, cands = call(at=clk()), owner()
    assert _order(cands, ldg, FakeStats(), clk(), cs)[-1] == (H, "probe_due")
    a = D.next_action(cs, cands, ldg, FakeStats(), clk())
    assert (a.do, a.entry, a.role) == ("send", M38, "lead")
    send(cs, ldg, a)
    clk.advance(D.MIN_COPY_GAP_S)
    b = D.next_action(cs, cands, ldg, FakeStats(), clk())
    assert (b.do, b.entry, b.role) == ("send", H, "probe")


def _sick_due_beside_a_healthy_leader():
    ldg, clk = ledger()
    stats = FakeStats(rates={M38: (0, 10), M36: (8, 10)}, words={M36: _words(5.0)})
    ldg.refused(D.Refusal(D.MODEL_BUSY, M38, "k00", clk()), "x", GOOGLE)
    clk.advance(D.PROBE_S[0] + 1)
    cs = call(at=clk())
    cands = [c for c in owner() if c.entry in (M38, M36)]
    a = D.next_action(cs, cands, ldg, stats, clk())
    leg = send(cs, ldg, a)
    assert a.entry == M36
    return ldg, clk, stats, cs, cands, leg


def test_r6_a_sick_model_whose_probe_is_due_is_not_asked_while_another_answers():
    ldg, clk, stats, cs, cands, leg = _sick_due_beside_a_healthy_leader()
    clk.advance(5.0)
    cs.sign(leg.entry, leg.key, clk())                       # the leader answers (its median first word)
    for _ in range(10):
        clk.advance(2.5)
        b = D.next_action(cs, cands, ldg, stats, clk())
        assert not (b.do == "send" and b.entry == M38)


def test_r6_does_not_probe_a_sick_due_model_beside_a_silent_healthy_leader_l2_asks_it_at_the_leg_time():
    """R6 (B0.4 C5) leaves a sick model below the leader: no probe. Until 2026-12-05 this setup also held that nothing
    asked it while the leader stayed silent, which left a silent leader waiting for the 600 s ceiling beside a model
    whose probe was due (R12; the owner's list after a storm: 617 s). Now it takes its calm place among the leg targets,
    as a usable sick model would: one leg at the leader's leg time (``test_1_9_0_7_decide_busy_ends``)."""
    ldg, clk, stats, cs, cands, _leg = _sick_due_beside_a_healthy_leader()
    t0 = cs.started_at
    leg_s = min(D.trigger_s(cands[1], stats), D.late_s(cands[1], stats))
    b = None
    for _ in range(10):
        clk.advance(2.5)
        b = D.next_action(cs, cands, ldg, stats, clk())
        if b.do == "send" and b.entry == M38:
            break
        assert clk() - t0 < leg_s
    assert b is not None and (b.do, b.entry, b.role, b.why) == ("send", M38, D.LEG, D.WHY_TRIGGER), b
    assert clk() - t0 == pytest.approx(leg_s) == pytest.approx(10.0)


def test_r6_when_nothing_else_is_usable_the_due_models_are_retried():
    ldg, clk = ledger()
    for e in (H, M38):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk()), "x", GOOGLE)
    cands = [c for c in owner() if c.entry in (H, M38)]
    cs = call(at=clk())
    a = D.next_action(cs, cands, ldg, FakeStats(), clk())
    first = min(D.PROBE_S[0], D.RETRY_CAP_S)         # the retry path's cap (30 s until decisions/0007, then 10 s)
    assert a.do == "wait" and abs(a.until - (clk() + first)) < 1e-9
    clk.advance(first)
    b = D.next_action(cs, cands, ldg, FakeStats(), clk())
    assert (b.do, b.entry, b.role) == ("send", H, "retry")


def test_a_one_model_list_retries_on_the_only_model_schedule():
    ldg, clk = ledger()
    cands = [owner()[0]]
    cs = call(at=clk())
    leg = send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    clk.advance(1.0)
    refuse(cs, ldg, leg, D.MODEL_BUSY)
    a = D.next_action(cs, cands, ldg, FakeStats(), clk())
    # decisions/0007: the retry path's cap (10 s) is below the one-model schedule's first step (15 s)
    assert a.do == "wait" and abs(a.until - (clk() + min(D.ONLY_RETRY_S[0], D.RETRY_CAP_S))) < 1e-9
    assert D.ONLY_RETRY_S[0] < D.PROBE_S[0]


def test_an_answer_brings_a_busy_model_back():
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "x", GOOGLE)
    ldg.answered(H, "k01", "x", GOOGLE, first_word_s=4.0, at=clk())
    assert ldg.model_state(H)["state"] == "ok"
    assert _order(owner(), ldg, FakeStats(), clk())[0] == (H, "lead")
