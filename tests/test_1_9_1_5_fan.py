"""1.9.1.5 (owner points 139, 150-152): the fan. The reply's own request leaves on several free keys at once and the
first to speak is the reply.

Measured on his keys (hermes/research/1.9.1.5/PHASE1_FINDINGS.md, L): the wait for the first sign is a queue at the
provider, and another key is another draw in it. One request waited 20.9 s on average in slow rounds and 5.0 in calm
ones; with two copies at once and two more after 4 and 8 s, 6.5 and 3.0 (one copy at once is enough when calm: 3.2).

 - Only on keys the provider itself called free ("... on Free Tier"): nobody's bill grows.
 - Of the model of the list expected to speak first, whoever leads; two as fast share the day's copies.
 - Sized by the keys that can answer and by the day they have left; the last fifth of a day is kept for the replies that
   are late (his idea of a reserve, point 152).
 - A reply still silent after them gets one more every few seconds.
 - A copy never delays the next model, never holds a place of it, and never makes a model look busy by itself.
 - A lead refused on its key's own account is replaced by the copy already on its way, with no new request.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, owner, send

DAY = 20


def told_free(ldg, keys=KEYS, entries=(H,), limit=DAY, scope="*", hours=2.0):
    """Earlier today each key was told its free day was over; its re-test hour has passed since."""
    at = ldg.clock() - hours * 3600.0
    for e in entries:
        for k in keys:
            ldg.refused(D.Refusal(D.DAY_SPENT, e, k, at, free=scope, limit=limit), "old", GOOGLE)


def used(ldg, n, keys=KEYS, entry=H):
    for k in keys:
        for i in range(n):
            ldg.sent(entry, k, "past", GOOGLE, at=ldg.clock() - 3000.0 + i)


def stats_of(main_s=12.0, others_s=17.0):
    words = {M38: [others_s] * 10, M37: [others_s] * 10, M36: [others_s] * 10, M35: [others_s] * 10}
    if main_s is not None:
        words[H] = [main_s] * 10
    return FakeStats(words=words, rates={e: (10, 10) for e in (H, M38, M37, M36, M35)})


def start(cs, ldg, cands, stats):
    a = D.next_action(cs, cands, ldg, stats, ldg.clock())
    assert (a.do, a.role) == ("send", D.LEAD), a
    return send(cs, ldg, a)


def play(cs, ldg, cands, stats, for_s=30.0):
    """Every request after the first while all of them stay silent: (seconds after the start, model, role, key)."""
    t0, out = ldg.clock(), []
    end = t0 + for_s
    while ldg.clock() < end:                             # never ``clock - t0 < for_s``: 1000 + 4.9 - 1000 is under 4.9
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do == "send":
            out.append((round(ldg.clock() - t0, 3), a.entry, a.role, a.key))
            send(cs, ldg, a)
        else:
            ldg.clock.advance(min(a.until, end) - ldg.clock())
    return out


def fan_times(asked, entry=H):
    return [t for t, e, role, _k in asked if role == D.FAN and e == entry]


def setup(main_s=12.0, keys=KEYS, fan=D.FAN_COPIES, marks=True, limit=DAY, **kw):
    ldg, clk = ledger()
    if marks:
        told_free(ldg, keys, limit=limit)
    cands, stats = owner(keys=keys), stats_of(main_s)
    cs = call(at=clk(), fan=fan, **kw)
    return ldg, clk, cands, stats, cs


# ------------------------------------------------------------------------------------------------- when they leave
@pytest.mark.parametrize("main_s, times", [
    (12.0, [0.0, 0.0, 0.0, 4.0, 4.0, 8.0, 8.0]),     # slow: three copies leave with the request
    (None, [0.0, 0.0, 0.0, 4.0, 4.0, 8.0, 8.0]),     # never measured: as slow
    (3.0, [0.0, 0.0, 4.0, 4.0, 8.0, 8.0]),           # calm: two do as much
    (1.0, [2.0, 4.0, 4.0, 8.0, 8.0]),                # quick: none until it is late by its own measure
])
def test_the_copies_leave_by_how_slow_the_model_is(main_s, times):
    ldg, _clk, cands, stats, cs = setup(main_s)
    lead = start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 9.0)
    assert fan_times(asked) == times, asked
    copies = [k for _t, _e, role, k in asked if role == D.FAN]
    assert len(set(copies + [lead.key])) == len(copies) + 1, "every copy on a key of its own"


def test_a_reply_still_silent_gets_one_more_every_few_seconds():
    """His longest steps were a fast model left unasked for a minute after its copies (task_sim.py --why)."""
    ldg, _clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    times = fan_times(play(cs, ldg, cands, stats))
    assert times[7:] == [14.0, 20.0, 26.0], times
    assert len(times + fan_times(play(cs, ldg, cands, stats, 300.0))) <= D.FAN_COPIES


def test_a_copy_the_port_had_no_key_for_is_not_asked_again_at_once():
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    for _ in range(3):
        assert D.next_action(cs, cands, ldg, stats, clk()).role == D.FAN
        cs.copied(H, clk())
    assert D.next_action(cs, cands, ldg, stats, clk()).do == "wait"


def test_a_call_without_a_fan_asks_exactly_as_before():
    """The port gives no fan to a background job, a whole-answer call or a user who asked for one request at a time."""
    a = setup(fan=0)
    start(a[4], a[0], a[2], a[3])
    b = setup(fan=0, marks=False)
    start(b[4], b[0], b[2], b[3])
    with_marks, without = play(a[4], *a[:1], a[2], a[3]), play(b[4], *b[:1], b[2], b[3])
    assert with_marks == without and not fan_times(with_marks)


def test_keys_the_provider_never_called_free_are_never_copied_on():
    ldg, _clk, cands, stats, cs = setup(marks=False)
    start(cs, ldg, cands, stats)
    assert not fan_times(play(cs, ldg, cands, stats))


def test_only_the_marked_keys_carry_copies():
    free = KEYS[3:10]                                   # seven free keys among fifteen
    ldg, _clk, cands, stats, cs = setup(marks=False)
    told_free(ldg, free)
    start(cs, ldg, cands, stats)
    copies = [k for _t, _e, role, k in play(cs, ldg, cands, stats) if role == D.FAN]
    assert copies and set(copies) <= set(free), copies


def test_a_free_model_of_a_paid_key_marks_that_model_only():
    """OpenRouter's "free-models-per-day": the same key also serves paid models."""
    ldg, _clk, cands, stats, cs = setup(marks=False)
    told_free(ldg, entries=(M38,), scope="model")
    start(cs, ldg, cands, stats)
    assert not fan_times(play(cs, ldg, cands, stats))
    assert ldg.is_free(KEYS[0], M38) and not ldg.is_free(KEYS[0], H)


