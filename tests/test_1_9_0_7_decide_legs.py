"""1.9.0.7 S2 ``_legs``: smart parallelism (PLAN_1.9.0.7.md 1.4, L1-L9).

A request leaves at once to the best candidate; a second leg opens only when every open leg is silent past the
leader's trigger, to the best usable model not racing (another lock domain first); legs go only to ok models, spaced,
within spare and their share; a silent paid leg is never cut while no leg has won; a refused leg is replaced at once."""
from __future__ import annotations

from decide_under_test import (D, GOOGLE, H, KEYS, M35, M36, M37, M38, OTHER, FakeStats, call, ledger, other,
                               owner, refuse, send)


def _words(median):
    return [median * f for f in (0.5, 0.7, 0.9, 1.0, 1.0, 1.0, 1.1, 1.4, 2.0, 3.0)]


def _history(ldg, entry=H, calls=40):
    """Past lead calls of ``entry`` (long ago, another conversation): room for legs under the 10% share."""
    for n in range(calls):
        ldg.sent(entry, "k14", f"past-{n}", GOOGLE, at=ldg.clock() - 5000.0 + n)


def _run_until_send(cs, ldg, cands, stats, limit_s=900.0, step_cap=None):
    """Follow the core's waits until it sends (or the limit passes); return (action, seconds waited)."""
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a, ldg.clock() - start
        assert a.until > ldg.clock()
        step = a.until - ldg.clock()
        ldg.clock.advance(min(step, step_cap) if step_cap else step)
    return None, ldg.clock() - start


def test_l1_the_first_request_leaves_at_once_to_rank_0_on_a_free_key():
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.MINUTE_SPENT, H, "k00", clk(), retry_after_s=50.0), "x", GOOGLE)
    ldg.refused(D.Refusal(D.DAY_SPENT, H, "k01", clk(), bucket="gemini-4-hydrogen"), "x", GOOGLE)
    cs = call(at=clk())
    a = D.next_action(cs, owner(), ldg, FakeStats(), clk())
    assert (a.do, a.entry, a.role) == ("send", H, "lead")
    assert "k00" not in a.keys and "k01" not in a.keys and a.key == "k02"


def test_l1_a_call_right_after_another_copy_waits_at_most_the_copy_gap():
    # decisions/0003: the gap separates two copies of ONE call on one model; a new call leaves at once (it waited
    # MIN_COPY_GAP_S - 0.5 before; the owner's calls show no identical refusal tied to that spacing)
    ldg, clk = ledger()
    ldg.sent(H, "k00", "conv-1", GOOGLE, at=clk())
    clk.advance(0.5)
    a, waited = _run_until_send(call(at=clk()), ldg, owner(), FakeStats())
    assert a.entry == H and waited == 0.0


def test_l2_no_leg_before_the_cold_trigger_and_one_at_it():
    """B0.4 C2 (changed): a cold thinking leader's leg leaves at min(its cold trigger 30 s, the cold late point
    12 s), 1.9.0.6's cross-model leg; a plain one still at its 6 s cold trigger."""
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, waited = _run_until_send(cs, ldg, cands, FakeStats())
    assert (a.entry, a.role, a.why) == (M38, "leg", "trigger")
    assert D.COLD_LEG_REASONING_S == 30.0 and D.COLD_LATE_S == 12.0
    assert abs(waited - min(D.COLD_LEG_REASONING_S, D.COLD_LATE_S)) < 1e-9
    # a model that does not think: the plain cold trigger
    ldg2, clk2 = ledger()
    plain = owner(reasoning=False)
    cs2 = call(at=clk2())
    send(cs2, ldg2, D.next_action(cs2, plain, ldg2, FakeStats(), clk2()))
    a2, waited2 = _run_until_send(cs2, ldg2, plain, FakeStats())
    assert abs(waited2 - D.COLD_LEG_S) < 1e-9 and D.COLD_LEG_S == 6.0


def test_l2_a_learned_trigger_is_the_leg_quantile_and_at_least_twice_the_median():
    stats = FakeStats(words={H: _words(5.7)})
    assert D.trigger_s(owner()[0], stats) == max(stats.first_word_q(H, D.LEG_Q), 2 * 5.7)
    stats2 = FakeStats(words={H: [1, 1, 1, 1, 1, 1, 1, 1, 50, 60]})
    assert D.trigger_s(owner()[0], stats2) == 50
    assert D.LEG_Q == 0.85


