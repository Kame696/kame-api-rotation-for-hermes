"""1.9.1.9: the Reserve remembers that the models before it stayed silent a moment ago (live, 2026-12-30 11:28 to 11:40).

Side by side with 1.9.1.7 on the owner's keys and list, Google overloaded: 6.8 s of wait a step against 3.6 s. Each step gave
the good models their 5 s again, though they had just been silent for 5 s in the step before (15 steps of 32), and in 8 of 32
the Reserve's only request was silent too, with every other key free (12 to 15 s).

Core: ``_silent_lately``, ``_note_silence``, ``Ledger.slow_over``, ``RESERVE_AGAIN_S``, ``SILENT_MARK``, ``_opens_at``,
``_before_reserve``, ``_reserve_again``, ``_asked_once``, ``next_lead``.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, VClock
from test_1_9_1_8_turns import A, B, BUSY, L1, L2, M, MUTE, run, world

LITES = (L1, L2)
SILENT = world(main=MUTE, a=MUTE, b=MUTE)


def first(sent, *models):
    return min([t for t, e, _r in sent if e in models], default=float("inf"))


def steps(*worlds, gap=2, **kw):
    return run(None, reserve=LITES, steps=len(worlds), worlds=list(worlds), gap=gap, **kw)


def test_the_first_silent_reply_keeps_the_five_seconds():
    (won, _at), sent = steps(SILENT)[0]
    assert won in LITES and 4.9 <= first(sent, *LITES) <= 5.1


def test_the_next_reply_asks_the_reserve_after_two_seconds():
    one, two, three = steps(SILENT, SILENT, SILENT)
    for (won, at), sent in (two, three):
        assert won in LITES and 1.9 <= first(sent, *LITES) <= 2.1, sent
        assert at <= 4.0 and first(sent, M, A, B) == 0.0, "a good model is still asked first"


def test_no_more_requests_than_the_reply_that_gave_them_five_seconds():
    one, two = steps(SILENT, SILENT)
    assert len(two[1]) <= len(one[1])


def test_a_good_model_that_answers_in_the_two_seconds_answers_and_the_five_seconds_are_back():
    back = world(main=("ok", 1.5), a=MUTE, b=MUTE)
    _one, two, three = steps(SILENT, back, SILENT)
    assert two[0][0] == M and first(two[1], *LITES) > 99
    assert 4.9 <= first(three[1], *LITES) <= 5.1, three


def test_a_good_model_that_answers_beside_the_reserve_brings_the_five_seconds_back_too():
    slow_lites = world(main=("ok", 2.8), a=MUTE, b=MUTE, l1=MUTE, l2=MUTE)
    _one, two, three = steps(SILENT, slow_lites, SILENT)
    assert two[0][0] == M
    assert 4.9 <= first(three[1], *LITES) <= 5.1, three


def test_it_is_forgotten_with_time():
    _one, two = steps(SILENT, SILENT, gap=D.SLOW_S[0] + 5)
    assert 4.9 <= first(two[1], *LITES) <= 5.1


def test_a_storm_that_goes_on_is_remembered_longer_each_time():
    gap = D.SLOW_S[0] + 5
    third = steps(SILENT, SILENT, SILENT, gap=gap)[2]
    assert 1.9 <= first(third[1], *LITES) <= 2.1


def test_a_window_is_not_made_longer_by_the_replies_inside_it():
    """Four slow replies in a row would have kept the Reserve quick for minutes; only one that gave the 5 s confirms the storm."""
    slow = world(main=MUTE, a=MUTE, b=MUTE, l1=("ok", 4.0), l2=("ok", 4.0))
    out = steps(slow, slow, slow, slow, slow, slow, slow, slow, gap=1)
    opened = [first(sent, *LITES) for _won, sent in out]
    assert opened[0] >= 4.9 and opened[1] <= 2.1 and max(opened[2:7]) >= 4.9, opened


def test_a_storm_of_hours_ago_starts_again_at_the_first_window():
    third = steps(SILENT, SILENT, SILENT, SILENT, gap=3600)
    assert all(4.9 <= first(sent, *LITES) <= 5.1 for _won, sent in third)


def test_one_slow_reply_of_a_calm_day_is_no_storm():
    """The main alone was late: the others had only been asked a moment before, and none refused. The next reply is a normal one."""
    late = world(main=("ok", 5.6), a=("ok", 6.0), b=("ok", 8.0), l1=MUTE, l2=MUTE)
    _one, two = steps(late, SILENT)
    assert 4.9 <= first(two[1], *LITES) <= 5.1, two


def test_the_others_refused_and_the_main_was_silent_is_one():
    _one, two = steps(world(main=MUTE, a=BUSY, b=BUSY, l1=("ok", 2.5), l2=("ok", 2.5)), SILENT)
    assert 1.9 <= first(two[1], *LITES) <= 2.1, two


def test_a_model_new_in_the_list_has_its_five_seconds():
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    old = [D.Candidate(entry=e, domain="d", keys=("k1", "k2"), turn=0) for e in (M, A)]
    for c in old:
        led.slow(D.SILENT_MARK + c.entry, L1, clk())
    new = D.Candidate(entry=B, domain="d", keys=("k1", "k2"), turn=0)
    assert D._silent_lately(old, led, clk()) and not D._silent_lately(old + [new], led, clk())


def test_it_is_saved_and_loaded_with_the_rest():
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    led.slow(D.SILENT_MARK + M, L1, clk())
    again = D.Ledger(clk, clk.wall)
    again.from_json(led.to_json())
    cand = [D.Candidate(entry=M, domain="d", keys=("k1",), turn=0)]
    assert D._silent_lately(cand, again, clk())
    again.clear_pool()
    assert not D._silent_lately(cand, again, clk())


def test_a_silent_reserve_is_asked_on_another_key_and_answers():
    once_mute = lambda t, n: MUTE if n == 0 else ("ok", 1.2)
    (won, at), sent = steps(world(main=MUTE, a=MUTE, b=MUTE, l1=once_mute, l2=MUTE))[0]
    asks = [t for t, e, _r in sent if e in LITES]
    assert won in LITES and len(asks) >= 2 and asks[1] - asks[0] <= 2.6, sent
    assert at <= 5.1 + 2.6 + 1.3 + 2.6, sent


def test_a_reserve_refused_as_overloaded_is_asked_once_more_on_another_key():
    """Live, 2026-12-30 11:55:57: refused at 7.1 s, nothing else left, the reply waited for the silent ones until 16.3 s."""
    once_busy = lambda t, n: BUSY if n == 0 else ("ok", 1.2)
    (won, at), sent = steps(world(main=MUTE, a=MUTE, b=MUTE, l1=once_busy, l2=("day", .3)))[0]
    assert won == L1 and at <= 5.1 + .4 + 1.0 + 1.3, (at, sent)
    (won, at), sent = steps(world(main=("ok", 20.0), a=MUTE, b=MUTE, l1=BUSY, l2=("day", .3)))[0]
    assert len([1 for t, e, _r in sent if e == L1 and t < 10]) == 2, "no burst on an overloaded model"


def test_a_reserve_that_answers_is_asked_once():
    (won, _at), sent = steps(SILENT)[0]
    assert won in LITES and len([1 for _t, e, _r in sent if e in LITES]) == 1, sent


def test_save_requests_still_asks_one_at_a_time(monkeypatch):
    monkeypatch.setattr(D, "fan_copies", lambda *a, **k: 0)
    _one, two = steps(SILENT, SILENT)
    assert two[0][0] in LITES and len([1 for _t, e, _r in two[1] if e in LITES]) == 1


@pytest.mark.parametrize("now", [SILENT, world(main=BUSY, a=BUSY, b=BUSY), world()])
def test_with_no_mark_nothing_is_remembered(now):
    plain = run(None, steps=2, worlds=[now, now])
    assert plain[0][0][0] and plain[1][0][0]
    clk = VClock()
    led, cands = D.Ledger(clk, clk.wall), [D.Candidate(entry=e, domain="d", keys=("k",), turn=0) for e in (M, A)]
    cs = D.CallState(conv="c", started_at=clk())
    clk.advance(20)
    D.note_win(cs, cands, led, None, M, "k", clk())
    assert not D._silent_lately(cands, led, clk())


@pytest.mark.parametrize("wait", (1, 30, 600, 4 * 3600))
@pytest.mark.parametrize("reserved", (True, False))
def test_the_menu_names_the_model_the_reply_really_starts_on(wait, reserved):
    """Seen in the owner's Hermes, 2026-12-30: hours after a storm the menu announced the Lite, marked R, while the core asks the main."""
    from decide_under_test import FakeStats
    clk = VClock()
    led, keys = D.Ledger(clk, clk.wall), tuple("k%d" % i for i in range(14))
    stats = FakeStats({e: (18, 20) for e in (M, A, B, L1)}, {e: [3.0] * 8 for e in (M, A, B, L1)})
    cands = [D.Candidate(entry=e, domain="d", keys=keys, main=e == M, turn=int(reserved and e == L1)) for e in (M, A, B, L1)]
    for e in (M, A, B):
        led.refused(D.Refusal(D.MODEL_BUSY, e, keys[0], at=clk()), "x", "d", 14)
    clk.advance(wait)
    says = D.next_lead(cands, led, stats, clk())
    cs = D.CallState(conv="c", started_at=clk(), fan=3)
    assert says == D.next_action(cs, cands, led, stats, clk()).entry
    if wait > 3600:
        assert says == (M if reserved else L1)
