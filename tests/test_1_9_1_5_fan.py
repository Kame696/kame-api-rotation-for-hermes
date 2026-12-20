"""1.9.1.5 (owner points 139, 150-152): a request beside the reply's own, on another free key of the same model; the first
to speak is the reply (another model of the list: ``test_1_9_1_5_race``).

Measured on his keys (hermes/research/1.9.1.5/PHASE1_FINDINGS.md, L and R): the wait for the first sign is a queue at the
provider, and another key is another draw in it. Every request counts in a key's day, so one leaves only when the seconds
it is expected to save are worth what it takes from the day (``_race_leg``).

 - Only on keys the provider itself called free ("... on Free Tier"): nobody's bill grows.
 - The longer the silence, the more it is worth; the emptier the model's day, the more it must save.
 - It never delays the next model, never holds a place of it, and never makes a model look busy by itself.
 - A lead refused on its key's own account is replaced by the copy already on its way, with no new request.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M35, M36, M37, M38, FakeStats, call, ledger, owner, send

DAY = 20
#: A model that usually speaks at 2 s and one time in five takes 20 or 30: the kind a copy is for.
JUMPY = [1.0, 1.0, 2.0, 2.0, 2.0, 2.0, 2.0, 8.0, 20.0, 30.0]


def told_free(ldg, keys=KEYS, entries=(H,), limit=DAY, scope="*", hours=2.0):
    """Earlier today each key was told its free day was over; its re-test hour has passed since."""
    at = ldg.clock() - hours * 3600.0
    for e in entries:
        for k in keys:
            ldg.refused(D.Refusal(D.DAY_SPENT, e, k, at, free=scope, limit=limit), "old", GOOGLE)


def ends_in(ldg, hours, keys=KEYS, entries=(H,)):
    """Yesterday each key was told its free day was over and, as Google says it, when the next one ends from now."""
    for e in entries:
        for k in keys:
            ldg.refused(D.Refusal(D.DAY_SPENT, e, k, ldg.clock() - 26 * 3600.0, free="*", limit=DAY,
                                  retry_after_s=(2.0 + hours) * 3600.0), "old", GOOGLE)


def used(ldg, n, keys=KEYS, entry=H):
    for k in keys:
        for i in range(n):
            ldg.sent(entry, k, "past", GOOGLE, at=ldg.clock() - 3000.0 + i)


def stats_of(main_s=12.0, others_s=17.0):
    words = {M38: [others_s] * 10, M37: [others_s] * 10, M36: [others_s] * 10, M35: [others_s] * 10}
    if main_s is not None:
        words[H] = list(main_s) if isinstance(main_s, list) else [main_s] * 10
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


def setup(main_s=JUMPY, keys=KEYS, fan=D.FAN_COPIES, marks=True, limit=DAY, cross=False, **kw):
    """``cross`` False: no other model beside the reply (Agent Zero's Responses route), so what leaves is its copies."""
    ldg, clk = ledger()
    if marks:
        told_free(ldg, keys, limit=limit)
    cands, stats = owner(keys=keys), stats_of(main_s)
    cs = call(at=clk(), fan=fan, cross=cross, **kw)
    return ldg, clk, cands, stats, cs


# ------------------------------------------------------------------------------------------------- when they leave
@pytest.mark.parametrize("main_s, times", [
    (JUMPY, [0.0, 4.2]),                         # 7 s expected against its usual 2: worth one at once, then by the silence
    (None, [3.1, 8.0]),                          # never measured: as if it took FAN_USUAL_S
    ([1.0] * 10, [1.0, 8.2]),                    # it always speaks at once: nothing before it is late
    (12.0, [12.0]),                              # it always takes 12 s: another draw of it saves nothing
])
def test_a_copy_leaves_when_the_wait_it_saves_is_worth_it(main_s, times):
    ldg, _clk, cands, stats, cs = setup(main_s)
    lead = start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 12.5)
    assert fan_times(asked) == pytest.approx(times, abs=0.35), asked
    copies = [k for _t, _e, role, k in asked if role == D.FAN]
    assert len(set(copies + [lead.key])) == len(copies) + 1, "every copy on a key of its own"