@pytest.mark.parametrize("n, most", [(14, 6), (8, 4), (7, 4), (5, 3), (4, 2), (3, 1), (2, 0), (1, 0)])
def test_a_small_pool_keeps_its_keys_for_the_next_steps(n, most):
    ldg, _clk, cands, stats, cs = setup(keys=KEYS[:n])
    start(cs, ldg, cands, stats)
    assert len(fan_times(play(cs, ldg, cands, stats, 9.0))) == most


@pytest.mark.parametrize("sent, times", [
    (8, [0.0, 0.0, 0.0, 4.0, 4.0, 8.0, 8.0]), (12, [0.0, 4.0, 8.0]), (17, [4.0, 8.0])])
def test_the_day_left_sizes_it_and_its_last_fifth_is_kept_for_a_late_reply(sent, times):
    ldg, _clk, cands, stats, cs = setup()
    used(ldg, sent)
    start(cs, ldg, cands, stats)
    assert fan_times(play(cs, ldg, cands, stats, 9.0)) == times


@pytest.mark.parametrize("main_s", [12.0, None])
def test_a_big_prompt_uploads_one_copy_at_a_time(main_s):
    """Each copy is the whole prompt again on the user's line, beside the request itself."""
    ldg, _clk, cands, stats, cs = setup(main_s, tokens=D.FAN_BIG_TOKENS)
    start(cs, ldg, cands, stats)
    assert fan_times(play(cs, ldg, cands, stats, 9.0)) == [0.0, 4.0, 8.0]


@pytest.mark.parametrize("stream, background, cap, most", [
    (True, False, 3, D.FAN_COPIES), (False, False, 3, 0), (True, True, 3, 0), (True, False, 2, 0), (True, False, 1, 0)])
def test_who_gets_copies(stream, background, cap, most):
    assert D.fan_copies(stream, background, cap) == most


