"""1.9.0.7 S2 ``_table``: one test per row of PLAN_1.9.0.7.md section 1.1 (refusal kind -> action), checking what the
ledger writes and what the core does next. The core under test is ``decide_under_test.D`` (Hermes' copy, or Agent
Zero's through its shim)."""
from __future__ import annotations

from decide_under_test import (D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, other, owner, refuse,
                               send)

S = FakeStats()


def _first(cs, ldg, cands, stats=S):
    a = D.next_action(cs, cands, ldg, stats, ldg.clock())
    return a, send(cs, ldg, a)


def test_the_kinds_are_the_shared_strings():
    assert D.KINDS == ("day_spent", "minute_spent", "model_busy", "identical_lock", "dead_connection",
                       "cache_refused", "too_big", "model_missing", "request_fault", "credential", "billing",
                       "empty", "broken_answer", "user_stop")
    assert D.ROLES == ("lead", "leg", "probe", "retry", "fan")      # "fan" since 1.9.1.5 (decisions/0011)


def test_day_spent_takes_the_next_key_of_the_same_model_at_once_and_the_key_rests_on_that_model():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    assert (a.do, a.entry, a.role) == ("send", H, "lead")
    clk.advance(0.8)
    refuse(cs, ldg, leg, D.DAY_SPENT, bucket="gemini-4-hydrogen")
    assert ldg.spent(leg.key, ldg.bucket_of(H))
    assert abs(ldg.spent_until(leg.key, ldg.bucket_of(H)) - (clk() + D.DAILY_COOLDOWN_S)) < 1e-6   # the re-test
    b = D.next_action(cs, cands, ldg, S, clk())
    assert (b.do, b.entry) == ("send", H)          # 0.8 s after the first copy: a daily refusal is not a copy
    assert leg.key not in b.keys and b.key != leg.key
    # the spent key stays out of that model on later calls, and only that model (B0.6: the quota is per model)
    cs2 = call(conv="conv-2", at=clk())
    c = D.next_action(cs2, [D.Candidate(H, GOOGLE, keys=(leg.key,), main=True)], ldg, S, clk())
    assert c.do == "wait"
    d = D.next_action(call(conv="conv-3", at=clk()), [D.Candidate(M36, GOOGLE, keys=(leg.key,), main=True)], ldg,
                      S, clk())
    assert d.do == "send" and d.keys == (leg.key,)


def test_day_spent_naming_another_model_rests_only_the_refusing_entrys_key_and_model():
    """B0.6: the 429 body of a 3.5 request naming 3.6 is the 1.9.0.6 mislabelling (a leg's refusal recorded under the
    call's model and primary key), never an alias."""
    ldg, clk = ledger()
    cs = call(at=clk())
    cands = [D.Candidate(M35, GOOGLE, keys=KEYS, main=True)]
    a, leg = _first(cs, ldg, cands)
    clk.advance(0.5)
    refuse(cs, ldg, leg, D.DAY_SPENT, bucket="gemini-3.6-flash")
    assert ldg.bucket_of(M35) == M35
    assert ldg.spent(leg.key, M35) and not ldg.spent(leg.key, M36)
    cs2 = call(conv="c2", at=clk())
    b = D.next_action(cs2, [D.Candidate(M36, GOOGLE, keys=KEYS, main=True)], ldg, S, clk())
    assert b.do == "send" and leg.key in b.keys


def test_minute_spent_takes_the_next_key_at_once_and_the_key_rests_the_stated_time():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(0.2)
    refuse(cs, ldg, leg, D.MINUTE_SPENT, retry_after_s=20.0)
    bucket = ldg.bucket_of(H)
    assert abs(ldg.rest_until(leg.key, bucket) - (clk() + 20.0)) < 1e-9
    b = D.next_action(cs, cands, ldg, S, clk())
    assert (b.do, b.entry) == ("send", H) and leg.key not in b.keys
    clk.advance(20.0)
    assert ldg.rest_until(leg.key, bucket) <= clk()
    # no stated retry: 60 s
    leg2 = send(cs, ldg, b)
    refuse(cs, ldg, leg2, D.MINUTE_SPENT)
    assert abs(ldg.rest_until(leg2.key, bucket) - (clk() + D.MINUTE_REST_S)) < 1e-9
    assert D.MINUTE_REST_S == 60.0


