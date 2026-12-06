"""1.9.0.7 S2 ``_lock``: the identical-payload lock ledger (PLAN_1.9.0.7.md 1.1 ``identical_lock``, 1.2, L5).

No copy of the conversation goes to the domain within ``LOCK_HOLD_S`` of a refusal, on any key or model, legs
included; each refused copy renews the hold; another domain takes the reply at once; 120 s after its last event the
entry is forgotten. The conversation is everything up to and including the first user message (P1's ``_stem``)."""
from __future__ import annotations

import hashlib
import json

import pytest

from decide_under_test import (D, GOOGLE, H, M36, M38, OTHER, FakeStats, call, ledger, other, owner, refuse,
                               send)

S = FakeStats()


def _locked_call():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    a = D.next_action(cs, cands, ldg, S, clk())
    leg = send(cs, ldg, a)
    clk.advance(0.8)
    refuse(cs, ldg, leg, D.IDENTICAL_LOCK)
    return ldg, clk, cs, cands


def test_no_copy_of_the_conversation_reaches_the_domain_for_40_s_on_any_key_or_model():
    ldg, clk, cs, cands = _locked_call()
    refused_at = clk()
    while clk() < refused_at + D.LOCK_HOLD_S - 0.01:
        a = D.next_action(cs, cands, ldg, S, clk())
        assert a.do == "wait", (clk() - refused_at, a)
        assert a.until > clk()
        clk.advance(min(a.until - clk(), 3.7))
    clk.advance(refused_at + D.LOCK_HOLD_S - clk())
    a = D.next_action(cs, cands, ldg, S, clk())
    assert (a.do, a.entry) == ("send", H)
    assert D.LOCK_HOLD_S == 40.0


def test_an_open_leg_on_the_domain_gets_no_new_google_leg_while_the_lock_holds():
    ldg, clk = ledger()
    cs, cands = call(at=clk()), owner()
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, S, clk()))
    clk.advance(2.0)
    # a leg on another model was open too, and its copy came back "identical"
    leg = cs.open(D.Action("send", entry=M36, key="k05", role="leg", domain=GOOGLE, why="trigger"), "k05", clk())
    ldg.sent(M36, "k05", cs.conv, GOOGLE, at=clk(), role="leg", lead=H)
    clk.advance(0.8)
    refuse(cs, ldg, leg, D.IDENTICAL_LOCK)
    for _ in range(40):
        clk.advance(1.0)
        a = D.next_action(cs, cands, ldg, S, clk())
        if clk() < ldg.lock_until(GOOGLE, cs.conv, clk()):
            assert a.do == "wait"
    assert lead in cs.legs                             # the paid lead leg is still open


def test_each_refused_copy_renews_the_hold():
    ldg, clk, cs, cands = _locked_call()
    first = clk()
    clk.advance(30.0)
    # a copy that left before the lock was known comes back refused too
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, M38, "k03", clk()), cs.conv, GOOGLE)
    assert ldg.lock_until(GOOGLE, cs.conv, clk()) == clk() + D.LOCK_HOLD_S
    assert ldg.lock_until(GOOGLE, cs.conv, clk()) > first + D.LOCK_HOLD_S


def test_another_domain_takes_the_reply_at_once():
    ldg, clk, cs, cands = _locked_call()
    a = D.next_action(cs, cands + [other()], ldg, S, clk())
    assert (a.do, a.entry, a.domain) == ("send", "other:calm-model", OTHER)


def test_another_conversation_on_the_same_domain_is_not_held():
    ldg, clk, cs, cands = _locked_call()
    a = D.next_action(call(conv="another", at=clk()), cands, ldg, S, clk())
    assert (a.do, a.entry) == ("send", H)