def test_l2_the_third_leg_opens_at_twice_the_trigger_and_a_first_sign_stops_new_legs():
    """B0.4 C2 (changed): the k-th leg at k times the leg time, now the cold late point (2 x 12 s = 24 s). The list
    has a second domain: under C4 a call's lead and one leg fill Google's two copies in 60 s, so on Google alone the
    third request would wait for the 60 s window instead (test_l5_legs_are_spaced_and_capped_per_60_s)."""
    ldg, clk = ledger()
    _history(ldg)
    cs, cands = call(at=clk()), owner() + [other()]
    t0 = clk()
    send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, cands, FakeStats())
    assert a.domain == OTHER and abs(clk() - (t0 + D.COLD_LATE_S)) < 1e-9
    send(cs, ldg, a)
    b, _ = _run_until_send(cs, ldg, cands, FakeStats())
    assert b.role == "leg" and abs(clk() - (t0 + 2 * D.COLD_LATE_S)) < 1e-9 and 2 * D.COLD_LATE_S == 24.0
    leg = send(cs, ldg, b)
    assert len(cs.legs) == 3 == D.MAX_LEGS
    c, _ = _run_until_send(cs, ldg, cands, FakeStats(), limit_s=300.0)
    # three legs open: a fourth only as a stalled call's leg, once every open leg is silent past twice its late point
    # (S1, live A/B 2026-12-04: three silent requests held the reply until one of them ended)
    assert (c.role, c.why) == ("leg", D.WHY_STALL)
    assert abs(clk() - (t0 + 2 * D.COLD_LATE_S + D.STALL_LATE_X * D.COLD_LATE_S)) < 1e-9
    cs.sign(leg.entry, leg.key, clk())                 # a first sign (reasoning) is the provisional winner
    cs.legs.pop(0)
    d, _ = _run_until_send(cs, ldg, cands, FakeStats(), limit_s=300.0)
    assert d is None


#: P1 FIRST_WORD of gemini-4-hydrogen (deciles p0..p100, s), sampled at 20 even points as the owner's history would be
H_DECILES = (2.2, 2.7, 3.2, 3.9, 4.5, 5.7, 7.1, 8.3, 10.4, 43.5, 108.4)


def _decile_words(deciles, n=20):
    out = []
    for j in range(n):
        x = (j + 0.5) / n * 10.0
        i = int(x)
        out.append(deciles[i] + (deciles[i + 1] - deciles[i]) * (x - i))
    return out


def _leg_time(stats, cands=None):
    """Seconds from the lead to the first leg, for the owner's list with the given stats."""
    ldg, clk = ledger()
    cs, cands = call(at=clk()), cands or owner()
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    a, waited = _run_until_send(cs, ldg, cands, stats)
    assert a is not None and a.role == "leg"
    return waited, a


def test_l2_a_leg_is_never_later_than_the_late_point_of_1906():
    """B0.4 C2: the leg time is min(tail trigger, late point); the late point is 1.9.0.6's ``_home_late_s``,
    min(max(8, 3 x median), min(cap, max(floor, 1.5 x median))), (floor, cap) (10, 22.5) plain, (12.5, 30) thinking;
    cold 12 s."""
    hydrogen = FakeStats(words={H: _decile_words(H_DECILES)})
    assert D.trigger_s(owner()[0], hydrogen) > 30.0                    # B0.3 waited this long (its tail trigger)
    assert D.late_s(owner()[0], hydrogen) == 12.5
    assert abs(_leg_time(hydrogen)[0] - 12.5) < 1e-9
    slow_main = FakeStats(words={H: _words(25.0)})
    assert D.late_s(owner()[0], slow_main) == 30.0
    assert abs(_leg_time(slow_main)[0] - 30.0) < 1e-9
    fast_main = FakeStats(words={H: _words(2.0)})
    assert D.trigger_s(owner()[0], fast_main) == 4.0 and D.late_s(owner()[0], fast_main) == 8.0
    assert abs(_leg_time(fast_main)[0] - 4.0) < 1e-9                    # the tail trigger comes first
    plain = owner(reasoning=False)[0]
    assert D.late_s(plain, FakeStats(words={H: _words(5.7)})) == 10.0
    assert D.late_s(plain, FakeStats(words={H: _words(25.0)})) == 22.5
    assert D.late_s(plain, FakeStats()) == D.COLD_LATE_S == 12.0
    assert (D.LATE_MIN_S, D.LATE_X, D.LATE_FLOOR_S, D.LATE_CAP_S) == (8.0, 3.0, (10.0, 12.5), (22.5, 30.0))