def test_a_free_key_whose_day_is_not_known_gets_one_copy():
    ldg, _clk, cands, stats, cs = setup(limit=0)
    start(cs, ldg, cands, stats)
    assert fan_times(play(cs, ldg, cands, stats)) == [0.0]


def test_nothing_is_added_once_a_request_spoke():
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    cs.sign(lead.entry, lead.key, clk.advance(0.5), leg=lead)
    assert play(cs, ldg, cands, stats) == []


def test_never_into_a_conversation_the_provider_just_locked():
    ldg, clk, cands, stats, cs = setup()
    ldg.refused(D.Refusal(D.IDENTICAL_LOCK, H, "k03", clk() - 60.0), cs.conv, GOOGLE)
    start(cs, ldg, cands, stats)
    assert not fan_times(play(cs, ldg, cands, stats))


@pytest.mark.parametrize("answered, copied", [(2, False), (6, True)])
def test_a_busy_model_is_copied_only_while_it_answers_half_the_time(answered, copied):
    """Every model busy. Those that mostly fail are asked one by one, as they were; on his keys a 503 of helium is one
    request in four, and the next one answers."""
    ldg, clk, cands, stats, cs = setup()
    stats.rates = {c.entry: (answered, 10) for c in cands}
    for c in cands:
        ldg.refused(D.Refusal(D.MODEL_BUSY, c.entry, "k14", clk() - 1.0), "other", GOOGLE)
    asked = play(cs, ldg, cands, stats, 40.0)
    assert asked and (D.FAN in {role for _t, _e, role, _k in asked}) == copied, asked


# ------------------------------------------------------------------------------------------- whose copies they are
def test_they_are_of_the_model_expected_to_speak_first():
    """The main keeps the lead; what is asked beside it is what answers soonest."""
    ldg, _clk, cands, stats, cs = setup(20.0)
    told_free(ldg, entries=(M37,))
    stats.words[M37] = [6.0] * 10
    assert start(cs, ldg, cands, stats).entry == H
    asked = play(cs, ldg, cands, stats, 9.0)
    assert fan_times(asked, M37) == [0.0, 0.0, 0.0, 4.0, 4.0, 8.0] and not fan_times(asked), asked


def test_a_fast_model_whose_day_is_not_known_has_one_and_the_others_the_rest():
    ldg, _clk, cands, stats, cs = setup(20.0)
    stats.words[M37] = [6.0] * 10
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 9.0)
    assert fan_times(asked, M37) == [0.0], asked
    assert fan_times(asked) == [0.0, 0.0, 4.0, 4.0, 8.0], asked


def test_a_fast_main_beaten_once_still_has_the_copies():
    """R1a gives the lead to the model that beat it for 30 s: the slower one led alone, with copies of itself."""
    ldg, clk, cands, stats, cs = setup(5.0)
    ldg.slow(H, M38, at=clk())
    assert start(cs, ldg, cands, stats).entry == M38
    asked = play(cs, ldg, cands, stats, 1.0)
    assert fan_times(asked) == [0.0, 0.0, 0.0] and not fan_times(asked, M38), asked


def test_a_model_that_fails_more_than_it_answers_is_not_copied():
    ldg, _clk, cands, stats, cs = setup(20.0)
    stats.words[M37], stats.rates[M37] = [6.0] * 10, (4, 10)
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 1.0)
    assert fan_times(asked) == [0.0, 0.0, 0.0] and not fan_times(asked, M37), asked


@pytest.mark.parametrize("main_used, whose", [(0, H), (9, M38)])
def test_two_models_as_fast_share_the_days_copies(main_used, whose):
    """His helium and hydrogen of one evening: one model's 280 a day paid for every copy while the other's stood unused."""
    ldg, _clk, cands, stats, cs = setup(12.0)
    told_free(ldg, entries=(M38,))
    stats.words[M38] = [13.0] * 10
    used(ldg, main_used)
    assert start(cs, ldg, cands, stats).entry == H
    asked = play(cs, ldg, cands, stats, 1.0)
    assert {e for _t, e, role, _k in asked if role == D.FAN} == {whose}, asked


@pytest.mark.parametrize("usual, for_s, times", [
    (2.0, 1.0, [0.0, 0.0, 0.0]),                          # a quick model, which else leaves with the request
    (6.0, 9.0, [0.0, 0.0, 0.0, 4.0, 4.0, 8.0])])          # a faster one, and one nobody has timed
