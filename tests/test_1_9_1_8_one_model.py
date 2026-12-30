"""1.9.1.8 block E: one model, many keys, a storm. The reply no longer hangs on one silent request with the other keys free.

Counted live first (REJECTED W35), his Hermes, 2026-12-29 10:39, one model alone: 10 steps of 13 had one request open and
nothing else for more than 15 s (18 to 76 s; replies of up to 120 s), 13 keys free. One reply through the real core in virtual time."""
from __future__ import annotations

import pytest

from decide_under_test import D, FakeStats, VClock

ONE, TWO = "g:one", "g:two"


def told(led, clk, keys, limit=20):
    """Google has told this model's free day on every key, a day ago (``test_1_9_1_5_fan.told_free``)."""
    for k in keys:
        led.refused(D.Refusal(D.DAY_SPENT, ONE, k, clk() - 26 * 3600.0, free="*", limit=limit, retry_after_s=2 * 3600.0), "old", "d")


def reply(answers, keys=6, entries=(ONE,), before=None, seen=False, tokens=0, t_max=400, free=True):
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    stats = FakeStats({e: (18, 20) for e in entries}, {e: [3.0 * f for f in (.7, .8, .9, 1, 1, 1.1, 1.2, 1.5, 2, 2.5)] for e in entries})
    ks = tuple(f"k{i}" for i in range(keys))
    cands = [D.Candidate(entry=e, domain="d", keys=ks, main=(e == ONE)) for e in entries]
    cs = D.CallState(conv="c", started_at=clk(), fan=D.fan_copies(True, False, 3))
    cs.tokens = cs.weight = tokens
    if seen:
        cs.seen, cs.seen_entry = True, ONE
    if free:
        told(led, clk, ks)
    if before:
        before(led, clk)
    t0, sent, pend = clk(), [], []
    while clk() - t0 < t_max:
        act = D.next_action(cs, cands, led, stats, clk())
        if act.do == "raise":
            return "raise", sent
        if act.do == "send":
            n = len(sent)
            kind, dt = answers[min(n, len(answers) - 1)]
            leg = cs.open(act, act.key, clk())
            led.sent(act.entry, act.key, cs.conv, act.domain, at=clk(), role=act.role, bucket=act.bucket, lead=None)
            sent.append((round(clk() - t0, 1), act.entry, act.key))
            pend.append((clk() + dt, kind, leg))
            continue
        nxt = min([p[0] for p in pend] + [act.until if act.until is not None else 1e18])
        clk.advance(max(1e-6, nxt - clk()))
        for p in sorted([p for p in pend if p[0] <= clk()], key=lambda p: p[0]):
            pend.remove(p)
            _t, kind, leg = p
            if leg in cs.legs:
                cs.legs.remove(leg)
            if kind == "ok":
                return clk() - t0, sent
            D.note_refusal(cs, led, D.Refusal(D.MODEL_BUSY, leg.entry, leg.key, at=clk()), leg, leg.domain)
    return "none", sent


STORM = [("503", 4.8), ("503", 4.0), ("ok", 97.0)]


@pytest.mark.parametrize("seen", [False, True])
def test_another_key_is_asked_while_the_one_request_is_silent(seen):
    took, sent = reply(STORM + [("ok", 6.0)], seen=seen, tokens=20_000)
    assert took < 50, (took, sent)
    assert sent[3][2] != sent[2][2], "beside the silent one, on another key"


def test_when_the_others_refuse_too_it_asks_less_and_less():
    took, sent = reply(STORM + [("503", 2.0)], tokens=20_000)
    late = [t for t, _e, _k in sent][3:]
    gaps = [b - a for a, b in zip(late, late[1:])]
    assert isinstance(took, float) and gaps == sorted(gaps) and len(sent) <= 9, (took, sent)


def test_a_busy_model_with_one_silent_request_gets_a_second():
    def busy(led, clk):
        led.sent(ONE, "k5", "x", "d", at=clk(), role="slot", bucket="b", lead=None)
        cs = D.CallState(conv="x", started_at=clk())
        for k in ("k4", "k5"):
            D.note_refusal(cs, led, D.Refusal(D.MODEL_BUSY, ONE, k, at=clk()), None, "d")
        clk.advance(40)
    took, _sent = reply([("ok", 120.0), ("ok", 6.0)], before=busy)
    assert took < 40, took


def test_a_model_with_one_key_waits_on_it():
    took, sent = reply([("ok", 97.0)], keys=1)
    assert took == pytest.approx(97.0) and len(sent) <= 2, "the one copy on the same key is S1's, as in 1.9.1.7"


def test_two_keys_both_are_used():
    took, sent = reply([("503", 1.0), ("ok", 90.0), ("ok", 5.0)], keys=2)
    assert took < 60 and len(sent) >= 3, (took, sent)


@pytest.mark.parametrize("hold", ["empty", "identical"])
def test_the_holds_are_respected(monkeypatch, hold):
    """R14: a request into an identical lock renews it. K1: a model that gave an empty answer here is held."""
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    c = D.Candidate(entry=ONE, domain="d", keys=("k0", "k1"), main=True)
    told(led, clk, ("k0", "k1"))
    cs = D.CallState(conv="c", started_at=clk())
    act = D.next_action(cs, [c], led, FakeStats({}, {}), clk())
    cs.open(act, act.key, clk())
    clk.advance(30)
    assert D._nobody_else(cs, [c], led, FakeStats({}, {}), clk(), (), [])
    if hold == "empty":
        monkeypatch.setattr(led, "empty_until", lambda *a, **k: clk() + 9)
    else:
        monkeypatch.setattr(led, "lock_seen", lambda *a, **k: True)
    assert D._nobody_else(cs, [c], led, FakeStats({}, {}), clk(), (), []) == []