def test_l2_a_speed_leg_leaves_at_the_faster_models_median():
    """B0.4 C3: the first usable target, warm and at least SPEED_RATIO times faster by median (or the leader has
    none), gets a leg at max(2 s, its median): 1.9.0.4 R3."""
    stats = FakeStats(rates={M36: (9, 10)}, words={H: _words(25.0), M36: _words(2.0)})
    waited, a = _leg_time(stats)
    assert a.entry == M36 and abs(waited - 2.0) < 1e-9
    assert D.speed_at_s(owner()[0], owner()[3], stats) == 2.0 == D.CROSS_FAST_MIN_S
    assert D.SPEED_RATIO == 2.0
    # the leader with no median: the warm target's own median, 2 s at least
    assert D.speed_at_s(owner()[0], owner()[3], FakeStats(words={M36: _words(1.0)})) == 2.0
    assert D.speed_at_s(owner()[0], owner()[3], FakeStats(words={M36: _words(5.0)})) == 5.0
    # the owner's hydrogen against 3.6 (5.7 against 5.2 s) is not a speed case: the leg waits for the late point
    owners = FakeStats(rates={M36: (9, 10)}, words={H: _words(5.7), M36: _words(5.2)})
    assert D.speed_at_s(owner()[0], owner()[3], owners) is None
    waited, a = _leg_time(owners)
    assert abs(waited - min(D.trigger_s(owner()[0], owners), D.late_s(owner()[0], owners))) < 1e-9
    # a cold target has no median: no speed leg
    assert D.speed_at_s(owner()[0], owner()[3], FakeStats(words={H: _words(25.0)})) is None


def test_l3_the_leg_goes_to_another_domain_first():
    ldg, clk = ledger()
    cands = owner() + [other()]
    cs = call(at=clk())
    send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, cands, FakeStats())
    assert (a.entry, a.domain) == ("other:calm-model", OTHER)


def test_l3_the_same_model_on_another_key_only_when_nothing_else_is_usable_and_past_its_p95():
    ldg, clk = ledger()
    stats = FakeStats(words={M36: _words(5.0)})
    p95 = stats.first_word_q(M36, 0.95)
    cands = [c for c in owner() if c.entry == M36]
    cands = [D.Candidate(M36, GOOGLE, keys=KEYS, main=True, reasoning=True)]
    cs = call(at=clk())
    t0 = clk()
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    a, _ = _run_until_send(cs, ldg, cands, stats)
    assert (a.entry, a.role) == (M36, "leg") and a.key != lead.key and lead.key not in a.keys
    assert clk() - t0 >= p95 - 1e-9 and p95 > D.trigger_s(cands[0], stats)


def test_l3_a_cold_model_alone_gets_its_same_model_leg_at_its_cold_trigger():
    """decisions/0004: a model with no first words learned has no p95, so L3 never asked another key: a user with one
    model and no list (most Hermes users, and every new install) waited on a hanging request until the dead-connection
    ceiling (found by the 1.9.0.1 matrix, rows 4 and N2-N3). 1.9.0.6 raced its cold backup of the same model at the cold
    trigger (6 s, 30 s for a thinking model); the cold leader now gets the same leg at the same point, never sooner."""
    for reasoning in (False, True):
        ldg, clk = ledger()
        cand = D.Candidate(M36, GOOGLE, keys=KEYS, main=True, reasoning=reasoning)
        cs = call(at=clk())
        t0 = clk()
        lead = send(cs, ldg, D.next_action(cs, [cand], ldg, FakeStats(), clk()))
        a, _ = _run_until_send(cs, ldg, [cand], FakeStats())
        assert a is not None and (a.entry, a.role, a.why) == (M36, "leg", D.WHY_SAME_MODEL), (reasoning, a)
        assert a.key != lead.key and lead.key not in a.keys
        expected = D.COLD_LEG_REASONING_S if reasoning else D.COLD_LEG_S
        assert abs((clk() - t0) - expected) < 1e-6, (reasoning, clk() - t0)
        send(cs, ldg, a)
        more, _ = _run_until_send(cs, ldg, [cand], FakeStats(), limit_s=300.0)
        assert more is None, more            # one cold backup, as 1.9.0.6: no third copy on the same model