def test_a_route_that_takes_no_other_model_beside_the_reply_copies_its_own(usual, for_s, times):
    """Agent Zero's Responses route: a tool call there is signed by the model that wrote it."""
    ldg, _clk, cands, stats, cs = setup(20.0, cross=False)
    told_free(ldg, entries=(M37, M35))
    stats.words[M37], stats.words[M35] = [usual] * 10, []
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, for_s)
    assert fan_times(asked) == times and {e for _t, e, r, _k in asked if r == D.FAN} == {H}, asked


def test_another_models_copies_are_timed_from_the_first_of_them():
    ldg, clk, cands, stats, cs = setup(20.0)
    told_free(ldg, entries=(M37,))
    stats.words[M37] = [6.0] * 10
    start(cs, ldg, cands, stats)
    clk.advance(1.0)
    play(cs, ldg, cands, stats, 4.0)
    copies = [x for x in cs.legs if x.role == D.FAN]
    assert {x.entry for x in copies} == {M37} and copies[-1].started_at > copies[0].started_at
    assert {x.asked_at for x in copies} == {copies[0].started_at}, "the wait the user had, not the last copy's own"


def test_a_cut_answer_is_asked_again_at_once_and_a_second_503_waits():
    """Only its own model may go on with text already shown. It was serving when the 503 came, so ten seconds with half
    an answer on the screen bought nothing."""
    ldg, clk, cands, stats, cs = setup()
    for n in (1, 2):
        lead = start(cs, ldg, cands, stats) if n == 1 else send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
        assert lead.entry == H and (n == 1 or lead.role == D.RETRY)
        cs.seen, cs.seen_entry = True, H
        clk.advance(8.0)
        D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "wait" and 0.0 < a.until - clk() <= D.RETRY_CAP_S, a


# ------------------------------------------------------------------------------ the next model keeps its times (R17)
@pytest.mark.parametrize("main_s", [12.0, 4.0, None])
def test_the_next_model_joins_when_it_always_did(main_s):
    first = []
    for fan in (0, 4):
        ldg, _clk, cands, stats, cs = setup(main_s, fan=fan)
        start(cs, ldg, cands, stats)
        asked = play(cs, ldg, cands, stats, 120.0)
        first.append([(t, e) for t, e, role, _k in asked if e != H])
    assert first[0] and first[0] == first[1]


def test_a_503_of_the_lead_still_brings_the_next_model_at_once():
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    for _ in range(2):
        send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    clk.advance(1.0)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "send" and a.entry != H and a.role == D.LEG, a
    assert sum(1 for x in cs.legs if x.role == D.FAN) == 2, "its copies stay: either may still answer"


def test_the_model_the_reply_moved_to_gets_its_own_copies():
    ldg, clk, cands, stats, cs = setup()
    told_free(ldg, entries=(M38, M37, M36, M35))
    lead = start(cs, ldg, cands, stats)
    legs = [lead] + [send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk())) for _ in range(2)]
    clk.advance(1.0)
    for leg in legs[::-1]:
        D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, leg.key, clk()), leg=leg, domain=GOOGLE)
    nxt = start(cs, ldg, cands, stats)
    assert nxt.entry != H
    asked = play(cs, ldg, cands, stats, 9.0)
    assert fan_times(asked, nxt.entry) == [0.0, 4.0, 4.0, 8.0, 8.0], asked      # the call's two others went to the main
    assert not fan_times(asked), "refused busy on three keys, the main is in a storm"


# ---------------------------------------------------------------------------------------- a refused lead or copy
@pytest.mark.parametrize("kind", [D.DAY_SPENT, D.MINUTE_SPENT, D.DEAD_CONNECTION])
def test_a_lead_refused_on_its_key_is_replaced_by_the_copy_already_out(kind):
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    copy, *rest = [send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk())) for _ in range(3)]
    clk.advance(0.6)
    D.note_refusal(cs, ldg, D.Refusal(kind, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    assert copy.role == D.LEAD and {x.role for x in rest} == {D.FAN} and cs.leader() is copy
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert not (a.do == "send" and a.entry == H), a              # no new request on the main
    assert (a.do == "send") == (kind == D.DAY_SPENT), a          # D1: a spent main still brings the next model beside


def test_a_copy_refused_for_the_day_costs_the_reply_nothing():
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    copy = [send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk())) for _ in range(3)][0]
    clk.advance(0.6)
    D.note_refusal(cs, ldg, D.Refusal(D.DAY_SPENT, H, copy.key, clk(), free="*", limit=DAY), leg=copy, domain=GOOGLE)
    assert ldg.spent(copy.key, H)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "wait", a                                     # no walk, no second model: the lead is still asked