def test_the_lock_is_forgotten_120_s_after_its_last_event():
    ldg, clk, cs, cands = _locked_call()
    assert ldg.to_json()["locks"]
    clk.advance(D.LOCK_MEMORY_S + 0.1)
    assert ldg.lock_until(GOOGLE, cs.conv, clk()) == 0.0
    ldg.sent(H, "k01", "unrelated", GOOGLE, at=clk())            # any later event prunes the old entries
    assert [row for row in ldg.to_json()["locks"] if row[1] == cs.conv] == []
    assert D.LOCK_MEMORY_S == 120.0


def test_the_lock_survives_a_save_and_a_load():
    ldg, clk, cs, cands = _locked_call()
    until = ldg.lock_until(GOOGLE, cs.conv, clk())
    data = json.loads(json.dumps(ldg.to_json()))
    fresh = D.Ledger(clk, clk.wall).from_json(data)
    assert abs(fresh.lock_until(GOOGLE, cs.conv, clk()) - until) < 1e-6


def _p1_stem(messages):
    head = []
    for m in messages:
        head.append(m)
        if isinstance(m, dict) and m.get("role") == "user":
            break
    return hashlib.sha1(json.dumps(head, sort_keys=True, default=str).encode()).hexdigest()


def test_the_conversation_is_everything_up_to_the_first_user_message():
    base = [{"role": "system", "content": "s"}, {"role": "user", "content": "pergunta 1"}]
    step = base + [{"role": "assistant", "content": "", "tool_calls": [{"id": "t1"}]},
                   {"role": "tool", "tool_call_id": "t1", "content": "r"}]
    nxt = step + [{"role": "user", "content": "pergunta 2"}]
    assert D.conversation_fp(base) == D.conversation_fp(step) == D.conversation_fp(nxt) == _p1_stem(base)
    assert D.conversation_fp([{"role": "system", "content": "other"}] + base[1:]) != D.conversation_fp(base)
    assert len(D.conversation_fp(base)) == 40
    assert D.conversation_fp([]) == D.conversation_fp(None)


def test_copies_are_spaced_by_the_copy_gap_and_legs_by_the_copies_in_60_s():
    """B0.4 C4 (changed): the copy gap spaces every copy of the conversation (all calls); the copies a leg needs room
    under are its OWN call's on that domain in the last 60 s (``CallState.copies``)."""
    ldg, clk = ledger()
    conv = "c"
    ldg.sent(H, "k00", conv, GOOGLE, at=clk())
    assert ldg.copy_gap_until(GOOGLE, conv, clk()) == clk() + D.MIN_COPY_GAP_S
    clk.advance(D.MIN_COPY_GAP_S)
    assert ldg.copy_gap_until(GOOGLE, conv, clk()) == 0.0
    for n in range(1, 5):                                  # copies of other calls: spaced by the gap, never counted
        ldg.sent(M38, f"k0{n}", conv, GOOGLE, at=clk())
        clk.advance(D.MIN_COPY_GAP_S)
    assert ldg.copy_gap_until(GOOGLE, conv, clk()) == 0.0
    with pytest.raises(TypeError):
        ldg.copy_gap_until(GOOGLE, conv, clk(), leg=True)    # the ledger keeps the gap only
    cs = call(conv=conv, at=clk())
    t0 = clk()
    for n in range(D.MAX_COPIES_60S):
        cs.open(D.Action("send", entry=M36, role="lead" if n == 0 else "leg", domain=GOOGLE), f"k1{n}", clk())
        clk.advance(D.MIN_COPY_GAP_S)
    assert cs.copies == [(t0 + n * D.MIN_COPY_GAP_S, GOOGLE) for n in range(D.MAX_COPIES_60S)]
    assert cs.copies_until(GOOGLE, clk()) == t0 + D.COPY_WINDOW_S      # a leg waits for its call's oldest to age
    assert cs.copies_until(OTHER, clk()) == 0.0
    clk.advance(t0 + D.COPY_WINDOW_S - clk())
    assert cs.copies_until(GOOGLE, clk()) == 0.0
