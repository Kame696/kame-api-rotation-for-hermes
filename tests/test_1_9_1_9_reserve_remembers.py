"""1.9.1.9: the Reserve remembers that the models before it stayed silent a moment ago (live, 2026-12-30 11:28 to 11:40).

Side by side with 1.9.1.7 on the owner's keys and list, Google overloaded: 6.8 s of wait a step against 3.6 s. Each step gave
the good models their 5 s again, though they had just been silent for 5 s in the step before (15 steps of 32), and in 8 of 32
the Reserve's only request was silent too, with every other key free (12 to 15 s).

The owner, the same day ~16:52: while all the others are overloaded, stay on the Reserve and only test them now and then to go
back, no wait at each step for testing them. On 62 real steps the memory was right in 19 of 21, so the 2 s it still gave them
bought nothing. Now the Reserve starts such a reply, one good model is asked beside it and heard after it lost.

Core: ``_silent_lately``, ``_note_silence``, ``Ledger.slow_over``, ``_starts_behind``, ``_not_asked``, ``SILENT_MARK``, ``_opens_at``,
``_open_pool``, ``_before_reserve``, ``_reserve_again``, ``_asked_once``, ``note_heard``, ``_passed_over``, ``next_lead``.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, VClock
from test_1_9_1_8_turns import A, B, BUSY, L1, L2, M, MUTE, run, world

LITES, GOOD = (L1, L2), (M, A, B)
SILENT = world(main=MUTE, a=MUTE, b=MUTE)


def first(sent, *models):
    return min([t for t, e, _r in sent if e in models], default=float("inf"))


def steps(*worlds, gap=2, **kw):
    return run(None, reserve=LITES, steps=len(worlds), worlds=list(worlds), gap=gap, **kw)


def test_the_first_silent_reply_keeps_the_five_seconds():
    (won, _at), sent = steps(SILENT)[0]
    assert won in LITES and 4.9 <= first(sent, *LITES) <= 5.1


def test_the_next_reply_starts_on_the_reserve_with_one_good_model_beside_it():
    _one, two, three = steps(SILENT, SILENT, SILENT)
    for (won, at), sent in (two, three):
        assert won in LITES and sent[0][1] in LITES and first(sent, *LITES) == 0.0, sent
        assert at <= 1.6 and [t for t, e, _r in sent if e in GOOD] == [0.0], "no wait, and one good model is tested"


def test_a_good_model_heard_after_it_lost_leads_the_next_reply():
    back = world(main=("ok", 3.0), a=MUTE, b=MUTE)
    _one, two, three = steps(SILENT, back, back, hear=True, gap=4)
    assert two[0][0] in LITES and two[0][1] <= 1.6, two
    assert three[0][0] == M and three[1][0][1] == M and first(three[1], *LITES) > 99, three


def test_a_good_model_heard_too_late_is_no_return():
    """Its first word at 12 s says it is alive, not that it is well: the replies stay quick."""
    late = world(main=("ok", 12.0), a=MUTE, b=MUTE)
    _one, two, three = steps(SILENT, late, late, hear=True, gap=12)
    assert three[0][0] in LITES and first(three[1], *LITES) == 0.0, three


def long_list(lite=(1.0, 1.1, 1.2, 1.3, 1.6, 1.9, 2.3, 3.2, 4.3, 6.7)):
    """Six good models and the Lite marked, the shape of the owner's list."""
    from decide_under_test import FakeStats
    names = ["g:m%d" % i for i in range(6)]
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    stats = FakeStats({e: (18, 20) for e in names + [L1]}, {**{e: [2.0, 2.4, 2.8, 3.0, 3.1, 3.4, 4.0, 5.0, 7.0, 9.0] for e in names}, L1: list(lite)})
    keys = tuple("k%d" % i for i in range(14))
    cands = [D.Candidate(entry=e, domain="d", keys=keys, main=e == names[0], turn=int(e == L1)) for e in names + [L1]]
    return clk, led, stats, cands, names