def test_a_copy_the_port_had_no_key_for_is_not_asked_again_in_this_race():
    ldg, clk, cands, stats, cs = setup()
    start(cs, ldg, cands, stats)
    assert D.next_action(cs, cands, ldg, stats, clk()).role == D.FAN
    cs.copied(H)
    assert not fan_times(play(cs, ldg, cands, stats, 60.0))
    cs.new_race()
    assert not cs.skipped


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


@pytest.mark.parametrize("n, copied", [(14, True), (8, False), (3, False), (1, False)])
def test_a_small_pool_keeps_its_keys_for_the_next_steps(n, copied):
    """One model alone: eight keys have 160 requests a day, a busy day asks 300; doubled, they end by noon."""
    ldg, _clk, cands, stats, cs = setup(keys=KEYS[:n], marks=False, cross=True)
    cands = cands[:1]
    ends_in(ldg, 2.0 if copied else 23.0, KEYS[:n])
    start(cs, ldg, cands, stats)
    assert bool(fan_times(play(cs, ldg, cands, stats, 9.0))) == copied


@pytest.mark.parametrize("sent, ahead_h, copied", [
    (0, 23.0, True), (6, 23.0, False),           # a day just begun keeps itself for the hours to come
    (8, 8.0, True), (15, 2.0, True),             # what is not used by its end is lost
    (19, 2.0, False)])
def test_they_leave_only_from_what_the_day_has_to_spare(sent, ahead_h, copied):
    ldg, _clk, cands, stats, cs = setup(marks=False)
    ends_in(ldg, ahead_h)
    used(ldg, sent)
    start(cs, ldg, cands, stats)
    assert bool(fan_times(play(cs, ldg, cands, stats, 5.0))) == copied


def test_a_half_empty_purse_asks_four_times_the_seconds():
    """15 keys: 0.3 of the day for these requests; with half of it used one must save 16 s, not 4."""
    ldg, _clk, cands, stats, cs = setup(marks=False)
    cands = cands[:1] + [D.Candidate("other:m", "api.other.example", keys=("o1",))]
    ends_in(ldg, 23.0)
    used(ldg, 3)                                  # 45 of 300
    start(cs, ldg, cands, stats)
    first = fan_times(play(cs, ldg, cands, stats, 30.0))[0]
    assert 13.0 < first < 30.0                    # (2 + 16 / its answer rate - 7) / 0.8, shared or not


def test_a_big_prompt_uploads_one_copy_at_a_time():
    """Each copy is the whole prompt again on the user's line, beside the request itself."""
    ldg, _clk, cands, stats, cs = setup(tokens=D.FAN_BIG_TOKENS)
    start(cs, ldg, cands, stats)
    times = [0.0] + fan_times(play(cs, ldg, cands, stats, 30.0))
    assert len(times) > 3 and all(b - a >= D.FAN_BIG_GAP_S for a, b in zip(times, times[1:])), times


@pytest.mark.parametrize("stream, background, cap, most", [
    (True, False, 3, D.FAN_COPIES), (False, False, 3, 0), (True, True, 3, 0), (True, False, 2, 0), (True, False, 1, 0)])
def test_who_gets_copies(stream, background, cap, most):
    assert D.fan_copies(stream, background, cap) == most


def test_a_free_key_whose_day_is_not_known_has_a_whole_purse():
    ldg, _clk, cands, stats, cs = setup(limit=0)
    start(cs, ldg, cands, stats)
    assert fan_times(play(cs, ldg, cands, stats, 1.0)) == [0.0]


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


