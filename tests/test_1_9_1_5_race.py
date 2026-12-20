"""1.9.1.5 (owner points 151, 160-168): the race. Beside the request that carries the reply leaves the one, of any model of
the user's list, expected to save the most seconds, when they are worth what it takes from that model's day; the first to
speak is the reply (``_race_leg``; another key of the same model: ``test_1_9_1_5_fan``).

Why another model: a model's queue has its own bad minutes, and each model has a day of its own, most of it never used. His
21 days through this core (hermes/research/1.9.1.5/tools/day_sim.py, FINDINGS R): 10.3 s of waiting a step with 1.9.1.3,
8.9 so; in the hour of his live test 13.2 and 10.9.

And a free key whose day was called over is asked again: Google served his keys about seven requests past the first
refusal (``_spent_again``).

No model or provider is named: the one asked is the one expected to speak first, by its own measured first words.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, call, ledger, owner, send
from test_1_9_1_5_fan import DAY, ends_in, play, start, stats_of, told_free, used

ALL = (H, M38, M37, M36, M35)
REST = ALL[1:]


def fast(**usual):
    """The main at 12 s, the others at 3 to 6 s in the list's order, unless named."""
    stats = stats_of()
    for e, name, s in ((M38, "m38", 3.0), (M37, "m37", 4.0), (M36, "m36", 5.0), (M35, "m35", 6.0)):
        s = usual.get(name, s)
        stats.words[e] = [s] * 10 if s else []
    return stats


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
def test_one_leaves_when_what_it_saves_is_worth_it():
    """A main that takes 12 s: what usually speaks at 3 s is worth one at once; late, the main is worth another draw."""
    _got, asked, cs = run(stats=fast(m38=3.0, m37=3.5), for_s=13.0)
    assert [(t, e, r) for t, e, r, _k in asked] == [(0.0, M38, D.FAN), (3.5, M37, D.LEG), (12.0, M38, D.FAN)], asked
    assert len({x.key for x in cs.legs}) == len(cs.legs), "every request on a key of its own"


def test_the_one_expected_to_speak_first_goes_first():
    assert run(stats=fast(m36=1.0))[0][0] == (0.0, M36)


def test_one_no_faster_than_the_wait_is_not_asked():
    """The others usually take 17 s: beside a silence of a few seconds they save nothing."""
    assert run(for_s=10.0)[0] == []


def test_a_main_that_always_speaks_at_once_is_raced_only_when_it_is_late():
    """There is no wait to cut before: a second model would answer half the replies of a main that takes one second."""
    for main_s in (1.0, 1.8):
        stats = fast(m38=1.0)
        stats.words[H] = [main_s] * 10
        assert run(stats=stats, for_s=1.9)[0][0] == (pytest.approx(main_s, abs=0.1), M38)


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


def test_a_big_prompt_goes_to_one_model_at_a_time():
    """350 kB uploaded beside 350 kB slow each other on the user's line."""
    _got, asked, _cs = run(tokens=D.FAN_BIG_TOKENS, stats=fast(), for_s=40.0)
    times = [0.0] + [t for t, _e, r, _k in asked if r == D.FAN]
    assert len(times) > 3 and all(b - a >= D.FAN_BIG_GAP_S for a, b in zip(times, times[1:])), times


def test_a_call_never_sends_more_than_its_number():
    _got, asked, _cs = run(for_s=300.0)
    assert sum(1 for x in asked if x[2] == D.FAN) <= D.FAN_COPIES


def test_after_a_cut_the_race_begins_again():
    ldg, clk, cands, stats, cs = setup(stats=fast())
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 9.0)
    cs.copied(M35)
    assert cs.raced == 1
    cs.new_race()
    assert cs.raced == 0 and not cs.fans and not cs.skipped


# ------------------------------------------------------------------------------------------------- models it may ask
def test_a_model_marked_busy_is_asked_too_and_heard():
    """An answer is how a model comes back: unasked it stayed busy for ever."""
    ldg, clk, cands, stats, cs = setup(stats=fast(m36=1.0))
    ldg.refused(D.Refusal(D.MODEL_BUSY, M36, "k14", clk() - 30.0), "other", GOOGLE)
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M36)
    assert raced(asked, cs)[0][1] == M36 and leg.why == D.WHY_TRY


def test_a_503_of_this_call_halves_what_its_model_is_worth():
    ldg, clk, cands, stats, cs = setup(stats=fast())
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M38)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, M38, leg.key, clk()), leg=leg, domain=GOOGLE)
    got = [e for _t, e in raced(play(cs, ldg, cands, stats, 4.0), cs)]
    assert got and M38 not in got, "another one, at once or soon"


