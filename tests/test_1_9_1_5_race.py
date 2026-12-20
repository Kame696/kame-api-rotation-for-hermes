"""1.9.1.5 (owner points 151, 160-168): the race. Beside the request that carries the reply another model of the user's
list is asked at the same moment, and after FAN_LIST_S of silence the rest of the list; the first to speak is the reply.

Why another model and not another key: a model's queue has its own bad minutes, and each model has a day of its own, most
of it never used. His 13 busiest days through this core (hermes/research/1.9.1.5/tools/day_sim.py, 20 requests a key,
model and day): 10.1 s of waiting a step with 1.9.1.3, 8.4 so, the middle step 5.8 and 3.7.

No model or provider is named: the one asked is the one expected to speak first, by its own measured first words.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, call, ledger, owner
from test_1_9_1_5_fan import DAY, ends_in, play, start, stats_of, told_free, used

ALL = (H, M38, M37, M36, M35)
REST = ALL[1:]


def setup(main_s=12.0, keys=KEYS, fan=D.FAN_COPIES, entries=ALL, stats=None, hours=23.0, **kw):
    """Every model's free day known, as on his keys; it ends in ``hours``."""
    ldg, clk = ledger()
    ends_in(ldg, hours, keys, entries)
    stats = stats or stats_of(main_s)
    return ldg, clk, owner(keys=keys, entries=entries), stats, call(at=clk(), fan=fan, **kw)


def raced(asked, cs):
    """The requests to other models beside the reply: (seconds after it, model)."""
    keys = {(x.entry, x.key) for x in cs.legs if x.role == D.FAN and x.why != D.FAN}
    return [(t, e) for t, e, role, k in asked if role == D.FAN and (e, k) in keys]


def run(for_s=20.0, spend=(), **kw):
    ldg, _clk, cands, stats, cs = setup(**kw)
    for e, n in spend:
        used(ldg, n, entry=e)
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, for_s)
    return raced(asked, cs), asked, cs


# ------------------------------------------------------------------------------------------------- who, and when
def test_another_model_at_once_and_the_rest_of_the_list_after_six_seconds():
    got, asked, cs = run()
    assert got == [(0.0, M38), (6.0, M37), (6.0, M36), (6.0, M35)], asked
    assert len({x.key for x in cs.legs if x.entry == M38}) == len([x for x in cs.legs if x.entry == M38])


def test_the_one_expected_to_speak_first_goes_at_once():
    stats = stats_of(12.0)
    stats.words[M36] = [5.0] * 10
    assert run(stats=stats)[0][0] == (0.0, M36)


def test_a_main_that_speaks_at_once_is_raced_only_when_it_is_late():
    """There is no wait to cut before: a second model would answer half the replies of a main that takes one second."""
    assert run(main_s=1.0)[0][0] == (2.0, M38)
    assert run(main_s=1.8)[0][0] == (3.6, M38)
    assert run(main_s=3.0)[0][0] == (0.0, M38)


def test_nothing_is_asked_once_the_reply_speaks():
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    cs.sign(lead.entry, lead.key, clk.advance(0.5), leg=lead)
    assert play(cs, ldg, cands, stats) == []


def test_the_next_models_own_time_does_not_move():
    """R17: what the reply would have asked anyway leaves when it did."""
    legs = [[(t, r) for t, _e, r, _k in run(fan=fan, for_s=120.0)[1] if r != D.FAN] for fan in (0, D.FAN_COPIES)]
    assert legs[0] and legs[0][0] == legs[1][0]


@pytest.mark.parametrize("why, kw", [
    ("a background job, a whole answer, or one request at a time by the user's setting", {"fan": 0}),
    ("a route that takes no other model beside the reply", {"cross": False}),
])
def test_when_no_other_model_is_asked(why, kw):
    assert run(**kw)[0] == [], why


def test_never_on_keys_nobody_called_free():
    ldg, clk = ledger()
    stats, cands, cs = stats_of(), owner(), call(at=clk(), fan=D.FAN_COPIES)
    start(cs, ldg, cands, stats)
    assert raced(play(cs, ldg, cands, stats), cs) == []


def test_a_big_prompt_goes_to_one_other_model_and_one_more_when_late():
    assert run(tokens=D.FAN_BIG_TOKENS)[0] == [(0.0, M38), (6.0, M37)]


def test_a_call_never_sends_more_than_its_number():
    _got, asked, _cs = run(for_s=300.0)
    assert sum(1 for x in asked if x[2] == D.FAN) <= D.FAN_COPIES


def test_after_a_cut_the_race_begins_again():
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 7.0)
    assert cs.raced == 4
    cs.new_race()
    assert cs.raced == 0 and not cs.fans


