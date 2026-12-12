"""1.9.0.9 (owner point 102): a leg on a model KAME knows to be slower than the reply's lead is not given more time.

His Hermes, 2026-12-08 08:52:31 ("estamos perto da ww3?"): gemini-4-hydrogen led and said nothing for 83 s; L2's
trigger leg asked gemini-3.6-flash at +25 s; S1's stall leg (3.5) left only at +76 s, because S1 waited until EVERY
open leg was silent past twice its own late point, and 3.6's own late point is ~25 s (median first word ~17 s): 25 +
2 x 25.5. 3.6 answered at +83 s. The owner: "não deveria ter rotacionado ou feito racing" before a minute.

The rule now: a leg on a WARM model whose late point is longer than the lead's is held to the lead's late point; a
cold leg (nothing learned) keeps its own, so S1's calibration (decisions/0005, the old stall tests) is untouched.
The user's wait is measured on the lead's clock, not on the slowest model's.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M35, M36, M37, M38, FakeStats, call, ledger, owner, send


def _until_send(cs, ldg, cands, stats, limit_s=300.0):
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(a.until - ldg.clock())
    return None


def _history(ldg, entry=H, calls=40):
    for n in range(calls):
        ldg.sent(entry, "k14", f"past-{n}", GOOGLE, at=ldg.clock() - 5000.0 + n)


def _walk(cs, ldg, cands, stats, t0, sends=3, limit_s=300.0):
    send(cs, ldg, D.next_action(cs, cands, ldg, stats, ldg.clock()))
    asked = []
    while len(asked) < sends:
        a = _until_send(cs, ldg, cands, stats, limit_s=limit_s)
        if a is None:
            break
        asked.append((round(ldg.clock() - t0, 6), a.entry, a.why))
        send(cs, ldg, a)
    return asked


def _owner_0852():
    """His learned record that morning: hydrogen fast (first words ~5 s), 3.6 and 3.5 healthy but slow (~17 s), 3.8
    and 3.7 sick from the 12-06 storm."""
    return FakeStats(words={H: [5.0] * 10, M36: [17.0] * 10, M35: [17.0] * 10},
                     rates={M38: (1, 10), M37: (2, 10), M36: (10, 10), M35: (10, 10)})


def test_his_0852_reply_asks_the_next_model_on_the_leads_clock_not_the_slow_legs():
    ldg, clk = ledger()
    _history(ldg)
    cands, stats = owner(), _owner_0852()
    by = {c.entry: c for c in cands}
    late_h, late_36 = D.late_s(by[H], stats), D.late_s(by[M36], stats)
    assert late_36 > late_h, (late_36, late_h)                     # 3.6 is known to be the slower model
    t0 = clk()
    cs = call(at=t0)
    asked = _walk(cs, ldg, cands, stats, t0, sends=2)
    first, second = asked
    assert first[1] == M36, asked                                 # the healthy model takes the first leg
    t1 = first[0]
    assert second[2] == D.WHY_STALL, asked
    assert second[0] == pytest.approx(max(D.STALL_LATE_X * late_h, t1 + D.STALL_LATE_X * late_h)), asked
    assert second[0] < t1 + D.STALL_LATE_X * late_36, "before 1.9.0.9 it waited for 3.6's own late point twice"


def test_a_leg_on_a_faster_known_model_keeps_its_own_late_point():
    """The cap only shortens: a leg faster than the lead is never given the lead's longer time."""
    ldg, clk = ledger()
    _history(ldg)
    cands = owner()
    stats = FakeStats(words={H: [17.0] * 10, M38: [5.0] * 10, M37: [5.0] * 10},
                      rates={M38: (10, 10), M37: (10, 10)})
    by = {c.entry: c for c in cands}
    late_h, late_38 = D.late_s(by[H], stats), D.late_s(by[M38], stats)
    assert late_38 < late_h
    t0 = clk()
    cs = call(at=t0)
    asked = _walk(cs, ldg, cands, stats, t0, sends=2)
    first = asked[0]
    assert first[1] == M38, asked
    stall = [a for a in asked if a[2] == D.WHY_STALL]
    assert stall, asked
    assert stall[0][0] == pytest.approx(max(D.STALL_LATE_X * late_h, first[0] + D.STALL_LATE_X * late_38)), asked


def test_a_cold_leg_keeps_its_own_late_point_as_s1_was_calibrated():
    """Nothing learned about the leg's model: S1's rule as decisions/0005 set it (the old stall tests pin the rest)."""
    ldg, clk = ledger()
    _history(ldg)
    cands = owner()
    stats = FakeStats(words={H: [1.0] * 10})                  # leader late point 8 s, every list model cold
    t0 = clk()
    cs = call(at=t0)
    asked = _walk(cs, ldg, cands, stats, t0, sends=2, limit_s=100.0)
    assert asked[1] == (asked[0][0] + D.STALL_LATE_X * D.COLD_LATE_S, M37, D.WHY_STALL), asked
