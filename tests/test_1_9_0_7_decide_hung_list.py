"""1.9.0.7, the live A/B of 2026-12-06 (decisions/0008): a sporadic 503 of the main, and a list that hung.

On his keys and list the new build answered 12 of 12, median 5.0 s, but p90 64.7 s against 7.1 s (1.9.0.6) and 6.7 s
(1.9.0.4). Three replies began with hydrogen refused 503 (its first since it answered); the walk moved to the next
model at once, as 1.9.0.7 rules, and 3.8, 3.7, 3.6 and 3.5 said nothing (3.8 and 3.7 were silent 60 s on a direct
request that morning): 41.7 s, 157 s and 64.7 s to the first word. In the same minutes 1.9.0.4 asked hydrogen's next
key beside 3.8 and that key answered in 2 to 7 s, three times of three: a single 503 that morning was not a storm.
In one of them (157 s) the call sent its one stall request at 46 s and then nothing for 79 s, every open request
silent, until the client's timeouts freed the legs (RULES P2).

So, in the shared core:
- R7 (second key): a model refused busy in this call for the first time since it last answered (its busy count is 1)
  and that would lead is asked once more, on a key not refused in this call, beside the next model, as a probe (heard,
  never cut at the win) held as a leg is. Never as the reply's only request (alone it hung on the calibrated replay).
  A second 503 is a storm sign: the walk goes on as before.
- F1 (never idle): a stalled call may ask up to MAX_STALL_LEGS more requests, each once every open request (the last
  stall request too) is silent past twice its own late point; on a key the call already uses, once (decisions/0006).
- F1b: when every usable model already races, the stall request goes to the next model whose probe is due (the main
  in r9), asking it being its probe; due on the retry path's schedule, RETRY_CAP_S after its 503, never at its long
  probe step (his Hermes, 12-06 17:43: nothing sent for 213 s; decisions/0008 section 8).

They reach, in the core: ``_next_action`` (``_second_key``, ``_due_wakes``, ``_stall_plan``, ``_stall_targets``,
``_stall_at``, ``MAX_STALL_LEGS``) and ``CallState.open`` and ``refused`` with R7's second key.
"""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M35, M36, M37, M38, FakeStats, call, ledger, owner, refuse, send


def _until_send(cs, ldg, cands, stats, limit_s=300.0):
    """Follow the core's waits until it sends (None past the limit)."""
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(a.until - ldg.clock())
    return None


def _history(ldg, entry, calls=40):
    """Past lead calls of ``entry`` (long ago, another conversation): room for legs under the 10% share."""
    for n in range(calls):
        ldg.sent(entry, "k14", f"past-{n}", GOOGLE, at=ldg.clock() - 5000.0 + n)


def _main_refused(cands, after_s, stats=None):
    """A call whose main leads on k00 and is refused 503 ``after_s`` later, its first busy sign since it answered."""
    ldg, clk = ledger()
    for entry in (c.entry for c in cands):
        _history(ldg, entry)
    stats = stats or FakeStats()
    t0 = clk()
    cs = call(at=t0)
    main = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert (main.entry, main.key) == (H, "k00")
    clk.advance(after_s)
    refuse(cs, ldg, main, D.MODEL_BUSY)
    assert ldg.model_state(H)["n"] == 1
    return ldg, clk, cs, stats, t0


def test_the_mains_first_503_asks_its_other_key_beside_the_next_model():
    """r12: hydrogen's 503 at 1.6 s, then 3.8 silent; its probe went at 61.8 s and answered in 3 s."""
    cands = owner()
    ldg, clk, cs, stats, t0 = _main_refused(cands, 1.6)
    lead = D.next_action(cs, cands, ldg, stats, clk())
    assert (lead.entry, lead.role) == (M38, D.LEAD), lead            # the next model at once, as before: no wait
    send(cs, ldg, lead)
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.role, a.why) == (H, D.PROBE, D.WHY_SECOND_KEY), a
    assert a.key != "k00" and "k00" not in a.keys                   # another key than the refused one
    assert clk() - t0 == pytest.approx(D.MIN_COPY_GAP_S)             # at the copy gap, not at its probe (31.6 s)


def test_a_second_503_is_a_storm_and_the_walk_goes_on_as_before():
    """Refused again, the main is not asked a third time before its probe; the second key, refused at the door, is
    not one of the call's copies, so the next model's leg leaves at the late point (L5 would hold it 60 s)."""
    cands = owner()
    ldg, clk, cs, stats, t0 = _main_refused(cands, 1.0)
    hung38 = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    second = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    assert (second.entry, second.role, second.why) == (H, D.PROBE, D.WHY_SECOND_KEY)
    clk.advance(1.0)
    refuse(cs, ldg, second, D.MODEL_BUSY)
    assert ldg.model_state(H)["n"] == 2
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.role, a.why) == (M37, D.LEG, D.WHY_TRIGGER), a
    assert clk() - hung38.started_at == pytest.approx(D.COLD_LATE_S)


