"""Behaviours of the decision core that no test pinned (2026-12-02).

Found by ``tools/mutation_sample.py``: a small bug planted at each of these spots passed every core test. Each test
here fails on that planted bug and passes on the real core. Loads the core through ``decide_under_test`` like the
other core tests (so the mutation tool runs these too).
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M38, FakeStats, ledger


def test_a_dead_connection_on_a_pool_of_exactly_three_keys_rests_the_key_the_full_rest():
    # SMALL_POOL = 3: a pool smaller than three rests a dead key briefly (DROP_REST_SMALL_POOL_S); three is not small
    ldg, clk = ledger()
    now = clk()
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k00", now), "c", GOOGLE, pool_size=D.SMALL_POOL)
    assert ldg.rest_until("k00", "*") == pytest.approx(now + D.DROP_REST_S)
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, M38, "k01", now), "c", GOOGLE, pool_size=D.SMALL_POOL - 1)
    assert ldg.rest_until("k01", "*") == pytest.approx(now + D.DROP_REST_SMALL_POOL_S)


def test_only_a_leg_counts_against_the_leaders_leg_share_never_a_probe_or_a_retry():
    ldg, clk = ledger()
    for _ in range(10):                       # ten lead calls: LEG_SHARE 10% allows one leg
        ldg.sent(H, "k00", "c", GOOGLE, at=clk(), role=D.LEAD)
    ldg.sent(M38, "k01", "c", GOOGLE, at=clk(), role=D.PROBE, lead=H)
    ldg.sent(M38, "k02", "c", GOOGLE, at=clk(), role=D.RETRY, lead=H)
    assert ldg.leg_budget_ok(H), "a probe or a retry beside the reply is not a speed leg"
    ldg.sent(M38, "k03", "c", GOOGLE, at=clk(), role=D.LEG, lead=H)
    assert not ldg.leg_budget_ok(H), "the one leg the share allows is used"


def test_a_stats_object_that_breaks_reads_as_nothing_known():
    class Broken:
        def answer_rate(self, entry):
            raise RuntimeError("stats store unreadable")

    assert D._rate(Broken(), H) == (0.5, 0)
    assert D._rate(None, H) == (0.5, 0)


def test_a_model_is_judged_sick_only_after_five_judged_outcomes():
    # WARM_MIN = 5 (literal on purpose: a doubled threshold keeps a sick model in the list twice as long)
    assert not D._warm_sick(FakeStats({H: (0, 4)}), H), "four failures are too few to call a model sick"
    assert D._warm_sick(FakeStats({H: (0, 5)}), H), "five failures are enough (rate 1/7 < SICK_RATE)"
    assert not D._warm_sick(FakeStats({H: (5, 5)}), H)