def test_l3_a_cold_model_with_one_key_gets_one_stall_leg_on_it():
    """L8 held this leg (PLAN 1.9.0.7 edge case, B0.4 N4) and this test asserted the wait, until the dead-connection
    ceiling: decisions/0004 kept it as a known cost. 2026-12-06 (decisions/0006): RULES P3 and P4 overrule it, as
    1.9.0.6 asked again; one key, one model - no same-model leg at the cold trigger (L8 still holds it), then ONE
    request on the same key at the stall point (S1), nothing after it. decisions/0007: on a reused key the stall point
    is the late point itself (REUSE_STALL_X), not twice it."""
    ldg, clk = ledger()
    cand = D.Candidate(M36, GOOGLE, keys=KEYS[:1], main=True, reasoning=False)
    cs = call(at=clk())
    lead = send(cs, ldg, D.next_action(cs, [cand], ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, [cand], FakeStats(), limit_s=120.0)
    assert a is not None and (a.entry, a.key, a.why) == (M36, lead.key, D.WHY_STALL), a
    assert abs((clk() - lead.started_at) - D.REUSE_STALL_X * D.COLD_LATE_S) < 1e-6
    send(cs, ldg, a)
    assert _run_until_send(cs, ldg, [cand], FakeStats(), limit_s=300.0)[0] is None


def test_l4_no_leg_to_a_busy_model():
    ldg, clk = ledger()
    for e in (M38, M37):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk()), "x", GOOGLE)
    cs, cands = call(at=clk()), owner()
    send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, cands, FakeStats(), limit_s=50.0)
    assert (a.entry, a.role) == (M36, "leg")


def test_l5_legs_are_spaced_and_capped_per_60_s():
    """B0.4 C4 (changed): copies of other calls no longer block a leg; this call's lead plus one leg on a domain
    within 60 s, a second same-domain leg after 60 s; another domain at once."""
    stats = FakeStats(words={H: [1.0] * 10})                         # tail trigger 2 s (late point 8 s)
    for cands in (owner(), owner() + [other()]):
        ldg, clk = ledger()
        _history(ldg)
        t0 = clk()
        for n, e in enumerate((M37, M35, M38)):
            ldg.sent(e, f"k1{n}", "conv-1", GOOGLE, at=t0 - 50 + n)  # three copies of other calls in the last 60 s
        cs = call(at=clk())
        send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
        a, _ = _run_until_send(cs, ldg, cands, stats)
        assert a.role == "leg" and abs(clk() - (t0 + 2.0)) < 1e-9          # B0.3: t0 - 48 + 60
        send(cs, ldg, a)
        b, _ = _run_until_send(cs, ldg, cands, stats)
        assert b.role == "leg"
        if len(cands) == len(owner()):
            # lead + one leg in 60 s hold the next copy while a leg is within twice its late point; once every open
            # leg is silent past that (the leg's cold 12 s, twice, from 2 s after the lead), the call is stalled and
            # asks on (S1, live A/B 2026-12-04; it waited for the 60 s window before)
            assert (b.domain, b.why) == (GOOGLE, D.WHY_STALL)
            assert abs(clk() - (t0 + 2.0 + D.STALL_LATE_X * D.COLD_LATE_S)) < 1e-9
        else:
            assert a.domain == OTHER and b.domain == GOOGLE                  # the first leg left on the other domain
            assert abs(clk() - (t0 + 4.0)) < 1e-9                           # this call's one Google copy: at once


def test_l5_an_active_session_still_gets_its_leg():
    """B0.4 N1/C4: an active session's own leads (a tool step every 3 s for 60 s) leave the next call's leg free."""
    ldg, clk = ledger()
    cands = owner()
    for n in range(20):
        cs = call(at=clk())
        a = D.next_action(cs, cands, ldg, FakeStats(), clk())
        assert a.do == "send" and a.role == "lead"
        send(cs, ldg, a)
        clk.advance(3.0)
    cs = call(at=clk())
    t0 = clk()
    send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, cands, FakeStats())
    assert a.role == "leg" and abs(clk() - (t0 + D.COLD_LATE_S)) < 1e-9