def test_a_model_spent_is_not_raced():
    ldg, clk, cands, stats, cs = setup(stats=fast())
    for k in KEYS:
        ldg.refused(D.Refusal(D.DAY_SPENT, M38, k, clk(), free="*", limit=DAY, retry_after_s=7200.0), "x", GOOGLE)
    start(cs, ldg, cands, stats)
    got = raced(play(cs, ldg, cands, stats, 12.0), cs)
    assert got and M38 not in {e for _t, e in got}, got


def refuse_day(ldg, cs, leg, kind=None):
    """The provider refuses this request for its key's day, 0.7 s after it left."""
    D.note_refusal(cs, ldg, D.Refusal(kind or D.DAY_SPENT, leg.entry, leg.key, ldg.clock(), free="*", limit=DAY,
                                      retry_after_s=7200.0 if not kind else 20.0), leg=leg, domain=GOOGLE)


@pytest.mark.parametrize("kind", [D.DAY_SPENT, D.MINUTE_SPENT])
def test_a_refusal_of_one_key_costs_its_model_no_place_in_the_race(kind):
    """His Agent Zero, 2026-12-19 21:38: three models of the race met a key Hermes had spent (both apps share the keys)
    and were not asked again for 15 to 60 s, with other keys ready. The next model goes at once, this one on its next key."""
    ldg, clk, cands, stats, cs = setup(stats=fast(m37=17.0, m36=17.0, m35=17.0))
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.7)
    spent = next(x for x in cs.legs if x.entry == M38)
    refuse_day(ldg, cs, spent, None if kind == D.DAY_SPENT else kind)
    assert raced(play(cs, ldg, cands, stats, 0.1), cs) == [(0.0, M38)], "its place is free again at once"
    assert next(x.key for x in cs.legs if x.entry == M38) != spent.key


def test_a_model_spent_on_every_key_is_not_walked_for_ever():
    """No burst on a spent model (REJECTED R15): DAY_WALK_KEYS of its refusals in one reply, and no more."""
    ldg, clk, cands, stats, cs = setup(entries=(H, M38), stats=fast())
    start(cs, ldg, cands, stats)
    asked = []
    for _ in range(20):
        asked += [x for x in play(cs, ldg, cands, stats, 0.7) if x[1] == M38 and x[2] == D.FAN]
        for leg in [x for x in cs.legs if x.entry == M38 and x.role == D.FAN]:
            refuse_day(ldg, cs, leg)
    assert D.DAY_WALK_KEYS <= len(asked) <= 2 * D.DAY_WALK_KEYS, asked


def test_a_model_that_answered_empty_in_this_chat_is_not_raced():
    ldg, _clk, cands, stats, cs = setup(stats=fast())
    ldg.empty(M38, cs.conv)
    start(cs, ldg, cands, stats)
    got = raced(play(cs, ldg, cands, stats, 7.0), cs)
    assert got and M38 not in {e for _t, e in got}, got


def test_not_into_a_conversation_refused_as_identical():
    ldg, clk, cands, stats, cs = setup(stats=fast())
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, H, "k03", clk() - 60.0), cs.conv, GOOGLE)
    start(cs, ldg, cands, stats)
    assert raced(play(cs, ldg, cands, stats, 10.0), cs) == []


# ------------------------------------------------------------------------------------------------- a model nobody timed
def test_models_nobody_has_timed_are_asked_and_heard():
    """Just added to the list, two at once: asked last for ever, they were never timed (55 s of waiting a task, not 9)."""
    got, asked, cs = run(stats=fast(m38=17.0, m37=17.0, m36=None, m35=None))
    assert {e for _t, e in got[:2]} == {M36, M35}, asked
    assert {x.entry for x in cs.legs if x.why == D.WHY_TRY} == {M36, M35}


def test_its_refusal_is_its_models_alone():
    ldg, clk, cands, stats, cs = setup(stats=fast(m38=None, m37=None, m36=None, m35=None))
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 4.0)
    leg = next(x for x in cs.legs if x.why == D.WHY_TRY)
    assert D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, leg.entry, leg.key, clk()), leg=leg, domain=GOOGLE)
    assert ldg.model_state(leg.entry)["state"] == "busy" and ldg.model_state(H)["state"] == "ok"


def test_a_model_that_answers_first_leads_the_next_reply():
    ldg, clk, cands, stats, cs = setup(stats=fast())
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M38)
    D.note_win(cs, cands, ldg, stats, M38, leg.key, clk.advance(1.5))
    usable = [c.entry for c, why in D.rank(cands, ldg, stats, clk()) if why in D.USABLE]
    assert usable[0] == M38