def test_a_model_that_mostly_fails_is_worth_less():
    """His helium answers three requests in four; one that answers two in ten must save five times the wait."""
    first = []
    for rate in ((10, 10), (2, 10)):
        ldg, _clk, cands, stats, cs = setup()
        stats.rates[H] = rate
        start(cs, ldg, cands, stats)
        first.append(fan_times(play(cs, ldg, cands, stats, 60.0))[0])
    assert first[0] == 0.0 and first[1] > 10.0, first


# ------------------------------------------------------------------------------------------- whose copies they are
def test_a_route_that_takes_no_other_model_beside_the_reply_copies_its_own():
    """Agent Zero's Responses route: a tool call there is signed by the model that wrote it."""
    ldg, _clk, cands, stats, cs = setup()
    told_free(ldg, entries=(M37, M35))
    stats.words[M37] = [1.0] * 10
    start(cs, ldg, cands, stats)
    asked = play(cs, ldg, cands, stats, 1.9)                     # at 2 s the next model's own time comes (L2)
    assert fan_times(asked) and {e for _t, e, r, _k in asked if r == D.FAN} == {H}, asked


def test_another_models_copies_are_timed_from_the_first_of_them():
    ldg, _clk, cands, stats, cs = setup(20.0, cross=True)
    told_free(ldg, entries=(M37,))
    stats.words[M37] = list(JUMPY)
    start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, 9.0)
    copies = [x for x in cs.legs if x.entry == M37]
    assert copies[-1].started_at > copies[0].started_at
    assert {x.asked_at for x in copies} == {copies[0].started_at}, "the wait the user had, not the last copy's own"


def test_a_cut_answer_is_asked_again_at_once_and_a_second_503_waits():
    """Only its own model may go on with text already shown. It was serving when the 503 came, so ten seconds with half
    an answer on the screen bought nothing."""
    ldg, clk, cands, stats, cs = setup(marks=False)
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
    for fan in (0, D.FAN_COPIES):
        ldg, _clk, cands, stats, cs = setup(main_s, fan=fan)
        start(cs, ldg, cands, stats)
        first.append([(t, e) for t, e, role, _k in play(cs, ldg, cands, stats, 70.0) if role != D.FAN])
    assert first[0] and first[0] == first[1]


def with_copies(n=2, **kw):
    """A reply still silent with ``n`` copies beside it, 1 s or 4.5 s after it left."""
    ldg, clk, cands, stats, cs = setup(**kw)
    lead = start(cs, ldg, cands, stats)
    play(cs, ldg, cands, stats, {1: 1.0, 2: 4.5}[n])
    copies = [x for x in cs.legs if x.role == D.FAN]
    assert len(copies) == n and {x.entry for x in copies} == {H}
    return ldg, clk, cands, stats, cs, lead, copies


def test_a_503_of_the_lead_still_brings_the_next_model_at_once():
    ldg, clk, cands, stats, cs, lead, _copies = with_copies()
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert a.do == "send" and a.entry != H and a.role == D.LEG, a
    assert sum(1 for x in cs.legs if x.role == D.FAN) == 2, "its copies stay: either may still answer"