@pytest.mark.parametrize("answers", [STORM + [("ok", 6.0)], [("ok", 120.0), ("ok", 6.0)]])
def test_a_free_day_never_covers_one_model_and_it_is_asked_all_the_same(answers):
    """What the first form missed, seen live 2026-12-29 10:46 (53 s alone): fourteen keys of 20 a day are 280 requests, the
    race wants 300, so with one model it never ran."""
    took, sent = reply(answers, keys=14, tokens=20_000)
    assert took < 50, (took, sent)          # 126 and 120 without it; 14 s and not 7 after the newest: the pool is small


def test_the_last_fifth_of_the_day_is_kept_for_the_replies(monkeypatch):
    monkeypatch.setattr(D.Ledger, "spare", lambda self, *a, **k: 0.1)
    monkeypatch.setattr(D, "_day_covers", lambda *a: False)
    took, sent = reply([("ok", 97.0), ("ok", 6.0)], keys=14)
    assert took == pytest.approx(97.0) or len(sent) == 1, (took, sent)


def test_a_slow_model_is_not_doubled_at_once(monkeypatch):
    """A model that always takes 20 s to speak: no second request before that; past 21 s it has one, whatever it learned."""
    monkeypatch.setattr(D, "_day_covers", lambda *a: False)
    monkeypatch.setattr(D, "_q", lambda stats, entry, q: 20.0)
    took, sent = reply([("ok", 19.9)], keys=14)
    assert took == pytest.approx(19.9) and len(sent) == 1, sent


def test_a_whole_hour_of_storm_does_not_teach_it_to_wait(monkeypatch):
    """Live, 2026-12-29 11:10: every first word of the hour had been 38 s or more, and the next key was asked after 39 s."""
    monkeypatch.setattr(D, "_q", lambda stats, entry, q: 38.0 + 80 * q)
    _took, sent = reply([("ok", 97.0), ("ok", 97.0), ("ok", 4.0)], keys=14)
    assert sent[1][0] <= 21.5 and sent[2][0] <= 43.0, sent


def test_a_storm_does_not_teach_it_to_wait(monkeypatch):
    """His Hermes, 2026-12-29 10:50: the hangs of the last ten minutes had made 53 s the model's median, so the copy left after
    53 s and answered in 4."""
    seen = sorted([13.8, 29.8, 38.1, 59.6, 12.5, 39.4, 16.4, 6.3, 3.6, 38.8, 17.9, 60.0, 120.4, 52.9, 54.5, 52.8, 56.8])
    monkeypatch.setattr(D, "_day_covers", lambda *a: False)
    monkeypatch.setattr(D, "_q", lambda stats, entry, q: seen[int(q * (len(seen) - 1))])
    took, sent = reply([("ok", 97.0), ("ok", 4.0)], keys=14)
    assert took < 25, (took, sent)


def test_the_race_itself_does_not_wait_for_the_storm_it_learned():
    """Day covered, model not marked busy: the race priced a copy by the poisoned median and sent it after 58 s (live 10:59)."""
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    slow = [3.6, 6.3, 12.5, 13.8, 16.4, 17.9, 29.8, 38.1, 38.8, 39.4, 52.8, 52.9, 54.5, 56.8, 59.6, 60.0, 120.4]
    stats = FakeStats({ONE: (18, 20)}, {ONE: slow})
    c = D.Candidate(entry=ONE, domain="d", keys=tuple(f"k{i}" for i in range(14)), main=True)
    told(led, clk, c.keys)
    cs = D.CallState(conv="c", started_at=clk(), fan=D.fan_copies(True, False, 3))
    t0, sent = clk(), []
    while clk() - t0 < 60:
        act = D.next_action(cs, [c], led, stats, clk())
        if act.do == "send":
            cs.open(act, act.key, clk())
            sent.append(clk() - t0)
        else:
            clk.advance(max(0.01, min(act.until, t0 + 60) - clk()))
    assert 7.0 <= sent[1] < 20.0 and 3 <= len(sent) <= 5, sent


def test_a_paid_key_is_never_asked_beside_the_reply(monkeypatch):
    """Nobody called these keys free: an extra request costs money. The rule changes nothing there."""
    with_it = reply([("ok", 97.0)], keys=14, free=False)
    monkeypatch.setattr(D, "_nobody_else", lambda *a, **k: [])
    assert with_it == reply([("ok", 97.0)], keys=14, free=False)


def test_with_another_model_to_ask_this_rule_is_silent(monkeypatch):
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    cands = [D.Candidate(entry=e, domain="d", keys=("k0", "k1", "k2"), main=(e == ONE)) for e in (ONE, TWO)]
    told(led, clk, cands[0].keys)
    cs = D.CallState(conv="c", started_at=clk())
    act = D.next_action(cs, cands, led, FakeStats({}, {}), clk())
    cs.open(act, act.key, clk())
    clk.advance(60)
    assert D._nobody_else(cs, cands, led, FakeStats({}, {}), clk(), (), []) == []
    assert D._nobody_else(cs, cands[:1], led, FakeStats({}, {}), clk(), (), [])