def test_l6_a_leg_needs_spare_on_its_bucket():
    ldg, clk = ledger()
    # learn a limit of 20 on 3.8's quota and spend most of it on every key
    for k in KEYS:
        for _ in range(18 if k != "k00" else 21):
            ldg.sent(M38, k, "old", GOOGLE, at=clk() - 3000)
    ldg.refused(D.Refusal(D.DAY_SPENT, M38, "k00", clk() - 2999, bucket="gemini-3.8-flash"), "old", GOOGLE)
    assert ldg.spare(M38, KEYS) < D.SPARE_SHARE
    assert ldg.spare(M37, KEYS) is None              # B0.6: 3.7 is its own quota, nothing learned of it
    cs = call(at=clk())
    cands = [c for c in owner() if c.entry in (H, M38, M37)]
    send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, cands, FakeStats(), limit_s=200.0)
    assert a is not None and a.entry == M37          # never to 3.8 (no spare); 3.7's spare is unknown


def test_l6_legs_stay_within_their_share_unless_the_leader_is_sick():
    ldg, clk = ledger()
    stats = FakeStats(words={H: [1.0] * 10})
    cands = owner()
    legs = 0
    for n in range(20):
        cs = call(conv=f"c{n}", at=clk())
        send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
        a, _ = _run_until_send(cs, ldg, cands, stats, limit_s=10.0)
        if a is not None and a.role == "leg":
            send(cs, ldg, a)
            legs += 1
        clk.advance(60.0)
    assert legs == 2                    # one leg at once, then legs under 10% of the lead calls (the 11th call)
    sick = FakeStats(rates={H: (1, 10)}, words={H: [1.0] * 10})
    cs = call(conv="sick", at=clk())
    send(cs, ldg, D.next_action(cs, cands, ldg, sick, clk()))
    a, _ = _run_until_send(cs, ldg, cands, sick, limit_s=10.0)
    assert a is not None and a.role == "leg"


def test_l6_a_speed_leg_is_not_charged_to_the_share():
    """B0.4 C3 / ruling 13: a leg at the speed point is the faster path, not insurance: every call gets it."""
    ldg, clk = ledger()
    stats = FakeStats(rates={M36: (9, 10)}, words={H: _words(25.0), M36: _words(2.0)})
    cands = owner()
    legs = 0
    for n in range(20):
        cs = call(conv=f"c{n}", at=clk())
        send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
        a, waited = _run_until_send(cs, ldg, cands, stats, limit_s=10.0)
        if a is not None and a.role == "leg":
            assert a.entry == M36 and abs(waited - 2.0) < 1e-9
            send(cs, ldg, a)
            legs += 1
        clk.advance(60.0)
    assert legs == 20


def test_l6_a_speed_leg_still_needs_spare_and_the_copy_rules():
    stats = FakeStats(rates={M36: (9, 10), M35: (9, 10)},
                      words={H: _words(25.0), M36: _words(2.0), M35: _words(2.0)})
    # spare: 3.6's bucket nearly spent on every key -> no speed leg to it
    ldg, clk = ledger()
    for k in KEYS:
        for _ in range(18 if k != "k00" else 21):
            ldg.sent(M36, k, "old", GOOGLE, at=clk() - 3000)
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk() - 2999, bucket="gemini-3.6-flash"), "old", GOOGLE)
    assert ldg.spare(M36, KEYS) < D.SPARE_SHARE
    cands = [c for c in owner() if c.entry in (H, M36)]
    cs = call(at=clk())
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    a, _ = _run_until_send(cs, ldg, cands, stats, limit_s=20.0)
    assert a is None
    # the copy gap: another copy of the conversation 1.5 s after the lead, on ANOTHER model (3.8), no longer holds
    # the speed leg (decisions/0003: the gap is per call and model); it leaves at its own speed point
    ldg, clk = ledger()
    cands = [c for c in owner() if c.entry in (H, M36, M35)]
    cs = call(at=clk())
    t0 = clk()
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    ldg.sent(M38, "k14", cs.conv, GOOGLE, at=t0 + 1.5)
    a, _ = _run_until_send(cs, ldg, cands, stats, limit_s=20.0)
    assert a.entry in (M36, M35) and abs(clk() - (t0 + D.CROSS_FAST_MIN_S)) < 1e-9
    send(cs, ldg, a)
    # the call's copies: its lead and one leg on the domain in 60 s -> the next speed leg (due at 4 s) waits for 60 s
    b, _ = _run_until_send(cs, ldg, cands, stats, limit_s=100.0)
    assert b.role == "leg" and abs(clk() - (t0 + D.COPY_WINDOW_S)) < 1e-9