def test_a_model_marked_busy_before_the_call_waits_for_its_probe():
    """The second key is for a 503 this call met: a reply that starts while the main is marked busy starts on the
    next model, and the main is asked at its probe, as before."""
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k05", clk()), "conv-0", GOOGLE)
    clk.advance(1.0)
    cs = call(at=clk())
    lead = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert lead.entry == M38
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and a.entry != H and a.why != D.WHY_SECOND_KEY, a


def test_with_no_other_request_open_the_retry_path_is_unchanged():
    """Never the reply's only request: alone, a second key that hung held the whole reply (the calibrated replay:
    p90 +7 s over 48 seeds). A one-model list's first 503 is retried at RETRY_CAP_S, as before (decisions/0007)."""
    cands = owner(entries=(H,))
    ldg, clk, cs, stats, t0 = _main_refused(cands, 1.0)
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.role, a.why) == (H, D.RETRY, D.RETRY), a
    assert clk() - (t0 + 1.0) == pytest.approx(D.RETRY_CAP_S)


def test_a_slow_first_503_of_the_main_still_asks_its_other_key_beside_the_retry():
    """His Agent Zero, 2026-12-06 16:55, the fourth message of a new chat: 3.8, 3.7, 3.6 and 3.5 had each been refused
    503 in the minutes before; hydrogen led and was refused 503 after 7.4 s, past FAST_REFUSAL_S, so its request stayed
    one of the call's copies (L5) and, with 3.8's retry open, held the second key for 60 s. The list was asked one by
    one (3.6 took 19 s to refuse) and hydrogen's next key, asked last at 33 s, answered in 7 s: 41 s to the first word,
    where 1.9.0.6 asked that key after a 1 s rest. The second key is held by the copy gap only, as a stall leg is."""
    ldg, clk = ledger()
    cands, stats = owner(), FakeStats()
    for entry in (c.entry for c in cands):
        _history(ldg, entry)
    for entry, key, ago in ((M38, "k01", 98.0), (M37, "k01", 95.0), (M36, "k02", 26.0), (M35, "k02", 25.0)):
        ldg.refused(D.Refusal(D.MODEL_BUSY, entry, key, clk() - ago), "conv-0", GOOGLE)
    t0 = clk()
    cs = call(at=t0)
    main = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert (main.entry, main.key, main.role) == (H, "k00", D.LEAD)
    clk.advance(7.4)
    assert 7.4 > D.FAST_REFUSAL_S
    refuse(cs, ldg, main, D.MODEL_BUSY)
    retry = D.next_action(cs, cands, ldg, stats, clk())
    assert (retry.entry, retry.role) == (M38, D.RETRY), retry           # the retry path, as before
    send(cs, ldg, retry)
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.role, a.why) == (H, D.PROBE, D.WHY_SECOND_KEY), a
    assert a.key != "k00" and "k00" not in a.keys
    assert clk() - t0 == pytest.approx(7.4)                              # beside the retry, not 60 s after the main


def test_the_second_key_is_asked_once_per_call():
    """A second key closed without a busy sign (its key's minute spent) leaves the busy count at 1: the call asks no
    third key, and the walk goes on as before."""
    cands = owner()
    ldg, clk, cs, stats, t0 = _main_refused(cands, 1.0)
    hung38 = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    second = send(cs, ldg, _until_send(cs, ldg, cands, stats))
    assert second.why == D.WHY_SECOND_KEY and cs.second_keys == {H}
    clk.advance(0.5)
    refuse(cs, ldg, second, D.MINUTE_SPENT)
    assert ldg.model_state(H)["n"] == 1
    a = _until_send(cs, ldg, cands, stats)
    assert a is not None and (a.entry, a.role, a.why) == (M37, D.LEG, D.WHY_TRIGGER), a
    assert clk() - hung38.started_at == pytest.approx(D.COLD_LATE_S)