# ------------------------------------------------------------------------------------------------- models it may ask
def test_a_model_marked_busy_is_asked_too_and_heard():
    """A refused request costs no quota, and an answer is how a model comes back: unasked it stayed busy for ever."""
    ldg, clk, cands, stats, cs = setup()
    stats.words[M36] = [5.0] * 10
    ldg.refused(D.Refusal(D.MODEL_BUSY, M36, "k14", clk() - 30.0), "other", GOOGLE)
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M36)
    assert raced(asked, cs)[0][1] == M36 and leg.why == D.WHY_TRY


def test_a_model_busy_in_this_call_or_spent_is_not_asked_again():
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M38)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, M38, leg.key, clk()), leg=leg, domain=GOOGLE)
    for k in KEYS:
        ldg.refused(D.Refusal(D.DAY_SPENT, M37, k, clk(), free="*", limit=DAY, retry_after_s=7200.0), "x", GOOGLE)
    got = raced(play(cs, ldg, cands, stats, 12.0), cs)
    assert {e for _t, e in got} == {M36, M35}, got


def refuse_day(ldg, cs, leg, kind=None):
    """The provider refuses this request for its key's day, 0.7 s after it left."""
    D.note_refusal(cs, ldg, D.Refusal(kind or D.DAY_SPENT, leg.entry, leg.key, ldg.clock(), free="*", limit=DAY,
                                      retry_after_s=7200.0 if not kind else 20.0), leg=leg, domain=GOOGLE)


@pytest.mark.parametrize("kind", [D.DAY_SPENT, D.MINUTE_SPENT])
def test_a_refusal_of_one_key_costs_its_model_no_place_in_the_race(kind):
    """His Agent Zero, 2026-12-19 21:38: three models of the race met a key Hermes had spent (both apps share the keys)
    and were not asked again for 15 to 60 s, with other keys ready. The next model goes at once, this one on its next key."""
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.7)
    spent = next(x for x in cs.legs if x.entry == M38)
    refuse_day(ldg, cs, spent, None if kind == D.DAY_SPENT else kind)
    assert raced(play(cs, ldg, cands, stats, 0.1), cs) == [(0.0, M37)], "another model takes the place beside the reply"
    got = raced(play(cs, ldg, cands, stats, 6.0), cs)
    assert [e for _t, e in got] == [M36, M35, M38], got
    assert next(x.key for x in cs.legs if x.entry == M38) != spent.key


def test_a_model_spent_on_every_key_is_walked_one_key_at_a_time_and_not_for_ever():
    """No burst on a spent model (REJECTED R15): one key at a time, DAY_WALK_KEYS in one reply."""
    ldg, clk, cands, stats, cs = setup(entries=(H, M38))
    start(cs, ldg, cands, stats)
    asked = []
    for _ in range(20):
        asked += [x for x in play(cs, ldg, cands, stats, 0.7) if x[1] == M38 and x[2] == D.FAN]
        out = [x for x in cs.legs if x.entry == M38 and x.role == D.FAN]
        assert len(out) <= 1
        for leg in out:
            refuse_day(ldg, cs, leg)
    assert len(asked) == D.DAY_WALK_KEYS and len({k for *_x, k in asked}) == D.DAY_WALK_KEYS, asked


def test_a_model_that_answered_empty_in_this_chat_goes_last():
    ldg, _clk, cands, stats, cs = setup()
    ldg.empty(M38, cs.conv)
    start(cs, ldg, cands, stats)
    got = raced(play(cs, ldg, cands, stats, 7.0), cs)
    assert got[0][1] == M37 and got[-1][1] == M38, got


def test_not_into_a_conversation_refused_as_identical():
    ldg, clk, cands, stats, cs = setup()
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, H, "k03", clk() - 60.0), cs.conv, GOOGLE)
    start(cs, ldg, cands, stats)
    assert raced(play(cs, ldg, cands, stats, 10.0), cs) == []


# ------------------------------------------------------------------------------------------------- a model nobody timed
def test_models_nobody_has_timed_are_asked_and_heard():
    """Just added to the list, two at once: asked last for ever, they were never timed (55 s of waiting a task, not 9)."""
    stats = stats_of()
    stats.words[M36], stats.words[M35] = [], []
    got, asked, cs = run(stats=stats)
    assert got == [(0.0, M38), (6.0, M36), (6.0, M37), (6.0, M35)], asked
    assert {x.entry for x in cs.legs if x.why == D.WHY_TRY} == {M36, M35}


def test_with_no_other_model_timed_one_of_them_goes_at_once():
    stats = stats_of()
    stats.words = {H: [12.0] * 10}
    got, _asked, cs = run(stats=stats)
    assert got[0] == (0.0, M38) and all(x.why == D.WHY_TRY for x in cs.legs if x.entry in REST and x.role == D.FAN)


