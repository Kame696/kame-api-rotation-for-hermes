"""1.9.0.7: a busy state ends when the model answers, and stays ended (the owner's "oi" of 2026-12-05).

His Hermes, 10:11:00: "oi" took 236 s. calls.jsonl has ONE request, gemini-4-hydrogen, role ``retry``, first sign at
215 s; no other model was asked although his list holds four more. ``ledger.json`` (saved 10:15:17) still held all five
models busy from Google's storm of 2026-12-01 (n 158, 133, 105, 112, 100; last 503 at 09:52 that day), although
hydrogen had answered four times that morning:

1. A busy state never ended. ``Ledger.answered`` dropped the model's row, but the saved file kept it, and the next
   load (Hermes' save merges the file back into the live ledger every time) brought it back: nothing in the saved
   rows said the state had ended. From 2026-12-01 every call of his started on the retry path (calls.jsonl: 'retry'
   first legs on 12-01 and 12-05, 'lead' on 11-30).
2. On the retry path nothing helped a silent request: L2 and S1 need a usable model, the L3 same-model leg a usable
   leader, R6 a busy model ranked above the leader. So the reply waited for hydrogen's first word, or for the 600 s
   ceiling.

Now (both ports, one core): an answer, a probe heard and Clear pool save the END of the state, a row with n 0 at the
end's time; a load keeps whichever is later, the end or the busy row. And S1 asks as a lead is asked (MECHANISMS M6):
the next usable model, or, when none is usable, the next model whose probe is due (asking it is its probe).

Reached here: ``Ledger.refused`` (``_strike``), ``answered``, ``serving`` and ``clear_pool`` (``_end``), ``from_json``
(``_keep_later``) and ``next_action`` (``_stall_targets``, ``_l2_leg``, ``_leg_targets``).

3. After a storm, a list model below the leader kept its busy mark for as long as the main answered: R6 asks only a
   model that would lead, and L2, L9 and S1 asked only usable models. So once hydrogen answered again, his other models
   were never asked until hydrogen failed; when hydrogen then accepted a request and said nothing, the reply waited
   for the 600 s ceiling (617 s in the core, against 13.5 s with no mark left). Now, beside a usable leader, a model
   whose probe is due takes its calm place among the leg targets (asking it is its probe); R6 keeps the models that
   would lead, and the retry path keeps S1."""
from __future__ import annotations

import pytest

from decide_under_test import (D, GOOGLE, H, M35, M36, M37, M38, OWNER, FakeStats, call, ledger, owner, refuse,
                               send)

#: his rows: (entry, busy strikes, seconds after hydrogen's last 503); the age is 2026-12-01 09:52 -> 12-05 10:11
HIS_BUSY = ((H, 158, 0.0), (M36, 133, 6.7), (M37, 105, 9.9), (M35, 112, 8.7), (M38, 100, 12.3))
AGE_S = 329539.0
#: hydrogen's first words in model-health.json before the call (a thinking model: late point 12.5 s)
HIS_FIRST_WORDS = {H: [17.1, 5.1, 6.2, 2.7, 7.5]}


def his_file(wall_now):
    """The models table of his ledger.json at 10:11 (wall times, as saved)."""
    base = wall_now - AGE_S
    return {"schema": D.SCHEMA, "models": [[e, base - 58000.0, n, base + dt] for e, n, dt in HIS_BUSY]}


def his_ledger():
    ldg, clk = ledger()
    ldg.from_json(his_file(clk.wall()))
    return ldg, clk


def _until_send(cs, ldg, cands, stats, limit_s):
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(min(a.until - ldg.clock(), 1.0))      # the ports ask the core again every second
    return None


def test_his_file_reads_every_model_busy():
    ldg, _clk = his_ledger()
    assert all(ldg.model_state(e)["state"] == "busy" for e, _n, _dt in HIS_BUSY)


def test_his_oi_asks_a_second_model_at_the_stall_point_not_after_215_s():
    ldg, clk = his_ledger()
    cands, stats = owner(), FakeStats(words=HIS_FIRST_WORDS)
    t0 = clk()
    cs = call(at=t0)
    first = D.next_action(cs, cands, ldg, stats, clk())
    assert (first.entry, first.role) == (H, D.RETRY)            # every model read busy: the retry path, as live
    send(cs, ldg, first)                                          # hydrogen: no word for 215 s (live)
    a = _until_send(cs, ldg, cands, stats, limit_s=215.0)
    assert a is not None, "one request on hydrogen until its first word at 215 s"
    assert (a.entry, a.role, a.why) == (M38, D.LEG, D.WHY_STALL), a     # the next of his list, its probe due
    late = D.late_s(cands[0], stats)
    assert late == pytest.approx(12.5)
    assert clk() - t0 == pytest.approx(D.STALL_LATE_X * late)    # 25 s
    send(cs, ldg, a)
    # decisions/0008: while every request is silent, the next due model at twice the newest request's late point (3.8
    # is cold: 12 s), up to MAX_STALL_LEGS; before, one stall leg and nothing more
    b = _until_send(cs, ldg, cands, stats, limit_s=60.0)
    assert b is not None and (b.entry, b.role, b.why) == (M37, D.LEG, D.WHY_STALL), b
    assert clk() - t0 == pytest.approx(D.STALL_LATE_X * (late + D.COLD_LATE_S))   # 49 s


