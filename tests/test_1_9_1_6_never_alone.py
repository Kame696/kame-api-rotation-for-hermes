"""1.9.1.6 (failure 0051, RULES P2): a reply never waits long on one silent request while free keys rest.

His Agent Zero, 2026-12-24 10:54, "oi": 44 s. Its first requests were refused (overloaded, or the day over), at 8 s one request to
the main was left, and it said its first word at 41 s: 33 s with nothing beside it, on 14 keys. Every other model was marked busy, so
none could keep it company (``_company``), and the times remembered of them were yesterday's storm's (42 to 54 s), so none was
worth its price in the race. A model nobody asks never shows it is quick again.

So a request left alone, silent for FAN_WAIT_S, gets one beside it: the one the race would have sent first (``_not_alone``).
"""
from __future__ import annotations

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, owner, refuse, send
from test_1_9_1_5_fan import ends_in, play, start, used

ALL = (H, M38, M37, M36, M35)
MAIN = [8.0, 10.0, 12.0, 14.0, 16.0, 16.0, 20.0, 25.0, 40.0, 41.0]
STORM = {M38: 42.0, M37: 54.0, M36: 25.0, M35: 52.0}
OTHERS = [M38, M37, M36, M35]


def scene(keys=KEYS, spent=0, hours=10.0, marks=True, words=None, busy=OTHERS, **kw):
    """His memory: every other model refused busy a day ago, again and again, and not asked since."""
    ldg, clk = ledger()
    if marks:
        ends_in(ldg, hours, keys, ALL)
    for e in ALL:
        used(ldg, spent, keys, e)
    for e in busy:
        for i in range(9):
            ldg.refused(D.Refusal(D.MODEL_BUSY, e, keys[0], ldg.clock() - 90_000.0 + i), "old", GOOGLE)
    stats = FakeStats(words={H: list(MAIN), **{e: [s] * 10 for e, s in (words or STORM).items()}}, rates={H: (2, 2), **{e: (0, 0) for e in OTHERS}})
    cands, cs = owner(keys=keys, entries=ALL), call(at=clk(), fan=kw.pop("fan", D.FAN_COPIES), **kw)
    return ldg, clk, cands, stats, cs


def alone(**kw):
    """His reply at 4.5 s: the main's first request refused as overloaded, its second one out and silent."""
    ldg, clk, cands, stats, cs = scene(**kw)
    lead = start(cs, ldg, cands, stats)
    clk.advance(4.4)
    second = send(cs, ldg, D.Action("send", H, KEYS[1], D.FAN, why=D.FAN, domain=GOOGLE))
    clk.advance(0.1)
    refuse(cs, ldg, lead, D.MODEL_BUSY)
    assert cs.legs == [second]
    return ldg, clk, cands, stats, cs


def beside(for_s, **kw):
    ldg, _clk, cands, stats, cs = alone(**kw)
    return [(t, e) for t, e, role, _k in play(cs, ldg, cands, stats, for_s) if role == D.FAN]


def test_his_oi_is_not_left_33_seconds_on_one_silent_request():
    asked = beside(33.0)
    assert asked and asked[0][0] <= D.FAN_WAIT_S, asked
    assert asked[0][1] in OTHERS, "another model: the main is in its own storm"


def test_what_is_refused_beside_it_is_followed_by_another_never_by_a_burst():
    ldg, clk, cands, stats, cs = alone()
    t0, sent, refused = clk(), [], []
    while clk() - t0 < 33.0:
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            leg = send(cs, ldg, a)
            sent.append(clk() - t0)
            clk.advance(1.0)
            refuse(cs, ldg, leg, D.MODEL_BUSY)
            refused.append(clk() - t0)
        else:
            clk.advance(max(0.05, min(a.until, t0 + 33.0) - clk()))
    assert 4 <= len(sent) <= 9, sent
    assert all(b - a >= D.COPIES_HEAR_S - 1e-6 for a, b in zip(refused, sent[1:])), (sent, refused)
    assert max(b - a for a, b in zip([0.0] + sent, sent + [33.0])) <= D.FAN_WAIT_S + D.COPIES_HEAR_S, sent


def test_with_two_models_out_the_next_waits_twice_as_long():
    """Each model asked already makes one more worth less: 7 s of silence with one out, 14 s with two, 21 s with three."""
    sent = [t for t, _e in beside(60.0)]
    assert len(beside(14.0)) == 1
    assert len(sent) >= 3 and sent[0] <= D.FAN_WAIT_S, sent
    assert abs(sent[1] - sent[0] - 2 * D.FAN_WAIT_S) < 0.2 and abs(sent[2] - sent[1] - 3 * D.FAN_WAIT_S) < 0.2, sent


def test_his_hermes_is_not_left_45_seconds_on_two_silent_requests():
    """His Hermes, 2026-12-24 12:40, "oi" in a storm: from 39 s to 84 s two silent requests and eleven free keys at rest."""
    ldg, clk, cands, stats, cs = alone()
    clk.advance(5.0)
    send(cs, ldg, D.Action("send", M38, KEYS[2], D.FAN, why=D.WHY_TRY, domain=GOOGLE))
    asked = [(t, e) for t, e, role, _k in play(cs, ldg, cands, stats, 45.0) if role == D.FAN]
    assert asked and asked[0][0] <= 2 * D.FAN_WAIT_S + 0.1, asked
    assert asked[0][1] not in (H, M38), "a model not asked yet"


def test_copies_of_one_model_count_as_one():
    """Three silent requests to the main are one queue: another model is asked after 7 s, not after 21."""
    ldg, clk, cands, stats, cs = alone()
    for k in KEYS[2:4]:
        send(cs, ldg, D.Action("send", H, k, D.FAN, why=D.FAN, domain=GOOGLE))
    asked = [(t, e) for t, e, role, _k in play(cs, ldg, cands, stats, 12.0) if role == D.FAN]
    assert asked and asked[0][0] <= D.FAN_WAIT_S + 0.1 and asked[0][1] != H, asked


def test_a_day_the_replies_still_need_is_kept():
    """Seventeen of each key's twenty are gone and ten hours are left: the replies come first, as in the race."""
    assert beside(12.0, spent=17) == []


def test_keys_nobody_called_free_are_not_spent_on_it():
    assert beside(12.0, marks=False) == []


def test_a_user_who_wants_one_at_a_time_gets_one_at_a_time():
    assert beside(12.0, fan=0) == []