def test_whatever_sends_it_the_good_model_beside_the_reserve_is_heard():
    """The race may send it before ``_before_reserve`` does; sent as one of the list it was cut at the win, never heard."""
    clk, led, stats, cands, names = long_list()
    for e in names:
        led.slow(D.SILENT_MARK + e, L1, clk())
    cs, sent = D.CallState(conv="c", started_at=clk(), fan=D.fan_copies(True, False, 3)), []
    while clk() < 1006 and len(sent) < 12:
        act = D.next_action(cs, cands, led, stats, clk())
        if act.do == "send":
            cs.open(act, act.key, clk())
            led.sent(act.entry, act.key, "c", "d", at=clk(), role=act.role, bucket=act.bucket, lead=None)
            sent.append(act)
        else:
            clk.advance(max(.01, act.until - clk()))
    good = [x for x in sent if x.entry in names and x.role == D.FAN]
    assert sent[0].entry == L1 and good and all(x.why == D.WHY_TRY for x in good), [(x.entry, x.role, x.why) for x in sent]


def _late_reply(clk, led, stats, cands, names):
    """The Reserve's word at 6.4 s: the main silent for all of it, the second for 3.9 s, the rest for 2.2 at most."""
    cs = D.CallState(conv="c", started_at=clk())
    cs.turn, cs.turn_at = 1, clk() + 5.0
    for e, at in zip(names + [L1], (0.0, 2.5, 4.2, 4.35, 4.5, 4.65, 5.0)):
        cs.legs.append(D.Leg(entry=e, key="k", role=D.FAN, started_at=clk() + at))
    clk.advance(6.4)
    D.note_win(cs, cands, led, stats, L1, "k", clk())


@pytest.mark.parametrize("between,gap,starts", [(None, 3, True), (None, 200, True), ("good", 3, False), ("lite", 3, True), (None, 400, False)])
def test_two_silent_models_of_a_long_list_count_from_the_second_such_reply(between, gap, starts):
    """Of six good models only two were silent for long when the Lite spoke: once is a calm day's late answer (12 steps of 100
    began on the Lite when once was enough, simulated), twice in five minutes with no good answer in time is an overload."""
    clk, led, stats, cands, names = long_list()
    _late_reply(clk, led, stats, cands, names)
    assert not D._silent_lately(cands[:6], led, clk()), "once: the next reply starts on the main"
    if between:
        clk.advance(3)
        cs = D.CallState(conv="c", started_at=clk())
        cs.turn_at = clk()
        won = names[0] if between == "good" else L1
        cs.legs.append(D.Leg(entry=won, key="k", role=D.LEAD, started_at=clk()))
        clk.advance(2)
        D.note_win(cs, cands, led, stats, won, "k", clk())
    clk.advance(gap)
    _late_reply(clk, led, stats, cands, names)
    assert D._silent_lately(cands[:6], led, clk()) is starts


def test_a_reserve_that_cannot_be_asked_does_not_start_the_reply():
    spent = world(main=MUTE, a=MUTE, b=("ok", 9.0), l1=("day", .3), l2=("day", .3))
    _one, _two, three = steps(SILENT, spent, spent, keys=1)
    assert three[1][0][1] in GOOD and three[0][0] == B, three


def test_an_account_as_main_keeps_its_turn_after_a_storm_of_the_list():
    """The list was silent, not the account: the reply starts on the account, alone."""
    refused, well = world(main=("refuse", .3), a=MUTE, b=MUTE), world(main=("ok", 20.0), a=MUTE, b=MUTE)
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    cands = [D.Candidate(entry=M, domain="acc", keys=("own",), main=True, patient=True, turn=0)] \
        + [D.Candidate(entry=e, domain="d", keys=("k1", "k2"), turn=1) for e in (A, B)] + [D.Candidate(entry=L1, domain="d", keys=("k1", "k2"), turn=2)]
    for e in (A, B):
        led.slow(D.SILENT_MARK + e, L1, clk())
    cs = D.CallState(conv="c", started_at=clk(), fan=3)
    act = D.next_action(cs, cands, led, None, clk())
    assert act.entry == M and D.next_lead(cands, led, None, clk()) == M
    _one, two, three = steps(refused, refused, well, account=True)
    assert first(two[1], *LITES) <= .4 and two[0][0] in LITES, "refused, the list was silent: the Reserve at once"
    assert three[1][0][1] == M, three