def test_a_stalled_call_asks_a_busy_main_at_the_retry_cap_not_at_its_long_probe_step():
    """His Hermes, 2026-12-06 17:43, a new chat's first "oi" after a Google storm: 244 s. Busy counts as his
    ledger.json had them: hydrogen 3, 3.8 7, 3.6 and 3.5 12, every probe due; 3.7 had answered and led. Hydrogen's
    probe was refused 503 at once (busy count 4: its next probe 240 s later), 3.7 said nothing, and at its stall point
    3.6 and 3.5 were refused at the door and 3.8 hung. Then nothing was sent for 213 s: a stall request went only to a
    usable model or to one whose probe was due, and the main's fell due at 240.6 s (3.7 answered at 238.5 s). With no
    request open, the same reply asks every busy model again at most RETRY_CAP_S after its 503 (decisions/0007); a call
    whose every request is silent past twice its late point is in the same place, so its stall targets fall due on
    that cap too (decisions/0008 section 8)."""
    cands = owner()
    ldg, clk = ledger()
    for entry in (c.entry for c in cands):
        _history(ldg, entry)
    for entry, n, ago in ((H, 3, 500.0), (M38, 7, 575.0), (M36, 12, 580.0), (M35, 12, 580.0)):
        for i in range(n):
            ldg.refused(D.Refusal(D.MODEL_BUSY, entry, f"k{i % 14:02d}", clk() - ago - (n - 1 - i)), "conv-0", GOOGLE)
    stats = FakeStats()
    t0 = clk()
    cs = call(at=t0)
    asked = []

    def ask():
        a = _until_send(cs, ldg, cands, stats, limit_s=300.0 - (clk() - t0))
        if a is None:
            return
        asked.append((round(clk() - t0, 6), a.entry, a.role, a.why))
        leg = send(cs, ldg, a)
        if a.entry in (H, M36, M35):                                  # the storm: refused at the door
            clk.advance(0.6)
            refuse(cs, ldg, leg, D.MODEL_BUSY)

    for _ in range(4):
        ask()
    late, x = D.COLD_LATE_S, D.STALL_LATE_X
    s1 = x * late                                                     # 3.7 silent past twice its late point
    assert asked == [(0.0, M37, D.LEAD, D.LEAD), (0.0, H, D.PROBE, D.PROBE), (s1, M36, D.LEG, D.WHY_STALL),
                     (s1 + 0.6, M35, D.LEG, D.WHY_STALL)], asked                     # as his call went
    assert ldg.model_state(H)["probe_due"] - t0 == pytest.approx(0.6 + D.PROBE_S[3])    # the long step: 240.6 s
    for _ in range(3):
        ask()
    # the main again at once (due RETRY_CAP_S after its 503: the core sent 3.8 here and then nothing until 240.6 s),
    # then 3.8; once 3.8 is silent past twice its late point too, the main again
    t38 = s1 + 1.8
    assert asked[4:] == [(round(s1 + 1.2, 6), H, D.LEG, D.WHY_STALL), (round(t38, 6), M38, D.LEG, D.WHY_STALL),
                         (round(t38 + x * late, 6), H, D.LEG, D.WHY_STALL)], asked


def test_a_stalled_call_keeps_asking_while_every_request_is_silent():
    """r9 in a storm of the main (both its keys refused): 3.8 leads and hangs, 3.7 at the late point hangs, then one
    stall request at a time, each at twice the newest silent request's late point; once every usable model races, the
    main, whose probe is due. Before, one stall request and then nothing until a hung request ended (79 s live)."""
    cands = owner()
    ldg, clk, cs, stats, t0 = _main_refused(cands, 5.0)
    asked = []
    while True:
        a = _until_send(cs, ldg, cands, stats, limit_s=D.LEG_CEILING_MIN_S - 200.0)
        if a is None:
            break
        asked.append((round(clk() - t0, 6), a.entry, a.role, a.why))
        leg = send(cs, ldg, a)
        if a.why == D.WHY_SECOND_KEY:
            clk.advance(1.0)
            refuse(cs, ldg, leg, D.MODEL_BUSY)                       # the storm refuses the main's other key too
    late, x = D.COLD_LATE_S, D.STALL_LATE_X
    t38 = 5.0
    t37 = t38 + late
    s1 = t37 + x * late
    s2 = s1 + x * late
    s3 = s2 + x * late
    assert asked == [(5.0, M38, D.LEAD, D.LEAD), (D.MIN_COPY_GAP_S + 3.0, H, D.PROBE, D.WHY_SECOND_KEY),
                     (t37, M37, D.LEG, D.WHY_TRIGGER), (s1, M36, D.LEG, D.WHY_STALL), (s2, M35, D.LEG, D.WHY_STALL),
                     (s3, H, D.LEG, D.WHY_STALL)], asked
    assert cs.stalls == D.MAX_STALL_LEGS == 3
    assert ldg.model_state(H)["probe_due"] <= t0 + s3                  # the main's probe was due when it was asked