# ---------------------------------------------------------------------------------------- a refused lead or copy
@pytest.mark.parametrize("kind", [D.DAY_SPENT, D.MINUTE_SPENT, D.DEAD_CONNECTION])
def test_a_lead_refused_on_its_key_is_replaced_by_the_copy_already_out(kind):
    ldg, clk, cands, stats, cs, lead, (copy, *rest) = with_copies()
    D.note_refusal(cs, ldg, D.Refusal(kind, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    assert copy.role == D.LEAD and {x.role for x in rest} == {D.FAN} and cs.leader() is copy
    a = D.next_action(cs, cands, ldg, stats, clk())
    assert not (a.do == "send" and a.entry == H and a.role != D.FAN), a      # the reply walks on no new request of it
    assert (a.do == "send" and a.role == D.LEG) == (kind == D.DAY_SPENT), a  # D1: a spent main brings the next model


def test_a_copy_refused_for_the_day_costs_the_reply_nothing():
    ldg, clk, cands, stats, cs, _lead, (copy,) = with_copies(1)
    D.note_refusal(cs, ldg, D.Refusal(D.DAY_SPENT, H, copy.key, clk(), free="*", limit=DAY), leg=copy, domain=GOOGLE)
    assert ldg.spent(copy.key, H)
    asked = play(cs, ldg, cands, stats, 4.0)
    assert [(e, r) for _t, e, r, _k in asked] == [(H, D.FAN)] and asked[0][3] != copy.key, asked   # its next key, no walk


def test_three_503_of_one_reply_are_one_sign():
    ldg, clk, cands, stats, cs, lead, copies = with_copies()
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, copies[0].key, clk()), leg=copies[0], domain=GOOGLE)
    assert ldg.model_state(H)["state"] == "ok", "the lead may still answer: other conversations keep the model"
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk.advance(0.1)), leg=lead, domain=GOOGLE)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, copies[1].key, clk.advance(0.1)), leg=copies[1], domain=GOOGLE)
    assert ldg.model_state(H)["n"] == 1


def test_one_network_cut_of_three_requests_is_one_dead_sign():
    ldg, clk, cands, stats, cs, lead, copies = with_copies()
    for leg in [lead] + copies:
        D.note_refusal(cs, ldg, D.Refusal(D.DEAD_CONNECTION, H, leg.key, clk()), leg=leg, domain=GOOGLE)
        assert ldg.rest_until(leg.key, H) > clk(), "each key rests"
    assert ldg.model_state(H)["state"] == "ok"


def test_a_storm_seen_by_the_copies_gets_no_second_key():
    """R7 is for a model's sporadic 503; two keys of one reply refused busy are a storm."""
    ldg, clk, cands, stats, cs, lead, copies = with_copies()
    for leg in copies + [lead]:
        D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, leg.key, clk()), leg=leg, domain=GOOGLE)
    asked = play(cs, ldg, cands, stats, 10.0)
    assert asked and all(e != H for _t, e, _r, _k in asked), asked


# ----------------------------------------------------------------------------------------------------- a copy wins
def test_a_winning_copy_is_the_model_answering():
    ldg, clk, cands, stats, cs, lead, (copy,) = with_copies(1)
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, lead.key, clk()), leg=lead, domain=GOOGLE)
    assert ldg.model_state(H)["state"] == "busy"
    D.note_win(cs, cands, ldg, stats, H, copy.key, clk.advance(1.0))
    assert ldg.model_state(H)["state"] == "ok" and ldg.slow_state(H) is None


def test_a_late_copy_is_timed_from_the_request_it_copies():
    """The wait the user had, not the copy's own 1 s: else the model would read as quick and lose its copies."""
    _ldg, _clk, _cands, _stats, _cs, lead, copies = with_copies()
    late = copies[-1]
    assert late.started_at > lead.started_at
    assert late.asked_at == lead.started_at == lead.asked_at


def test_a_slow_main_that_answers_through_a_copy_is_still_slow():
    """1.9.1.3's check after a slow window reads the copy's win as the main's own."""
    ldg, clk, cands, stats, cs = setup()
    ldg.slow(H, M36, at=clk() - 60.0)                            # beaten by 3.6; its 30 s window is over
    stats.words[M36], stats.rates[M36] = [5.0] * 10, (4, 10)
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
    ldg.refused(D.Refusal(D.DAY_SPENT, H, KEYS[1], clk(), bucket="gemini-3.6-flash", limit=50), "c", GOOGLE)
    assert ldg.learned_limit(H) == DAY, "another model's number is not this one's"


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
    ldg, clk, cands, stats, cs, lead, (copy,) = with_copies(1)
    before = list(cs.copies)
    assert copy.started_at == lead.started_at and len(before) == 1
    D.note_refusal(cs, ldg, D.Refusal(D.MODEL_BUSY, H, copy.key, clk()), leg=copy, domain=GOOGLE)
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