def test_the_record_says_why_the_good_models_did_not_start_it():
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    cands = [D.Candidate(entry=e, domain="d", keys=("k1", "k2"), main=e == M, turn=int(e == L1)) for e in (M, A, L1)]
    for e in (M, A):
        led.slow(D.SILENT_MARK + e, L1, clk())
    cs = D.CallState(conv="c", started_at=clk(), fan=3)
    assert D.next_action(cs, cands, led, None, clk()).entry == L1
    assert cs.passed == "%s: silent a moment ago; %s: silent a moment ago" % (M, A)


def test_no_more_requests_than_the_reply_that_gave_them_five_seconds():
    one, two = steps(SILENT, SILENT)
    assert len(two[1]) <= len(one[1])


def test_a_good_model_that_answers_before_the_reserve_brings_the_five_seconds_back():
    back = world(main=("ok", 1.0), a=MUTE, b=MUTE)
    _one, two, three = steps(SILENT, back, SILENT)
    assert two[0][0] == M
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
    assert first(third[1], *LITES) == 0.0


def test_a_window_is_not_made_longer_by_the_replies_inside_it():
    """Four slow replies in a row would have kept the Reserve quick for minutes; only one that gave the 5 s confirms the storm."""
    slow = world(main=MUTE, a=MUTE, b=MUTE, l1=("ok", 4.0), l2=("ok", 4.0))
    out = steps(slow, slow, slow, slow, slow, slow, slow, slow, gap=1)
    opened = [first(sent, *LITES) for _won, sent in out]
    assert opened[0] >= 4.9 and opened[1] == 0.0 and max(opened[2:]) >= 4.9, opened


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
    assert first(two[1], *LITES) == 0.0, two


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


def test_the_menu_names_the_reserve_only_while_the_silence_is_remembered():
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    cands = [D.Candidate(entry=e, domain="d", keys=("k1", "k2"), main=e == M, turn=int(e == L1)) for e in (M, A, L1)]
    for e in (M, A):
        led.slow(D.SILENT_MARK + e, L1, clk())
    for wait, name in ((0, L1), (D.SLOW_S[0] + 1, M)):
        clk.advance(wait)
        cs = D.CallState(conv="c", started_at=clk(), fan=3)
        assert D.next_lead(cands, led, None, clk()) == name == D.next_action(cs, cands, led, None, clk()).entry


@pytest.mark.parametrize("usual,at", [(8.0, 8.0), (20.0, 5.0)])
@pytest.mark.parametrize("slow_main", [True, False])
def test_past_five_seconds_only_a_model_that_usually_speaks_by_then_is_waited_for(slow_main, usual, at):
    """Live on his keys, 2026-12-30 17:41: the main was overloaded, so gemini-3.5-flash led, a model whose first word usually
    takes 20 s, and the Reserve was asked at 10 s: 5 s more that could buy nothing."""
    clk, led, stats, cands, names = long_list()
    slow = names[0] if slow_main else names[1]
    stats.words[slow] = [usual] * 5
    if not slow_main:
        for e in names[:1] + names[2:]:
            led.refused(D.Refusal(D.MODEL_BUSY, e, "x", at=clk()), "c", "d")
        clk.advance(100)
    cs, sent = D.CallState(conv="c", started_at=clk(), fan=D.fan_copies(True, False, 3)), []
    t0 = clk()
    while clk() - t0 < 12.0 and not any(e == L1 for _t, e in sent):
        act = D.next_action(cs, cands, led, stats, clk())
        if act.do == "send":
            cs.open(act, act.key, clk())
            led.sent(act.entry, act.key, "c", "d", at=clk(), role=act.role, bucket=act.bucket, lead=None)
            sent.append((clk() - t0, act.entry))
        else:
            clk.advance(max(.01, min(act.until if act.until is not None else 1e9, t0 + 12.0) - clk()))
    assert sent[0][1] == slow and sent[-1][1] == L1, sent
    assert sent[-1][0] == pytest.approx(at, abs=0.2), sent
