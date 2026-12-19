"""1.9.1.5 (owner point 161): among the models of the user's list that usually speak within QUICK_S the list's order
stands, so the reply goes to the smartest of those that answer now, not to the fastest by a second."""
from __future__ import annotations

from decide_under_test import D, H, M35, M36, M37, M38, FakeStats, ledger, owner

SLOW = 17.0


def stats_of(rates=None, **usual):
    """Usual first words by model (``h``, ``m38`` ...); SLOW when not named, ``None`` never timed."""
    names = {"h": H, "m38": M38, "m37": M37, "m36": M36, "m35": M35}
    words = {e: [usual.get(n, SLOW)] * 10 for n, e in names.items() if usual.get(n, SLOW) is not None}
    good = {e: (10, 10) for e in words}
    return FakeStats(words=words, rates={**good, **(rates or {})})


def order(stats):
    ldg, clk = ledger()
    return [c.entry for c, why in D.rank(owner(), ldg, stats, clk()) if why in D.USABLE]


def test_among_quick_models_the_list_order_stands():
    assert order(stats_of(m38=3.5, m37=2.0, m36=1.0)) == [H, M38, M37, M36, M35]


def test_a_slower_model_goes_by_its_speed_behind_the_quick_ones():
    assert order(stats_of(m38=5.0, m37=4.5, m36=3.9, m35=1.0)) == [H, M36, M35, M37, M38]


def test_a_quick_model_that_keeps_failing_is_still_last():
    assert order(stats_of(m38=1.0, m37=9.0, rates={M38: (1, 10)})) == [H, M37, M36, M35, M38]