def test_model_busy_moves_to_the_next_ranked_model_never_another_key_of_the_same_model():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    t0 = clk()
    a, leg = _first(cs, ldg, cands)
    clk.advance(1.0)
    refuse(cs, ldg, leg, D.MODEL_BUSY)
    st = ldg.model_state(H)
    assert st["state"] == "busy" and st["n"] == 1 and st["probe_due"] == clk() + D.PROBE_S[0]
    # decisions/0003: no copy gap before another model (it waited until t0 + MIN_COPY_GAP_S before)
    c = D.next_action(cs, cands, ldg, S, clk())
    assert (c.do, c.entry, c.role) == ("send", M38, "lead") and clk() - t0 == 1.0
    # a second 503 on the same model while busy pushes its probe further
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k09", clk()), cs.conv, GOOGLE)
    st = ldg.model_state(H)
    assert st["n"] == 2 and st["probe_due"] == clk() + D.PROBE_S[1]


def test_identical_lock_holds_the_conversation_on_the_domain_with_no_key_rest_and_no_busy_note():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(0.77)
    refuse(cs, ldg, leg, D.IDENTICAL_LOCK)
    held = clk() + D.LOCK_HOLD_S
    assert ldg.lock_until(GOOGLE, cs.conv, clk()) == held
    assert ldg.rest_until(leg.key, ldg.bucket_of(H)) <= clk()
    assert ldg.model_state(H)["state"] == "ok"
    b = D.next_action(cs, cands, ldg, S, clk())
    assert b.do == "wait" and b.until >= held - 1e-9
    # another domain takes the reply at once
    c = D.next_action(cs, cands + [other()], ldg, S, clk())
    assert (c.do, c.entry) == ("send", "other:calm-model")


def test_dead_connection_takes_the_next_key_at_once_and_the_key_rests():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(3.0)
    r = D.Refusal(D.DEAD_CONNECTION, leg.entry, leg.key, clk())
    ldg.refused(r, cs.conv, leg.domain, pool_size=15)
    cs.refused(r)
    assert abs(ldg.rest_until(leg.key, ldg.bucket_of(M36)) - (clk() + D.DROP_REST_S)) < 1e-9   # the key, every model
    b = D.next_action(cs, cands, ldg, S, clk())
    assert (b.do, b.entry) == ("send", H) and leg.key not in b.keys
    # a pool of fewer than 3 keys rests 5 s
    ldg2, clk2 = ledger()
    ldg2.refused(D.Refusal(D.DEAD_CONNECTION, H, "k00", clk2()), "c", GOOGLE, pool_size=2)
    assert abs(ldg2.rest_until("k00", ldg2.bucket_of(H)) - (clk2() + D.DROP_REST_SMALL_POOL_S)) < 1e-9
    assert (D.DROP_REST_S, D.DROP_REST_SMALL_POOL_S) == (30.0, 5.0)


def test_cache_refused_sends_again_once_on_the_same_key_and_remembers_the_model():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(1.0)
    refuse(cs, ldg, leg, D.CACHE_REFUSED)
    assert ldg.no_cache(H)
    b = D.next_action(cs, cands, ldg, S, clk())
    assert (b.do, b.entry, b.key, b.role, b.why) == ("send", H, leg.key, "retry", "cache")
    leg2 = send(cs, ldg, b)
    clk.advance(1.0)
    refuse(cs, ldg, leg2, D.CACHE_REFUSED)            # refused again without the cache: the request's fault
    ranked = dict((c.entry, why) for c, why in D.rank(cands, ldg, S, clk(), call=cs))
    assert ranked[H] == "refused"
    c = D.next_action(cs, cands, ldg, S, clk())
    assert c.entry != H


def test_too_big_moves_on_and_raises_the_first_refusal_when_every_model_refuses():
    ldg, clk = ledger()
    cs, cands = call(at=clk(), tokens=900_000), owner()
    first = None
    for n in range(len(cands)):
        a = D.next_action(cs, cands, ldg, S, clk())
        if a.do == "wait":
            clk.advance(a.until - clk())
            a = D.next_action(cs, cands, ldg, S, clk())
        assert a.do == "send"
        leg = send(cs, ldg, a)
        clk.advance(0.5)
        r = refuse(cs, ldg, leg, D.TOO_BIG, tokens=900_000)
        first = first or r
        assert ldg.window_le(leg.entry) == 900_000
    z = D.next_action(cs, cands, ldg, S, clk())
    assert (z.do, z.entry, z.why) == ("raise", first.entry, D.TOO_BIG)
    # a later call of that size skips the models known too small
    ranked = dict((c.entry, why) for c, why in D.rank(cands, ldg, S, clk(), call=call(conv="c2", tokens=860_000)))
    assert set(ranked.values()) == {"window"}


