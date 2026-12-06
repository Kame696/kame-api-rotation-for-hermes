"""1.9.0.7 decisions/0003: the first word after a bad start (hermes/STATE blocking 2, owner point 28).

The comparator showed 1.9.0.7's first turn slower than 1.9.0.6 and 1.8.3.1 after a bad start (main503 3.95 s vs
2.0, onespent 4.86 vs 2.28). Two causes, both in the shared core:

1. The copy gap held every copy of the conversation on the endpoint host, across models and calls: after the main's
   fast 503 the next model waited 2 s after the refused send. The owner's real calls show no such need (a copy sent
   right after a 503 is refused "identical" no more often than one sent later), so the gap now separates two copies
   of one call's request on ONE model only.
2. A main model spent for the day had its 14 keys asked one by one before the reply moved on (about 11 s live, once
   an hour). Now (D1) the next model is asked at once beside the main's walk, which goes on one key at a time, at
   most DAY_WALK_KEYS keys of the main per call; the first to answer wins.

The shape is the owner's: main gemini-4-hydrogen, list 3.8/3.7/3.6/3.5, 15 keys on one Google project per key.
"""
from __future__ import annotations

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, owner, refuse, send


def _act(cs, ldg, cands, stats):
    return D.next_action(cs, cands, ldg, stats, ldg.clock())


# --------------------------------------------------------------------------------------------- 1. the copy gap
def test_after_the_mains_fast_503_the_next_model_is_asked_at_once():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    cs = call(at=clk())
    main = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert main.entry == H
    clk.advance(0.3)                                          # the comparator's 503; live the median is ~1 s
    refuse(cs, ldg, main, D.MODEL_BUSY)
    nxt = _act(cs, ldg, cands, stats)
    assert (nxt.do, nxt.entry, nxt.role) == ("send", M38, "lead"), nxt   # no 2 s wait before another model


def test_a_new_call_of_the_conversation_is_not_held_by_the_last_calls_copy():
    """A tool step's next API call (or the next turn) leaves at once, even on the same model a moment later."""
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    first = call(at=clk())
    leg = send(first, ldg, _act(first, ldg, cands, stats))
    clk.advance(1.0)
    first.close(leg.entry, leg.key)                          # answered
    clk.advance(0.2)
    second = call(at=clk())
    nxt = _act(second, ldg, cands, stats)
    assert (nxt.do, nxt.entry) == ("send", H), nxt


def test_two_copies_of_one_call_on_one_model_keep_the_gap():
    ldg, clk = ledger()
    cs = call(at=clk())
    ldg.sent(H, "k00", cs.conv, GOOGLE, at=clk())
    t0 = clk()
    assert ldg.copy_gap_until(GOOGLE, cs.conv, clk(), H, cs.started_at) == t0 + D.MIN_COPY_GAP_S
    assert ldg.copy_gap_until(GOOGLE, cs.conv, clk(), M38, cs.started_at) == 0.0        # another model: now
    later = clk() + 0.5
    assert ldg.copy_gap_until(GOOGLE, cs.conv, later, H, later) == 0.0                   # another call: now
    assert ldg.copy_gap_until(GOOGLE, cs.conv, clk()) == t0 + D.MIN_COPY_GAP_S           # no filter: as before


def test_the_identical_lock_still_holds_every_model_of_the_conversation():
    """Unchanged: once Google refuses the payload as identical, the conversation holds LOCK_HOLD_S on the host."""
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    cs = call(at=clk())
    main = send(cs, ldg, _act(cs, ldg, cands, stats))
    clk.advance(0.3)
    refuse(cs, ldg, main, D.IDENTICAL_LOCK)
    nxt = _act(cs, ldg, cands, stats)
    assert nxt.do == "wait" and nxt.until >= clk() + D.LOCK_HOLD_S - 0.3 - 1e-9, nxt


# ------------------------------------------------------------------------------------- 2. D1, a spent main model
def _spent_main_start():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    cs = call(at=clk())
    first = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert first.entry == H
    clk.advance(0.2)
    refuse(cs, ldg, first, D.DAY_SPENT)                       # the main's day, first key
    return ldg, clk, cands, stats, cs


def test_a_main_refused_for_the_day_races_the_next_model_at_once():
    ldg, clk, cands, stats, cs = _spent_main_start()
    walk = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert (walk.entry, walk.role) == (H, "lead") and walk.key != "k00"   # the main's next key
    beside = _act(cs, ldg, cands, stats)
    assert (beside.do, beside.entry) == ("send", M38), beside            # the next model at once, not after 14 keys
    assert clk() - cs.started_at <= 0.2 + 1e-9


def test_a_slow_first_day_refusal_still_races_the_next_model_at_once():
    """2026-12-03 comparator trace: a first day refusal noted past FAST_REFUSAL_S (a cold start, a loaded PC, a slow
    Google) stayed one of the call's copies, so L5 held the next model's leg and the main's 14 keys were asked one by
    one before it (15 requests, the ~11 s freeze D1 removed). A quota refusal is decided at the door, however long it
    took to come back: it is never a copy of the conversation."""
    for slow in (D.FAST_REFUSAL_S + 0.5, 3 * D.FAST_REFUSAL_S):
        ldg, clk = ledger()
        cands, stats = owner(), FakeStats()
        cs = call(at=clk())
        first = send(cs, ldg, _act(cs, ldg, cands, stats))
        clk.advance(slow)
        refuse(cs, ldg, first, D.DAY_SPENT)
        walk = send(cs, ldg, _act(cs, ldg, cands, stats))
        assert (walk.entry, walk.key) != (H, first.key)
        beside = _act(cs, ldg, cands, stats)
        assert (beside.do, beside.entry) == ("send", M38), (slow, beside)


