"""1.9.0.7 B0.4 C1 ``_slow_main``: R1a, a main beaten clearly by a faster model yields the lead for a window.

PLAN_1.9.0.7.md 1.3 R1/R1a and 1.4 L10; audit/2026-11-30-decide-sweep.md, "B0.4 architect decision", C1. At every win
the port calls ``note_win``. When the main's lead leg is still silent and another entry wins with ``f_w`` (its own
time to its first visible chunk) at or under the main's late point, and ``max(the main's silence, its median)`` is at
least SPEED_RATIO x f_w, the main is slow: the winner takes first place (reason ``faster``) and the main is second
for SLOW_S (30 s, doubling to 300 s while it keeps losing). After the window the main leads again (its chance back);
a win of the main clears the row. 1.9.0.6's rule (0028 D12, ``_note_busy``), now a ledger state.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

import decide_under_test
from decide_under_test import D, GOOGLE, H, KEYS, M36, M38, OTHER, FakeStats, call, other, owner, send

OTHER_ENTRY = "other:calm-model"


def _words(median):
    return [median * f for f in (0.5, 0.7, 0.9, 1.0, 1.0, 1.0, 1.1, 1.4, 2.0, 3.0)]


def ledger():
    """A ledger with 40 past lead calls of the main (long ago, another conversation): room for trigger legs under the
    10% share, so each race below gets its leg."""
    ldg, clk = decide_under_test.ledger()
    for n in range(40):
        ldg.sent(H, "k14", f"past-{n}", GOOGLE, at=clk() - 5000.0 + n)
    return ldg, clk


def _follow(cs, ldg, cands, stats):
    """Follow the core's waits until it sends; return the action."""
    for _ in range(1000):
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do == "send":
            return a
        assert a.do == "wait" and a.until > ldg.clock()
        ldg.clock.advance(a.until - ldg.clock())
    raise AssertionError("no send")


def _race(ldg, cands, stats, win_after, sign_main=False, conv="conv-1"):
    """One call: the main leads, the first leg leaves when the core says, and that leg wins ``win_after`` s later."""
    cs = call(conv=conv, at=ldg.clock())
    lead = send(cs, ldg, _follow(cs, ldg, cands, stats))
    assert lead.entry == H and lead.role == "lead"
    leg = send(cs, ldg, _follow(cs, ldg, cands, stats))
    assert leg.role == "leg"
    if sign_main:
        cs.sign(lead.entry, lead.key, ldg.clock())         # the main streams reasoning: it has a first sign
    ldg.clock.advance(win_after)
    D.note_win(cs, cands, ldg, stats, leg.entry, leg.key, ldg.clock())
    return cs, lead, leg


def _main_wins(ldg, cands, stats, conv="conv-1"):
    cs = call(conv=conv, at=ldg.clock())
    lead = send(cs, ldg, _follow(cs, ldg, cands, stats))
    assert lead.entry == H
    ldg.clock.advance(1.0)
    D.note_win(cs, cands, ldg, stats, lead.entry, lead.key, ldg.clock())


def _top(ldg, cands, stats, now=None):
    now = ldg.clock() if now is None else now
    return [(c.entry, why) for c, why in D.rank(cands, ldg, stats, now, call=call(at=now))][:2]


def test_a_main_silent_while_a_clearly_faster_model_wins_is_slow_and_that_model_leads_next():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    t0 = clk()
    _cs, _lead, leg = _race(ldg, cands, stats, win_after=2.0)
    assert leg.entry == M38 and abs(leg.started_at - (t0 + D.COLD_LATE_S)) < 1e-9
    won = clk()
    assert ldg.slow_state(H, won) == (True, M38, won + D.SLOW_S[0])
    assert D.R_FASTER == "faster" and "faster" in D.USABLE
    assert _top(ldg, cands, stats) == [(M38, "faster"), (H, "lead")]
    clk.advance(5.0)
    cs = call(at=clk())
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert (a.do, a.entry, a.role) == ("send", M38, "lead")


def test_a_winner_slower_than_the_mains_late_point_leaves_the_main_first():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    _race(ldg, cands, stats, win_after=D.COLD_LATE_S + 1.0)          # f_w 13 s > the cold late point, 12 s
    assert ldg.slow_state(H, clk()) is None
    assert _top(ldg, cands, stats)[0] == (H, "lead")
    # a winner within the late point but not SPEED_RATIO times faster than the main's median is no verdict either
    ldg, clk = ledger()
    stats = FakeStats(rates={M36: (9, 10)}, words={H: _words(15.0), M36: _words(2.0)})
    assert D.late_s(cands[0], stats) == 22.5
    _cs, _lead, leg = _race(ldg, cands, stats, win_after=10.0)        # speed leg at 2 s; s 12 s, median 15 s < 20 s
    assert leg.entry == M36
    assert ldg.slow_state(H, clk()) is None


def test_a_main_with_a_first_sign_is_never_slow():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    _race(ldg, cands, stats, win_after=2.0, sign_main=True)
    assert ldg.slow_state(H, clk()) is None
    assert _top(ldg, cands, stats)[0] == (H, "lead")