def test_model_missing_skips_the_model_for_six_hours():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(0.3)
    refuse(cs, ldg, leg, D.MODEL_MISSING)
    assert ldg.missing_until(H) == clk() + D.MISSING_S and D.MISSING_S == 6 * 3600.0
    b = D.next_action(cs, cands, ldg, S, clk())
    clk.advance(max(0.0, (b.until or clk()) - clk()))
    b = D.next_action(cs, cands, ldg, S, clk())
    assert b.do == "send" and b.entry == M38
    clk.advance(D.MISSING_S)
    ranked = dict((c.entry, why) for c, why in D.rank(cands, ldg, S, clk(), call=call(conv="c3")))
    assert ranked[H] == "lead"


def test_request_fault_asks_each_other_model_once_then_raises_the_first_refusal():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    asked, first = [], None
    while True:
        a = D.next_action(cs, cands, ldg, S, clk())
        if a.do == "wait":
            clk.advance(a.until - clk())
            continue
        if a.do == "raise":
            break
        leg = send(cs, ldg, a)
        asked.append(a.entry)
        clk.advance(0.4)
        r = refuse(cs, ldg, leg, D.REQUEST_FAULT)
        first = first or r
    assert asked == [H, M38, M37, M36, M35]
    assert (a.entry, a.why) == (H, D.REQUEST_FAULT)


def test_credential_and_billing_take_the_next_key_at_once():
    for kind in (D.CREDENTIAL, D.BILLING):
        ldg, clk = ledger()
        cs, cands = call(at=clk()), owner()
        a, leg = _first(cs, ldg, cands)
        clk.advance(0.2)
        refuse(cs, ldg, leg, kind)
        b = D.next_action(cs, cands, ldg, S, clk())
        assert (b.do, b.entry) == ("send", H) and leg.key not in b.keys


def test_an_empty_answer_takes_the_next_key_at_once():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(2.0)
    refuse(cs, ldg, leg, D.EMPTY)
    b = D.next_action(cs, cands, ldg, S, clk())
    # 1.9.1.1 K1 (owner point 117, decisions/0010): with a list, an empty answer moves to the next MODEL at once (his
    # Agent Zero 12-13: 46 empty answers of hydrogen on key after key); the next key of the same model only alone
    assert (b.do, b.entry) == ("send", M38)
    alone = [c for c in cands if c.entry == H]
    cs2 = call(conv="alone", at=clk())
    a2, leg2 = _first(cs2, ldg, alone)
    clk.advance(2.0)
    refuse(cs2, ldg, leg2, D.EMPTY)
    b2 = D.next_action(cs2, alone, ldg, S, clk())
    assert (b2.do, b2.entry) == ("send", H) and leg2.key not in b2.keys


def test_the_users_stop_raises_at_once():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a, leg = _first(cs, ldg, cands)
    refuse(cs, ldg, leg, D.USER_STOP)
    b = D.next_action(cs, cands, ldg, S, clk())
    assert (b.do, b.why) == ("raise", D.USER_STOP)
    cs2 = call(conv="c2", at=clk(), stopped=True)
    assert D.next_action(cs2, cands, ldg, S, clk()).do == "raise"


def test_the_users_own_max_total_wait_raises():
    ldg, clk = ledger()
    cs, cands = call(at=clk(), max_wait_s=30.0), owner()
    a, leg = _first(cs, ldg, cands)
    clk.advance(1.0)
    refuse(cs, ldg, leg, D.IDENTICAL_LOCK)
    b = D.next_action(cs, cands, ldg, S, clk())
    assert b.do == "wait" and b.until <= cs.started_at + 30.0 + 1e-9
    clk.advance(b.until - clk())
    assert D.next_action(cs, cands, ldg, S, clk()).do == "raise"


def test_with_text_shown_the_model_never_changes():
    ldg, clk = ledger()
    cs, cands = call(at=clk(), seen=True, seen_entry=M36), owner()
    a = D.next_action(cs, cands, ldg, S, clk())
    assert (a.do, a.entry) == ("send", M36)
    leg = send(cs, ldg, a)
    clk.advance(1.0)
    refuse(cs, ldg, leg, D.MODEL_BUSY)
    b = D.next_action(cs, cands, ldg, S, clk())
    assert b.do == "wait"                             # 3.6 is busy: it waits for 3.6, it does not move model
