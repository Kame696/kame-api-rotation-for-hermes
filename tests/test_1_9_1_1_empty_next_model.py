"""1.9.1.1 K1 (owner point 117): an empty answer moves the reply to the next model, and that model waits behind for
the conversation.

His Agent Zero, 2026-12-13 18:54-21:06, chat "PC Full Access" (computer use): gemini-4-hydrogen answered empty 46
times. Each Agent Zero call asked hydrogen on three keys (5-38 s each, all empty), Agent Zero called again, and KAME led
hydrogen again. He wrote "O que está acontecendo?" and "Pause tudo e me responda"; four messages never got an answer.
1.0.6's rule (an empty answer: the next key of the SAME model) was written for a key-level fault; here the model was
empty for that conversation on every key. Now: the first empty answer of a model moves the call to the next usable
model at once, and the model is held behind in that conversation (10 min, doubling while it repeats, an answer of it
there ends the hold). It stays usable, last: with no other model it is still asked (never idle, P2).
Runs on both copies of the core (KAME_DECIDE_UNDER_TEST=<agent-zero kame_decide.py>).
"""
from __future__ import annotations

from decide_under_test import D, H, M38, M37, FakeStats, call, ledger, owner, refuse, send

CONV = "pc-full-access"


def _first_send(cs, ldg, clk, stats):
    act = D.next_action(cs, owner(), ldg, stats, clk())
    assert act.do == "send", act
    return act, send(cs, ldg, act)


def test_an_empty_answer_moves_the_call_to_the_next_model_not_the_next_key():
    ldg, clk = ledger()
    stats = FakeStats()
    cs = call(conv=CONV, at=clk())
    act, leg = _first_send(cs, ldg, clk, stats)
    assert act.entry == H
    clk.advance(12.0)
    refuse(cs, ldg, leg, D.EMPTY)
    act2 = D.next_action(cs, owner(), ldg, stats, clk())
    assert act2.do == "send" and act2.entry == M38, act2        # before: hydrogen again, on its next key


def test_the_next_call_of_that_conversation_leads_the_next_model_while_the_hold_runs():
    ldg, clk = ledger()
    stats = FakeStats()
    cs = call(conv=CONV, at=clk())
    _act, leg = _first_send(cs, ldg, clk, stats)
    refuse(cs, ldg, leg, D.EMPTY)
    act = D.next_action(cs, owner(), ldg, stats, clk())
    leg2 = send(cs, ldg, act)
    ldg.answered(leg2.entry, leg2.key, CONV, leg2.domain, at=clk())
    clk.advance(30.0)
    cs2 = call(conv=CONV, at=clk())                              # Agent Zero's next call, same chat
    assert D.next_action(cs2, owner(), ldg, stats, clk()).entry == M38
    other = call(conv="another-chat", at=clk())                  # another conversation: the main leads
    assert D.next_action(other, owner(), ldg, stats, clk()).entry == H
    clk.advance(D.EMPTY_HOLD_S + 1.0)                            # the hold ends: the main comes back
    cs3 = call(conv=CONV, at=clk())
    assert D.next_action(cs3, owner(), ldg, stats, clk()).entry == H


def test_the_hold_doubles_while_it_repeats_and_an_answer_ends_it():
    ldg, clk = ledger()
    stats = FakeStats()
    for _ in range(2):
        cs = call(conv=CONV, at=clk())
        _act, leg = _first_send(cs, ldg, clk, stats)
        assert leg.entry == H
        refuse(cs, ldg, leg, D.EMPTY)
        D.next_action(cs, owner(), ldg, stats, clk())
        clk.advance(D.EMPTY_HOLD_S + 1.0)
    # second empty: held twice as long, so one hold later it is still behind
    assert D.next_action(call(conv=CONV, at=clk()), owner(), ldg, stats, clk()).entry == M38
    ldg.answered(H, "k03", CONV, "generativelanguage.googleapis.com", at=clk())
    assert D.next_action(call(conv=CONV, at=clk()), owner(), ldg, stats, clk()).entry == H


def test_one_empty_per_call_counts_once_however_many_keys_answered_empty():
    ldg, clk = ledger()
    cs = call(conv=CONV, at=clk())
    for k in ("k00", "k01", "k02"):
        cs.refused(D.Refusal(D.EMPTY, H, k, clk()))
    D.next_action(cs, [c for c in owner() if c.entry == H], ldg, FakeStats(), clk())
    D.next_action(cs, [c for c in owner() if c.entry == H], ldg, FakeStats(), clk())
    assert ldg.empty_until(H, CONV, clk()) == clk() + D.EMPTY_HOLD_S


def test_with_no_other_model_the_held_one_is_still_asked_on_its_next_key():
    ldg, clk = ledger()
    only = [c for c in owner() if c.entry == H]
    cs = call(conv=CONV, at=clk())
    act = D.next_action(cs, only, ldg, FakeStats(), clk())
    leg = send(cs, ldg, act)
    clk.advance(5.0)                                             # his empties took 5-38 s
    refuse(cs, ldg, leg, D.EMPTY)
    act2 = D.next_action(cs, only, ldg, FakeStats(), clk())
    assert act2.do == "send" and act2.entry == H and leg.key not in act2.keys


def test_other_models_busy_the_held_main_still_answers_before_any_wait():
    ldg, clk = ledger()
    for e in (M38, M37, "gemini:gemini-3.6-flash", "gemini:gemini-3.5-flash"):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k09", clk()), CONV, "generativelanguage.googleapis.com")
    cs = call(conv=CONV, at=clk())
    act = D.next_action(cs, owner(), ldg, FakeStats(), clk())
    leg = send(cs, ldg, act)
    clk.advance(5.0)                                             # his empties took 5-38 s
    refuse(cs, ldg, leg, D.EMPTY)
    act2 = D.next_action(cs, owner(), ldg, FakeStats(), clk())
    assert act2.do == "send" and act2.entry == H


def test_the_hold_never_passes_its_ceiling_and_rank_names_the_held_place():
    ldg, clk = ledger()
    for _ in range(10):
        ldg.empty(H, CONV, at=clk())
    assert ldg.empty_until(H, CONV, clk()) == clk() + D.EMPTY_HOLD_MAX_S
    places = dict((c.entry, why) for c, why in D.rank(owner(), ldg, FakeStats(), clk(), conv=CONV))
    assert places[H] == D.R_EMPTY and D.R_EMPTY in D.USABLE
    cs = call(conv="x", at=clk())
    cs.refused(D.Refusal(D.EMPTY, M37, "k01", clk()))
    assert cs.empty_entries() == {M37}
