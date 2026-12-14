"""1.9.1.1 K3 (owner point 125, study C6): the order of the fallback models keeps each model's learned first word
past the 3 h answer-rate window.

His 12-13: gemini-3.6-flash (3 s median first word on 12-12) was asked only twice; legs went to gemini-3.8-flash at
20 s. Since 1.9.0.9 the rate reads only the last RATE_FRESH_S (3 h), so 3.6 read cold and kept the list order behind
a warm 3.8. Its first words (the last 20 within 7 days) were still remembered. Now a cold model with remembered first
words is ordered among the warm healthy ones by E (median / prior rate). Runs on both copies of the core.
"""
from __future__ import annotations

from decide_under_test import D, H, M38, M37, M36, M35, FakeStats, ledger, owner


def _order(stats):
    ldg, clk = ledger()
    return [c.entry for c, why in D.rank(owner(), ldg, stats, clk(), conv="c") if why in D.USABLE]


def test_a_fast_model_cold_in_the_last_3_h_goes_before_a_warm_slow_one():
    stats = FakeStats(rates={M38: (10, 10)},
                      words={M38: [18, 19, 20, 21, 22], M36: [2.5, 3.0, 3.0, 3.5, 4.0]})
    order = _order(stats)
    assert order[0] == H and order.index(M36) < order.index(M38)          # before: 3.8 first, 3.6 after the cold ones
    assert D._calm_key(owner()[3], stats, 3)[0] == 1


def test_a_model_never_measured_keeps_the_list_order():
    stats = FakeStats(rates={M38: (10, 10)}, words={M38: [18, 19, 20, 21, 22]})
    order = _order(stats)
    assert order == [H, M38, M37, M36, M35]


def test_a_cold_model_that_just_failed_reads_its_rate_and_stays_behind():
    stats = FakeStats(rates={M38: (10, 10), M36: (0, 4)},
                      words={M38: [4, 5, 5, 6, 6], M36: [2.5, 3.0, 3.0, 3.5, 4.0]})
    order = _order(stats)
    assert order.index(M38) < order.index(M36)                            # 3 s / (1/6) = 18 > 5.5