def test_three_503_of_one_reply_are_one_sign():
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    copies = [send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk())) for _ in range(2)]
    clk.advance(1.0)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, copies[0].key, clk()), leg=copies[0], domain=GOOGLE)
    assert ldg.model_state(H)["state"] == "ok", "the lead may still answer: other conversations keep the model"
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk.advance(0.1)), leg=lead, domain=GOOGLE)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, copies[1].key, clk.advance(0.1)), leg=copies[1], domain=GOOGLE)
    assert ldg.model_state(H)["n"] == 1


def test_one_network_cut_of_three_requests_is_one_dead_sign():
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    copies = [send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk())) for _ in range(2)]
    clk.advance(1.0)
    for leg in [lead] + copies:
        D.note_refusal(cs, ldg, D.Refusal(D.DEAD_CONNECTION, H, leg.key, clk()), leg=leg, domain=GOOGLE)
        assert ldg.rest_until(leg.key, H) > clk(), "each key rests"
    assert ldg.model_state(H)["state"] == "ok"


def test_a_storm_seen_by_the_copies_gets_no_second_key():
    """R7 is for a model's sporadic 503; two keys of one reply refused busy are a storm."""
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    copies = [send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk())) for _ in range(2)]
    clk.advance(3.0)
    for leg in copies + [lead]:
        D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, leg.key, clk()), leg=leg, domain=GOOGLE)
    asked = play(cs, ldg, cands, stats, 10.0)
    assert asked and all(e != H for _t, e, _r, _k in asked), asked


# ----------------------------------------------------------------------------------------------------- a copy wins
def test_a_winning_copy_is_the_model_answering():
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    copy = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    clk.advance(1.0)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    assert ldg.model_state(H)["state"] == "busy"
    D.note_win(cs, cands, ldg, stats, H, copy.key, clk.advance(1.0))
    assert ldg.model_state(H)["state"] == "ok" and ldg.slow_state(H) is None


def test_a_late_copy_is_timed_from_the_request_it_copies():
    """The wait the user had, not the copy's own 1 s: else the model would read as quick and lose its copies."""
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 4.5)
    late = cs.legs[-1]
    assert late.role == D.FAN and late.started_at > lead.started_at
    assert late.asked_at == lead.started_at == lead.asked_at


def test_a_slow_main_that_answers_through_a_copy_is_still_slow():
    """1.9.1.3's check after a slow window reads the copy's win as the main's own."""
    ldg, clk, cands, _s, cs = setup()
    ldg.slow(H, M36, at=clk() - 60.0)                            # beaten by 3.6; its 30 s window is over
    stats = stats_of(12.0)
    stats.words[M36], stats.rates[M36] = [5.0] * 10, (4, 10)     # answering, 3.6 itself would have the copies
    lead = start(cs, ldg, cands, stats)
    assert lead.entry == H
    copy = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert (copy.entry, copy.role) == (H, D.FAN)
    D.note_win(cs, cands, ldg, stats, H, copy.key, clk.advance(11.0))
    st = ldg.slow_state(H, clk())
    assert st is not None and st[0] and st[1] == M36


# --------------------------------------------------------------------------------- what the ledger keeps, and for how long
def test_the_number_a_refusal_states_is_the_limit():
    """His ledger had learned 4, 1 and 5 a day for a model Google gives 20: two apps share the keys, each counts its own."""
    ldg, clk = ledger()
    ldg._limits[H] = [4, 1, 5]
    told_free(ldg, KEYS[:1])
    assert ldg.learned_limit(H) == DAY
    ldg.refused(D.Refusal(D.DAY_SPENT, H, KEYS[1], clk(), bucket="gemini-3.6-flash", free="*", limit=50), "c", GOOGLE)
    assert ldg.learned_limit(H) == DAY and ldg.is_free(KEYS[1], H), "another model's number is not this one's"


def test_marks_and_limits_survive_a_restart():
    ldg, clk = ledger()
    told_free(ldg, KEYS[:2])
    told_free(ldg, KEYS[2:3], entries=(M38,), scope="model")
    back = D.Ledger(clk, clk.wall).from_json(ldg.to_json())
    assert back.is_free(KEYS[0], M36) and back.learned_limit(H) == DAY
    assert back.is_free(KEYS[2], M38) and not back.is_free(KEYS[2], H)