def test_l7_a_silent_leg_is_never_cut_while_no_leg_won():
    ldg, clk = ledger()
    _history(ldg)
    stats = FakeStats()
    cs, cands = call(at=clk()), owner()
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    for _ in range(2):
        a, _ = _run_until_send(cs, ldg, cands, stats, limit_s=100.0)
        send(cs, ldg, a)
    clk.advance(D.LEG_CEILING_MIN_S - 1.0 - (clk() - lead.started_at))
    assert lead in cs.legs and D.overdue_legs(cs, stats, clk()) == []
    clk.advance(1.0)
    assert lead in D.overdue_legs(cs, stats, clk())
    assert D.leg_ceiling_s(H, FakeStats(words={H: [300.0] * 10})) == 900.0
    assert D.LEG_CEILING_MIN_S == 600.0


def test_l8_never_two_legs_on_one_key_or_one_model():
    """L8 for every leg but S1's one stall leg, which may reuse a key once every key carries a leg of the call
    (2026-12-06, decisions/0006: before it, both keys' silent requests waited for the dead-connection ceiling)."""
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner(keys=("k00", "k01"))
    seen = []
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    seen.append((lead.entry, lead.key, lead.role))
    whys = []
    while True:
        a, _ = _run_until_send(cs, ldg, cands, FakeStats(), limit_s=200.0)
        if a is None:
            break
        whys.append(a.why)
        leg = send(cs, ldg, a)
        seen.append((leg.entry, leg.key, a.why))
    keys = [k for _, k, why in seen if why != D.WHY_STALL]
    models = [e for e, _, _ in seen]
    assert len(keys) == len(set(keys)) and len(models) == len(set(models)), seen
    assert whys.count(D.WHY_STALL) == 1 and len(seen) == 3, seen
    # one key: one leg at a time, whatever the list, but the one stall leg
    ldg1, clk1 = ledger()
    cs1, one = call(at=clk1()), owner(keys=("k00",))
    send(cs1, ldg1, D.next_action(cs1, one, ldg1, FakeStats(), clk1()))
    a1, _ = _run_until_send(cs1, ldg1, one, FakeStats(), limit_s=500.0)
    assert a1 is not None and (a1.key, a1.why) == ("k00", D.WHY_STALL), a1
    send(cs1, ldg1, a1)
    assert _run_until_send(cs1, ldg1, one, FakeStats(), limit_s=500.0)[0] is None


def test_l9_a_refused_leg_is_replaced_at_once_and_with_no_leg_open_l1_applies():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner() + [other()]
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    a, _ = _run_until_send(cs, ldg, cands, FakeStats())
    leg = send(cs, ldg, a)
    assert leg.entry == "other:calm-model"
    clk.advance(1.0)
    refuse(cs, ldg, leg, D.MODEL_BUSY)
    b = D.next_action(cs, cands, ldg, FakeStats(), clk())
    assert (b.do, b.role, b.why) == ("send", "leg", "replace") and b.entry == M38
    clk.advance(0.5)
    refuse(cs, ldg, lead, D.MODEL_BUSY)
    cs.legs.clear()
    c = D.next_action(cs, cands, ldg, FakeStats(), clk())
    assert (c.do, c.role) == ("send", "lead") or c.do == "wait"


def test_l3_the_same_model_leg_never_goes_into_a_lock_or_to_a_busy_model():
    """Found by the B0.3 sweep (lock, seed 43): the same-model leg must pass every exclusion of the rank."""
    stats = FakeStats(words={M36: _words(5.0)})
    for kind in (D.IDENTICAL_LOCK, D.MODEL_BUSY):
        ldg, clk = ledger()
        cands = [D.Candidate(M36, GOOGLE, keys=KEYS, main=True, reasoning=True)]
        cs = call(at=clk())
        lead = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
        clk.advance(1.0)
        # another copy of the conversation (an earlier leg of this call, gone now) came back refused
        ldg.refused(D.Refusal(kind, M36, "k09", clk()), cs.conv, GOOGLE)
        a, _ = _run_until_send(cs, ldg, cands, stats, limit_s=D.LOCK_HOLD_S - 2.0)
        assert a is None, (kind, a)
        assert lead in cs.legs