# ------------------------------------------------------------------------------------------------- the day's quota
def test_a_model_whose_purse_is_empty_is_kept():
    """His idea of a reserve (point 152): the rest of its day is for the replies it carries itself."""
    got, _asked, _cs = run(stats=fast(), hours=20.0, spend=[(M38, 7)])
    assert got[0][1] == M37 and M38 not in {e for _t, e in got}


def test_at_the_end_of_the_day_what_is_left_is_used():
    """It is lost at the reset."""
    assert run(stats=fast(), hours=1.0, spend=[(e, 14) for e in ALL])[0][0] == (0.0, M38)
    assert run(stats=fast(), hours=20.0, spend=[(e, 14) for e in ALL])[0] == []


def test_a_small_pool_keeps_its_day_for_the_steps_to_come():
    """Three keys and three models have 180 requests a day, his busiest day 345 steps: doubled, they end by noon."""
    small = dict(keys=KEYS[:3], entries=(H, M38, M37))
    assert run(stats=fast(), hours=23.0, **small)[0] == []
    assert run(stats=fast(), hours=6.0, **small)[0][0] == (0.0, M38)


def test_a_model_whose_day_nobody_told_is_there():
    ldg, clk = ledger()
    ends_in(ldg, 23.0, KEYS[:3], (H,))
    stats, cands, cs = fast(), owner(keys=KEYS[:3], entries=(H, M38)), call(at=clk(), fan=D.FAN_COPIES)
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


# ------------------------------------------------------------------------------------------------- two models, one day
def shared(ldg, key, entry, named, limit=DAY):
    """His 3.7's refusal, word for word but the model it names: 3.8 (2026-12-20, ``shared_count.py``)."""
    ldg.refused(D.Refusal(D.DAY_SPENT, entry, key, ldg.clock(), bucket=named, free="*", limit=limit,
                          retry_after_s=36000.0), "c", GOOGLE)


def test_a_refusal_naming_another_model_says_whose_day_the_two_spend():
    ldg, clk = ledger()
    ends_in(ldg, 10.0, entries=(M38,))
    used(ldg, 8, entry=M38)
    used(ldg, 2, entry=M37)
    assert ldg.spare(M37, KEYS) is None, "nobody told its day"
    shared(ldg, KEYS[0], M37, "gemini-3.8-flash")
    left = 14 * 10 / (15 * 20)
    for m in (M37, M38):
        assert ldg.spare(m, KEYS) == pytest.approx(left), "one day, both count"
    back = D.Ledger(clk, clk.wall).from_json(ldg.to_json())
    assert back.spare(M37, KEYS) == pytest.approx(left)


def test_it_rests_its_own_key_and_model_only():
    """P6: what a refusal of 3.7 says of 3.8 feeds the purse, never a rest."""
    ldg, _clk = ledger()
    shared(ldg, KEYS[0], M37, "gemini-3.8-flash")
    assert ldg.spent(KEYS[0], M37) and not ldg.spent(KEYS[0], M38)


def test_two_models_that_name_each_other_do_not_go_round():
    ldg, _clk = ledger()
    shared(ldg, KEYS[0], M37, "gemini-3.8-flash")
    shared(ldg, KEYS[1], M38, "gemini-3.7-flash")
    assert ldg.day_of(M37) == ldg.day_of(M38) == M38


# ------------------------------------------------------------------------------------------------- a spent key again
def spend(ldg, entries=ALL, keys=KEYS, ago=0.0):
    for e in entries:
        for i, k in enumerate(keys):
            ldg.refused(D.Refusal(D.DAY_SPENT, e, k, ldg.clock() - ago + i * 0.001, free="*", limit=DAY,
                                  retry_after_s=36000.0), "old", GOOGLE)


def test_with_every_key_spent_one_is_asked_again_instead_of_an_hour_of_silence():
    ldg, clk, cands, stats, cs = setup()
    spend(ldg)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "wait" and a.until - clk() <= D.SPENT_AGAIN_S, a
    clk.advance(D.SPENT_AGAIN_S + 1.0)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert (a.do, a.entry, a.role, a.why, a.keys) == ("send", H, D.RETRY, D.WHY_AGAIN, (KEYS[0],)), a