def test_the_window_doubles_while_it_loses_and_a_win_of_the_main_clears_it():
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    _race(ldg, cands, stats, win_after=2.0)
    w1 = clk()
    assert _top(ldg, cands, stats, w1 + D.SLOW_S[0] - 0.1)[0] == (M38, "faster")
    assert _top(ldg, cands, stats, w1 + D.SLOW_S[0])[0] == (H, "lead")      # the window ends: the main's chance
    clk.advance(D.SLOW_S[0])
    _race(ldg, cands, stats, win_after=2.0)                                  # it loses again: 60 s
    w2 = clk()
    assert ldg.slow_state(H, w2) == (True, M38, w2 + D.SLOW_S[1])
    assert _top(ldg, cands, stats, w2 + D.SLOW_S[1] - 0.1)[0] == (M38, "faster")
    assert _top(ldg, cands, stats, w2 + D.SLOW_S[1])[0] == (H, "lead")
    assert D.SLOW_S == (30.0, 60.0, 120.0, 240.0, 300.0)
    clk.advance(D.SLOW_S[1])
    _main_wins(ldg, cands, stats)                                            # a win of the main clears the row
    assert ldg.slow_state(H, clk()) is None
    assert _top(ldg, cands, stats)[0] == (H, "lead")
    clk.advance(3.0)
    _race(ldg, cands, stats, win_after=2.0)                                  # n starts again: 30 s
    assert ldg.slow_state(H, clk()) == (True, M38, clk() + D.SLOW_S[0])
    # the steps stop at the last one
    for _ in range(6):
        ldg.slow(H, M38, clk())
    assert ldg.slow_state(H, clk())[2] == clk() + D.SLOW_S[-1]


def test_the_winner_excluded_gives_the_lead_back_to_the_main():
    cands, stats = owner() + [other()], FakeStats()
    for how in ("busy", "spent", "lock"):
        ldg, clk = ledger()
        by = OTHER_ENTRY if how == "lock" else M38
        ldg.slow(H, by, clk())
        assert _top(ldg, cands, stats)[0] == (by, "faster")
        if how == "busy":
            ldg.refused(D.Refusal(D.MODEL_BUSY, M38, "k00", clk()), "conv-1", GOOGLE)
        elif how == "spent":
            for k in KEYS:
                ldg.refused(D.Refusal(D.DAY_SPENT, M38, k, clk(), bucket="gemini-3.8-flash"), "conv-1", GOOGLE)
        else:
            ldg.refused(D.Refusal(D.IDENTICAL_LOCK, OTHER_ENTRY, "o0", clk()), "conv-1", OTHER)
        ranked = dict((c.entry, why) for c, why in D.rank(cands, ldg, stats, clk(), call=call(at=clk())))
        assert ranked[by] == how
        assert _top(ldg, cands, stats)[0] == (H, "lead"), how
        assert ldg.slow_state(H, clk())[0] is True                            # the window itself still runs


def test_clear_pool_and_a_save_and_load_carry_the_slow_window():
    ldg, clk = ledger()
    ldg.slow(H, M38, clk())
    clk.advance(4.0)
    ldg.slow(H, M38, clk())
    state = ldg.slow_state(H, clk())
    data = json.loads(json.dumps(ldg.to_json()))
    assert data["schema"] == D.SCHEMA == 1
    assert data["slow"] == [[H, clk.wall() - 4.0, 2, clk.wall(), M38]]
    other_ldg, _ = decide_under_test.ledger(clk)
    other_ldg.from_json(data)
    assert other_ldg.slow_state(H, clk()) == state == (True, M38, clk() + D.SLOW_S[1])
    other_ldg.from_json({"schema": 1, "slow": [["bad"], 7, [H, "x", 1, 2, M38]]})      # malformed rows: skipped
    assert other_ldg.slow_state(H, clk()) == state
    ldg.clear_pool()
    assert ldg.slow_state(H, clk()) is None


def test_note_win_never_raises():
    class Broken:
        def answer_rate(self, entry):
            raise RuntimeError("boom")

        def first_word_q(self, entry, q):
            raise RuntimeError("boom")

    D.note_win(None, None, None, None, "x", "k", 0.0)
    D.note_win("junk", "junk", "junk", "junk", None, None, None)
    ldg, clk = ledger()
    cands = owner()
    ldg.refused(D.Refusal(D.MODEL_BUSY, M38, "k00", clk()), "conv-1", GOOGLE)
    cs = call(at=clk())
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, FakeStats(), clk()))
    leg = cs.open(D.Action("send", entry=M38, role="probe", domain=GOOGLE), "k05", clk())
    clk.advance(1.0)
    D.note_win(cs, cands, ldg, Broken(), leg.entry, leg.key, clk())
    assert ldg.model_state(M38)["state"] == "ok"                 # the answer is noted whatever the judge did
    assert lead in cs.legs


KTOOLS = Path(__file__).resolve().parents[2] / "tools"


def _sim():
    if not (KTOOLS / "decide_sim.py").is_file():
        pytest.skip("the shared tools folder is not beside this port (a public clone)")
    spec = importlib.util.spec_from_file_location("kame_decide_sim_slow_main", KTOOLS / "decide_sim.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("turns", [6, 60])
def test_thinking_on_the_simulator_stays_fast_for_6_and_60_turns(turns):
    """The old ``thinking`` scenario: a calm main that answers after 25 s. Section 3: <= 1.3 requests per answer and a
    first word <= 2.7 s (1.9.0.6: 1.2, 2.2 s); over 60 turns the median and the p90 too (B0.3: 25.0 s at both)."""
    sim = _sim()
    agg = sim.aggregate([sim.run(decide_under_test.D, "thinking", seed, turns=turns) for seed in range(3)])
    assert agg["answered"] == agg["calls"] == 3 * turns
    assert agg["req_per_answer"] <= 1.3, agg
    assert agg["first_med"] <= 2.7, agg
    if turns == 60:
        assert agg["first_p90"] <= 2.7, agg