def test_its_refusal_is_its_models_alone():
    ldg, clk, cands, stats, cs = setup()
    stats.words[M38], stats.words[M37], stats.words[M36], stats.words[M35] = [], [], [], []
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.why == D.WHY_TRY)
    assert D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, leg.entry, leg.key, clk()), leg=leg, domain=GOOGLE)
    assert ldg.model_state(leg.entry)["state"] == "busy" and ldg.model_state(H)["state"] == "ok"
    assert raced(play(cs, ldg, cands, stats, 3.0), cs) == [], "nothing replaces it before the rest of the list goes"


def test_a_model_that_answers_first_leads_the_next_reply():
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M38)
    D.note_win(cs, cands, ldg, stats, M38, leg.key, clk.advance(1.5))
    usable = [c.entry for c, why in D.rank(cands, ldg, stats, clk()) if why in D.USABLE]
    assert usable[0] == M38


# ------------------------------------------------------------------------------------------------- the day's quota
def test_a_model_with_a_fifth_of_its_day_left_is_kept():
    """His idea of a reserve (point 152): what is left of it is for the replies that need a push."""
    got, _asked, _cs = run(hours=10.0, spend=[(M38, 17)])
    assert M38 not in {e for _t, e in got} and got[0] == (0.0, M37)


def test_at_the_end_of_the_day_what_is_left_is_used():
    """It is lost at the reset."""
    assert run(hours=1.0, spend=[(M38, 17)])[0][0] == (0.0, M38)


def test_a_small_pool_keeps_its_day_for_the_steps_to_come():
    """Three keys and three models have 180 requests a day, his busiest day 345 steps: doubled, they end by noon."""
    small = dict(keys=KEYS[:3], entries=(H, M38, M37))
    assert run(hours=23.0, **small)[0] == []
    assert run(hours=10.0, **small)[0][0] == (0.0, M38)


def test_a_model_whose_day_nobody_told_is_there():
    ldg, clk = ledger()
    ends_in(ldg, 23.0, KEYS[:3], (H,))
    stats, cands, cs = stats_of(), owner(keys=KEYS[:3], entries=(H, M38)), call(at=clk(), fan=D.FAN_COPIES)
    start(cs, ldg, cands, stats)
    assert raced(play(cs, ldg, cands, stats, 1.0), cs) == [(0.0, M38)]


# ------------------------------------------------------------------------------------------------- when the day ends
def test_the_day_is_counted_from_the_end_the_provider_stated():
    """By the last 24 hours a morning still paid for the evening before: his fastest model had no copies until noon."""
    ldg, clk = ledger()
    ends_in(ldg, 22.0)                                    # it began two hours ago
    for hours_ago, n in ((5.0, 15), (1.0, 2)):
        for k in KEYS:
            for i in range(n):
                ldg.sent(H, k, "c", GOOGLE, at=clk() - hours_ago * 3600.0 + i)
    assert ldg.count(KEYS[0], H) == 17 and ldg.spare(H, KEYS) == pytest.approx(0.9)
    assert ldg.day_ahead(H) == pytest.approx(22 / 24)


def test_without_a_stated_end_it_is_the_last_24_hours():
    ldg, _clk = ledger()
    told_free(ldg, entries=(M38,), hours=30.0)
    used(ldg, 15, entry=M38)
    assert ldg.day_ahead(M38) == 1.0 and ldg.spare(M38, KEYS) == pytest.approx(0.25)


def test_a_short_retry_is_not_the_days_end():
    """OpenAI says "try again in 1m26s" on a day's limit: a moving window, not a day that ends then."""
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.DAY_SPENT, H, KEYS[0], clk(), free="*", limit=DAY, retry_after_s=86.0), "c", GOOGLE)
    assert ldg.day_ahead(H) == 1.0


def test_the_stated_end_outlives_a_minute_refusal_and_a_restart():
    ldg, clk = ledger()
    ends_in(ldg, 10.0, KEYS[:1])
    ldg.refused(D.Refusal(D.MINUTE_SPENT, H, KEYS[1], clk(), free="*", limit=DAY, retry_after_s=20.0), "c", GOOGLE)
    assert ldg.day_ahead(H) == pytest.approx(10 / 24)
    data = ldg.to_json()
    assert D.Ledger(clk, clk.wall).from_json(data).day_ahead(H) == pytest.approx(10 / 24)
    for row in data["day_limits"].values():
        del row[2:]                                       # a file saved before the end was kept
    assert D.Ledger(clk, clk.wall).from_json(data).day_ahead(H) == 1.0


def test_a_key_the_provider_holds_until_later_has_nothing_to_spare():
    """Its re-test hour over, KAME may ask it again (P5); the pace does not count on it."""
    ldg, clk = ledger()
    ends_in(ldg, 10.0, KEYS[:2])
    ldg.refused(D.Refusal(D.DAY_SPENT, H, KEYS[0], clk(), free="*", limit=DAY, retry_after_s=36000.0), "c", GOOGLE)
    clk.advance(2 * 3600.0)
    assert not ldg.spent(KEYS[0], H) and ldg.spare(H, KEYS[:2]) == pytest.approx(0.5)