def test_on_his_file_a_due_model_takes_its_list_place_beside_a_usable_main():
    """His file with hydrogen and 3.7 answered since: the leg goes to 3.8, his second model, whose probe is long due,
    not to 3.7 because 3.8 still carried the storm's mark (point 33: "never chose the other models of his list")."""
    ldg, clk = his_ledger()
    ldg.answered(M37, "k01", "old", GOOGLE, at=clk())             # 3.7 answered: usable again
    ldg.answered(H, "k02", "old", GOOGLE, at=clk())               # the main too: it leads
    cands, stats = owner(), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    first = D.next_action(cs, cands, ldg, stats, clk())
    assert (first.entry, first.role) == (H, D.LEAD)
    send(cs, ldg, first)
    a = _until_send(cs, ldg, cands, stats, limit_s=60.0)
    assert a is not None, "no leg in 60 s"
    assert (a.entry, a.role, a.why) == (M38, D.LEG, D.WHY_TRIGGER), a
    assert clk() - t0 == pytest.approx(D.COLD_LATE_S)              # the leg time of a cold main, as with no mark


def after_a_storm(stale):
    """Google's storm: every model of his list one 503. Ten minutes later hydrogen answers again; the list models not
    in ``stale`` answered since, the others were not asked since and still read busy (their probe long due)."""
    ldg, clk = ledger()
    for e in OWNER:
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk()), "old", GOOGLE)
    clk.advance(600.0)
    ldg.answered(H, "k01", "old", GOOGLE, at=clk())
    for e in OWNER[1:]:
        if e not in stale:
            ldg.answered(e, "k02", "old", GOOGLE, at=clk())
    return ldg, clk


def first_leg_beside_a_silent_main(stale, limit_s=700.0):
    """Hydrogen leads, accepts the request and says nothing; ``(seconds, action)`` of the first other request."""
    ldg, clk = after_a_storm(stale)
    cands, stats = owner(), FakeStats(words=HIS_FIRST_WORDS)
    t0 = clk()
    cs = call(at=t0)
    first = D.next_action(cs, cands, ldg, stats, clk())
    assert (first.entry, first.role) == (H, D.LEAD)
    send(cs, ldg, first)
    a = _until_send(cs, ldg, cands, stats, limit_s=limit_s)
    assert a is not None, f"no other request in {limit_s} s"
    return (clk() - t0, a), (cs, ldg, clk, cands, stats)


def test_after_a_storm_a_silent_main_hands_the_reply_on_at_the_leg_time_not_at_the_600_s_ceiling():
    (at, a), _ = first_leg_beside_a_silent_main(stale=OWNER[1:])
    (at_clean, clean), _ = first_leg_beside_a_silent_main(stale=())
    assert (clean.entry, clean.why) == (M38, D.WHY_TRIGGER)
    assert (a.entry, a.role, a.why) == (M38, D.LEG, D.WHY_TRIGGER), a       # before: hydrogen's 2nd key, then 600 s
    assert at == pytest.approx(at_clean) == pytest.approx(12.5)              # a mark long due costs nothing


def test_after_a_storm_his_list_order_comes_back():
    """3.8 and 3.7 still marked, 3.6 answered since: the leg goes to 3.8, his order, not to 3.6."""
    (_at, a), _ = first_leg_beside_a_silent_main(stale=(M38, M37))
    assert (a.entry, a.why) == (M38, D.WHY_TRIGGER), a


def test_a_marked_model_still_busy_costs_one_fast_refusal_and_the_next_is_asked_at_once():
    (_at, a), (cs, ldg, clk, cands, stats) = first_leg_beside_a_silent_main(stale=(M38, M37))
    leg = send(cs, ldg, a)
    clk.advance(1.0)                                                         # Google's usual 503: about 1 s (F5)
    refuse(cs, ldg, leg, D.MODEL_BUSY)
    b = D.next_action(cs, cands, ldg, stats, clk())
    assert (b.do, b.entry, b.why) == ("send", M37, D.WHY_REPLACE), b       # L9: the next in his order, at once
    assert ldg.model_state(M38)["state"] == "busy" and ldg.model_state(M38)["n"] == 2