def test_they_are_asked_one_at_a_time_and_each_less_often():
    ldg, clk, cands, stats, cs = setup(entries=(H,), keys=KEYS[:1])
    spend(ldg, (H,), KEYS[:1])
    at, t0 = [], clk()
    while clk() - t0 < 1500.0:
        a = D.next_action(cs, cands, ldg, stats, clk())
        if a.do == "send":
            assert not cs.legs
            leg = send(cs, ldg, a)
            at.append(clk() - t0)
            clk.advance(0.5)
            D.note_refusal(cs, ldg, D.Refusal(D.DAY_SPENT, H, leg.key, clk(), free="*", limit=DAY, retry_after_s=36000.0),
                           leg=leg, domain=GOOGLE)
            cs = call(at=clk(), fan=D.FAN_COPIES)
        else:
            clk.advance(max(0.01, a.until - clk()))
    gaps = [b - a for a, b in zip([0.0] + at, at)]
    assert gaps == pytest.approx([20, 40.5, 80.5, 160.5, 320.5, 600.5], abs=1.0), gaps


def test_never_on_a_key_nobody_called_free():
    ldg, clk, cands, stats, cs = setup(entries=(H,), keys=KEYS[:1])
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.DAY_SPENT, H, KEYS[0], clk()), "c", GOOGLE)
    a = D.next_action(cs, cands, ldg, stats, clk.advance(60.0))
    assert a.do == "wait" and a.until - clk() > 600.0, a


def test_a_background_job_does_not_ask_them():
    ldg, clk, cands, stats, cs = setup(aux=True, fan=0)
    spend(ldg)
    assert D.next_action(cs, cands, ldg, stats, clk.advance(60.0)).do == "wait"


def test_beside_a_silent_reply_a_faster_model_with_no_key_left_is_asked():
    ldg, clk, cands, stats, cs = setup(stats=fast(m38=1.0))
    spend(ldg, (M38,), ago=60.0)
    start(cs, ldg, cands, stats)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert (a.entry, a.role, a.why, a.keys) == (M38, D.FAN, D.WHY_AGAIN, (KEYS[0],)), a
    send(cs, ldg, a)
    assert D.next_action(cs, cands, ldg, stats, clk()).why != D.WHY_AGAIN, "one at a time (R15)"


def test_its_answer_is_of_a_day_over_not_of_a_new_one():
    ldg, clk, cands, stats, cs = setup(entries=(H,), keys=KEYS[:2])
    spend(ldg, (H,), KEYS[:2], ago=60.0)
    a = D.next_action(cs, cands, ldg, stats, clk())
    leg = send(cs, ldg, a)
    D.note_win(cs, cands, ldg, stats, H, leg.key, clk.advance(2.0))
    assert not ldg.spent(leg.key, H), "it serves: the next reply may have it"
    assert ldg.spare(H, KEYS[:2]) == 0.0, "but no request beside a reply lives on it"


# ------------------------------------------------------------------------------------------------- every model busy
def test_with_every_model_busy_the_wait_is_not_idle():
    """P2: nothing open, all refused busy a moment ago; the next try of the schedule is seconds away."""
    ldg, clk, cands, stats, cs = setup(stats=fast())
    for c in cands:
        ldg.refused(D.Refusal(D.MODEL_BUSY, c.entry, "k14", clk()), "other", GOOGLE)
    plain = call(at=clk(), fan=0)
    until = D.next_action(plain, cands, ldg, stats, clk())
    asked = play(cs, ldg, cands, stats, until.until - clk() - 0.01)
    assert until.do == "wait" and asked and asked[0][0] == 0.0, (until, asked)


# ------------------------------------------------------------------------------------------------- a storm
def test_a_model_marked_busy_gets_one_request_and_no_copies():
    """His Agent Zero, 2026-12-20 17:38-17:46: in a storm the copies of one model on several keys were refused together
    (helium and three copies, 3.6-flash and five, hydrogen none of 25 answered), and each refusal spent a request of the
    day. A model marked busy is heard on one request; the race's places go to other models, whose queues are their own."""
    ldg, clk, cands, stats, cs = setup(stats=fast(m36=1.0))
    ldg.refused(D.Refusal(D.MODEL_BUSY, M36, "k14", clk() - 30.0), "other", GOOGLE)
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 20.0)
    assert len([x for x in cs.legs if x.entry == M36]) == 1, asked
    assert len({e for _t, e, _r, _k in asked}) > 1, "the others are still asked"


def test_a_model_refused_busy_in_this_call_gets_no_copies():
    ldg, clk, cands, stats, cs = setup(stats=fast(m38=1.0))
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 0.5)
    leg = next(x for x in cs.legs if x.entry == M38)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, M38, leg.key, clk()), leg=leg, domain=GOOGLE)
    other = next((x for x in cs.legs if x.entry == M38 and x is not leg), None)
    asked = play(cs, ldg, cands, stats, 20.0)
    open_m38 = [t for t, e, _r, _k in asked if e == M38]
    assert len(open_m38) <= 1 and other is None, asked