def test_the_mains_walk_goes_on_beside_the_reply_one_key_at_a_time_and_stops_at_day_walk_keys():
    ldg, clk, cands, stats, cs = _spent_main_start()
    walk = send(cs, ldg, _act(cs, ldg, cands, stats))
    reply = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert reply.entry == M38
    assert _act(cs, ldg, cands, stats).do == "wait"              # one key of the main at a time
    asked = {"k00", walk.key}
    clk.advance(0.2)
    refuse(cs, ldg, walk, D.DAY_SPENT)
    for _ in range(20):
        a = _act(cs, ldg, cands, stats)
        assert a.do == "wait" or a.entry == H, a                 # nothing but the main's walk beside the reply
        if a.do == "wait":
            break
        nxt = send(cs, ldg, a)
        assert nxt.key not in asked
        asked.add(nxt.key)
        assert _act(cs, ldg, cands, stats).do == "wait"          # one key of the main at a time
        clk.advance(0.2)
        refuse(cs, ldg, nxt, D.DAY_SPENT)
    told = sum(1 for r in cs.refusals if r.kind == D.DAY_SPENT and r.entry == H)
    assert told == D.DAY_WALK_KEYS, told                         # the rest of the keys wait for the next calls
    assert [leg.entry for leg in cs.legs] == [M38]               # the reply runs on


def test_a_main_key_whose_day_is_back_answers_for_the_reply_and_is_not_judged_slow():
    ldg, clk, cands, stats, cs = _spent_main_start()
    walk = send(cs, ldg, _act(cs, ldg, cands, stats))
    reply = send(cs, ldg, _act(cs, ldg, cands, stats))
    clk.advance(1.0)
    D.note_win(cs, cands, ldg, FakeStats(words={H: [9.0] * 10}), H, walk.key, clk(), first_word_s=1.0)
    assert ldg.slow_state(H) is None
    # and the reverse: the list model wins while the main's walk leg is still out - the main is spent, not slow
    ldg2, clk2, cands2, stats2, cs2 = _spent_main_start()
    walk2 = send(cs2, ldg2, _act(cs2, ldg2, cands2, stats2))
    reply2 = send(cs2, ldg2, _act(cs2, ldg2, cands2, stats2))
    clk2.advance(1.0)
    D.note_win(cs2, cands2, ldg2, FakeStats(words={H: [9.0] * 10}), M38, reply2.key, clk2(), first_word_s=1.0)
    assert ldg2.slow_state(H) is None
    assert walk2.entry == H and reply.entry == M38


def _busy_main_then_day_on_38():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    cs = call(at=clk())
    main = send(cs, ldg, _act(cs, ldg, cands, stats))
    clk.advance(0.3)
    refuse(cs, ldg, main, D.MODEL_BUSY)
    first = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert first.entry == M38
    clk.advance(0.2)
    refuse(cs, ldg, first, D.DAY_SPENT)
    return ldg, clk, cands, stats, cs


def test_a_list_model_refused_for_the_day_races_the_next_model_too():
    """The comparator's ``midspent`` (the main busy, 3.8 spent on every key): the reply moved to 3.8 asked its 14 keys
    one by one before 3.7 (first turn 5 s vs 2.2 s on 1.9.0.6). Now 3.7 is asked at once beside 3.8's walk."""
    ldg, clk, cands, stats, cs = _busy_main_then_day_on_38()
    walk = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert walk.entry == M38 and walk.key != "k00"
    beside = _act(cs, ldg, cands, stats)
    assert (beside.do, beside.entry) == ("send", M37), beside


def test_when_every_model_is_spent_each_other_model_is_asked_once_not_walked_twice():
    """The comparator's ``daily`` (most keys of every model spent): the walk stays on 3.8, one key at a time; 3.7,
    3.6 and 3.5 are each asked once beside it, and nothing walks a second spent model at the same pace."""
    ldg, clk, cands, stats, cs = _busy_main_then_day_on_38()
    walk = send(cs, ldg, _act(cs, ldg, cands, stats))
    asked = []
    for _ in range(10):
        a = _act(cs, ldg, cands, stats)
        if a.do != "send" or a.entry == M38:
            break
        leg = send(cs, ldg, a)
        asked.append(leg.entry)
        clk.advance(0.2)
        refuse(cs, ldg, leg, D.DAY_SPENT)
    assert asked == [M37, M36, M35], asked
    assert walk in cs.legs and [leg.entry for leg in cs.legs] == [M38]
    nxt = _act(cs, ldg, cands, stats)
    assert nxt.do == "wait", nxt                                  # 3.8's walk is the lead's: one key at a time


def test_a_main_with_no_key_left_is_not_walked():
    """When the main has no free key, nothing of it is asked: the list model leads alone."""
    ldg, clk = ledger()
    cands, stats = owner(keys=KEYS[:1]), FakeStats()
    cs = call(at=clk())
    main = send(cs, ldg, _act(cs, ldg, cands, stats))
    clk.advance(0.2)
    refuse(cs, ldg, main, D.DAY_SPENT)
    lead = send(cs, ldg, _act(cs, ldg, cands, stats))
    assert lead.entry == M38
    assert _act(cs, ldg, cands, stats).do == "wait"
    assert M37 not in {leg.entry for leg in cs.legs}