def test_a_main_that_speaks_in_time_asks_no_marked_model():
    """The common case costs nothing: no probe of a model below the leader, no leg once the main has spoken."""
    ldg, clk = after_a_storm(stale=OWNER[1:])
    cands, stats = owner(), FakeStats(words=HIS_FIRST_WORDS)
    cs = call(at=clk())
    leg = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    for _ in range(12):                                                      # 12 s: hydrogen's leg time is 12.5 s
        clk.advance(1.0)
        a = D.next_action(cs, cands, ldg, stats, clk())
        assert a.do == "wait", a
    cs.sign(leg.entry, leg.key, clk())                                       # its first word at 12 s
    clk.advance(60.0)
    assert D.next_action(cs, cands, ldg, stats, clk()).do == "wait"
    assert cs.sends == 1


def test_the_retry_path_keeps_s1_when_every_model_is_busy():
    """Nothing usable (the leader itself is a retry): the second model still waits for S1's stall point, as before."""
    ldg, clk = his_ledger()
    cands, stats = owner(), FakeStats(words=HIS_FIRST_WORDS)
    t0 = clk()
    cs = call(at=t0)
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    a = _until_send(cs, ldg, cands, stats, limit_s=60.0)
    assert a is not None, "no leg in 60 s"
    assert (a.entry, a.why) == (M38, D.WHY_STALL) and clk() - t0 == pytest.approx(25.0)


def test_an_answer_ends_the_busy_state_and_reloading_the_old_file_does_not_bring_it_back():
    """Hermes' save loads the merged file into the live ledger: an older busy row must not undo a later answer."""
    ldg, clk = his_ledger()
    clk.advance(5.0)
    ldg.answered(H, "k00", "conv-1", GOOGLE)
    assert ldg.model_state(H)["state"] == "ok"
    ldg.from_json(his_file(clk.wall() - 5.0))                      # the file as it was before the answer
    assert ldg.model_state(H)["state"] == "ok"
    assert ldg.model_state(M36)["state"] == "busy"                # the others never answered


def test_a_saved_end_ends_the_state_in_a_ledger_that_still_holds_it():
    """Another process (a second profile, or the next Hermes start) reads the end and drops its older busy row."""
    ldg, clk = his_ledger()
    ldg.answered(H, "k00", "conv-1", GOOGLE)
    doc = ldg.to_json()
    row = next(r for r in doc["models"] if r[0] == H)
    assert row[2] == 0 and row[3] == pytest.approx(clk.wall())    # the end, at its time
    other, _ = ledger(clk)
    other.from_json(his_file(clk.wall()))
    assert other.model_state(H)["state"] == "busy"
    other.from_json(doc)
    assert other.model_state(H)["state"] == "ok"


def test_a_503_after_the_end_is_a_new_busy_state_and_beats_the_end():
    ldg, clk = his_ledger()
    ldg.answered(H, "k00", "conv-1", GOOGLE)
    end_doc = ldg.to_json()
    clk.advance(30.0)
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k01", clk()), "conv-1", GOOGLE)
    st = ldg.model_state(H)
    assert st["state"] == "busy" and st["n"] == 1                 # a fresh count, not the 159th strike
    assert st["probe_due"] == pytest.approx(clk() + D.PROBE_S[0])
    ldg.from_json(end_doc)                                         # an older end does not undo a later 503
    assert ldg.model_state(H)["state"] == "busy"
    other, _ = ledger(clk)
    other.from_json(end_doc)
    other.from_json(ldg.to_json())
    assert other.model_state(H)["n"] == 1


def test_a_heard_probe_and_clear_pool_end_the_state_the_same_way():
    ldg, clk = his_ledger()
    ldg.serving(M38)
    clk.advance(1.0)
    ldg.clear_pool()
    assert all(ldg.model_state(e)["state"] == "ok" for e, _n, _dt in HIS_BUSY)
    ldg.from_json(his_file(clk.wall() - 1.0))
    assert all(ldg.model_state(e)["state"] == "ok" for e, _n, _dt in HIS_BUSY)
    fresh, _ = ledger(clk)
    fresh.from_json(ldg.to_json())
    assert all(fresh.model_state(e)["state"] == "ok" for e, _n, _dt in HIS_BUSY)


def test_a_won_call_ends_the_slow_window_for_good():
    ldg, clk = ledger()
    ldg.slow(H, M38, clk())
    clk.advance(2.0)
    ldg.slow(H, M38, clk())
    before = ldg.to_json()
    clk.advance(1.0)
    ldg.answered(H, "k00", "conv-1", GOOGLE)
    assert ldg.slow_state(H, clk()) is None
    ldg.from_json(before)
    assert ldg.slow_state(H, clk()) is None
    clk.advance(1.0)
    ldg.slow(H, M38, clk())                                         # beaten again: a first window, not the third
    assert ldg.slow_state(H, clk()) == (True, M38, clk() + D.SLOW_S[0])