def test_a_mark_not_renewed_for_a_month_is_over():
    ldg, clk = ledger()
    told_free(ldg, KEYS[:1])
    assert ldg.is_free(KEYS[0], H)
    clk.advance(31 * 24 * 3600.0)
    assert not ldg.is_free(KEYS[0], H)


def test_a_key_that_serves_twice_its_free_day_is_not_free_any_more():
    """The owner of the key moved it to a paid plan: no more copies on it."""
    ldg, clk = ledger()
    told_free(ldg, KEYS[:2])
    for _ in range(2 * DAY + 1):
        ldg.sent(H, KEYS[0], "c", GOOGLE, at=clk.advance(60.0))
    assert not ldg.is_free(KEYS[0], H) and ldg.is_free(KEYS[1], H)


@pytest.mark.parametrize("kw", [dict(kind=D.MINUTE_SPENT, free="paid"), dict(kind=D.DAY_SPENT, limit=1500)])
def test_a_refusal_that_calls_the_key_paid_ends_its_mark(kw):
    ldg, clk = ledger()
    told_free(ldg, KEYS[:2])
    old = ldg.to_json()
    ldg.refused(D.Refusal(kw.pop("kind"), H, KEYS[0], clk(), **kw), "c", GOOGLE)
    assert not ldg.is_free(KEYS[0], H) and ldg.is_free(KEYS[1], H)
    assert not ldg.from_json(old).is_free(KEYS[0], H), "an older save does not bring it back"


def test_a_copy_refused_at_once_frees_no_place_of_the_reply():
    """The lead and its copy leave at the same instant: the copy's 503 must not take the lead's own send off the count."""
    ldg, clk, cands, stats, cs = setup()
    lead = start(cs, ldg, cands, stats)
    copy = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    before = list(cs.copies)
    assert copy.started_at == lead.started_at and len(before) == 1
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, copy.key, clk.advance(0.5)), leg=copy, domain=GOOGLE)
    assert cs.copies == before


def test_clear_pool_keeps_what_the_provider_said():
    ldg, _clk = ledger()
    told_free(ldg, KEYS[:1])
    ldg.clear_pool()
    assert ldg.is_free(KEYS[0], H) and ldg.learned_limit(H) == DAY


# ------------------------------------------------------------------------------------------------- the provider's words
GOOGLE_429 = ('{"error": {"code": 429, "message": "You exceeded your current quota. * Quota exceeded for metric: '
              'generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20, model: gemini-4-hydrogen'
              '", "details": [{"violations": [{"quotaMetric": "generativelanguage.googleapis.com/'
              'generate_content_free_tier_requests", "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", '
              '"quotaValue": "20"}]}]}}')


@pytest.mark.parametrize("text, free, limit", [
    # Google, both routes, from his own logs (the numbers as received)
    ("Rate limit exceeded for model gemini-3.6-flash (limit: 20 requests per day on Free Tier). Please retry in "
     "9h29m31s or upgrade your tier at https://ai.studio", "*", 20),
    ("Rate limit exceeded for model gemini-3.6-flash (limit: 250000 input tokens per minute on Free Tier)", "*", 0),
    ("Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, model: gemini-4-hydrogen, description: "
     "Generate content requests per day limit exceeded on Free Tier", "*", 20),
    (GOOGLE_429, "*", 20),
    ("Quota exceeded for metric: generate_content_free_tier_requests, limit: 0, model: some-pro", "*", 0),
    ("Resource has been exhausted (e.g. check quota).", "", 0),
    ("Quota exceeded for metric: generate_content_paid_tier_input_token_count, limit: 4000000, model: x", "paid", 0),
    # OpenAI and Groq: the day's limit, nothing about who pays
    ("Rate limit reached for model `m` in organization `o` on requests per day (RPD): Limit 1,000, Used 1000, "
     "Requested 1. Please try again in 1m26s.", "", 1000),
    ("Rate limit reached for m on tokens per day (TPD): Limit 100000, Used 99000", "", 0),
    # OpenRouter: the model is free on this key, and the number is an offer, not its limit
    ("Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day", "model", 0),
    ("", "", 0),
])
def test_what_a_quota_refusal_says(text, free, limit):
    assert D.quota_words(text) == (free, limit)
