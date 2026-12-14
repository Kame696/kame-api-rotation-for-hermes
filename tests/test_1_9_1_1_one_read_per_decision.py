"""1.9.1.1, found by the comparator before release (research/1.9.1.1/compare_9_vs_1910.json): every scenario's turns
that walk many keys were slower than 1.9.1.0 by about 50 ms per request (storm 5.9 s vs 5.4 s, daily 7.9 vs 7.2,
both version orders, same models asked in the same order). Cause, traced: K3 reads a cold model's first words in
``_calm_key`` and again in ``_e``, and one decision ranks the list three or four times (``_rank``, ``_worth_probe``,
``_second_key``); every read is a call into the port's model record (Hermes: ``model_health.ensure_loaded``, a path
and a file stat each time): 666 reads in one storm turn, 407 on 1.9.1.0.

One decision now reads each model's record once and reuses it (the record cannot change inside one decision).
The decisions themselves are unchanged: the same tests of the core pass, and the order below is the same."""
from __future__ import annotations

from collections import Counter

from decide_under_test import D, H, M38, M36, FakeStats, call, ledger, owner


class Counting(FakeStats):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reads = Counter()

    def answer_rate(self, entry):
        self.reads[("rate", entry)] += 1
        return super().answer_rate(entry)

    def first_word_q(self, entry, q):
        self.reads[("words", entry, q)] += 1
        return super().first_word_q(entry, q)


def _stats():
    return Counting(rates={M38: (10, 10)}, words={M38: [18, 19, 20, 21, 22], M36: [2.5, 3.0, 3.0, 3.5, 4.0]})


def test_one_decision_reads_each_record_once():
    stats = _stats()
    ldg, clk = ledger()
    D.next_action(call(at=clk()), owner(), ldg, stats, clk())
    assert stats.reads, "the decision reads the records"
    assert max(stats.reads.values()) == 1, stats.reads.most_common(3)


def test_a_ranking_reads_each_record_once_and_keeps_its_order():
    stats = _stats()
    ldg, clk = ledger()
    order = [c.entry for c, why in D.rank(owner(), ldg, stats, clk(), conv="c") if why in D.USABLE]
    assert order[0] == H and order.index(M36) < order.index(M38)        # K3's order, unchanged
    assert max(stats.reads.values()) == 1, stats.reads.most_common(3)


def test_two_decisions_read_again():
    """Nothing is kept between decisions: the next one sees a record that changed."""
    stats = _stats()
    ldg, clk = ledger()
    D.next_action(call(at=clk()), owner(), ldg, stats, clk())
    first = sum(stats.reads.values())
    D.next_action(call(at=clk()), owner(), ldg, stats, clk())
    assert sum(stats.reads.values()) == 2 * first
