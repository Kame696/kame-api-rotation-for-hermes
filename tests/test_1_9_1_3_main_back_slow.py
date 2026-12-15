"""1.9.1.3: the main takes the lead back only when it comes back as fast as the model that answered in its place.

1.9.1.0 (owner point 112, defect B) let the probe of a busy main run beside every reply again, so one 503 no longer
keeps the main off for hours (``tests/test_1_9_1_0_main_comes_back.py``, unchanged here). Its side effect: a probe heard
to its first working chunk ended the busy state (R6), and the next reply led on the main even when that chunk came
far later than the stand-in's first word. Replies went from a few seconds on the stand-in to the main's slow pace.

Now the probe is held against the reply that beat it, with the slow verdict's own margin (SPEED_RATIO, R1a): when its
first working chunk took at least SPEED_RATIO times the winner's first word, the main is slow and the winner leads the
next replies while R1a's window runs (SLOW_S, the main second); faster than that, the main leads at once as before.
Nothing is added to the reply's path: the verdict is read after the reply, from times the probe already gives."""
from __future__ import annotations

import pytest

from decide_under_test import D, GOOGLE, H, M38, FakeStats, call, ledger, owner, send

KEYS = tuple(f"k{i:02d}" for i in range(6))


def _until(cs, ldg, cands, stats, want, limit_s=10.0):
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do == "send":
            return a
        ldg.clock.advance(min(max(a.until - ldg.clock(), D.MIN_WAIT_S), 0.5))
    raise AssertionError(f"no {want} within {limit_s} s")


def _reply_with_probe(first_word_s=3.0):
    """The main is busy (one 503); a reply leads on 3.8 and probes the main beside it; 3.8 wins at ``first_word_s``.
    Returns the ledger, the probe's leg and the time of the win."""
    ldg, clk = ledger()
    cands, stats = owner(keys=KEYS), FakeStats()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "earlier", GOOGLE)
    clk.advance(D.PROBE_S[0] + 1.0)
    cs = call(at=clk())
    lead = D.next_action(cs, cands, ldg, stats, clk())
    assert (lead.entry, lead.role) == (M38, D.LEAD), lead
    lead_leg = send(cs, ldg, lead)
    probe = _until(cs, ldg, cands, stats, "probe")
    assert (probe.entry, probe.role) == (H, D.PROBE), probe
    probe_leg = send(cs, ldg, probe)
    clk.t = lead_leg.started_at + first_word_s
    D.note_win(cs, cands, ldg, stats, M38, lead_leg.key, clk(), first_word_s=first_word_s)
    return ldg, clk, cands, stats, cs, probe_leg, clk()


def test_a_probe_back_as_fast_as_the_winner_gives_the_lead_back_at_once():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    first = probe.started_at + 4.0                        # under 2 x 3 s
    clk.t = first + 0.5
    faster = D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk(), first_at=first)
    assert faster is None
    assert D.next_lead(cands, ldg, stats, clk()) == H
    assert ldg.slow_state(H, clk()) is None


def test_a_probe_back_much_slower_leaves_the_lead_with_the_winner_while_r1a_runs():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    first = probe.started_at + 12.0                       # the main is back, four times slower
    clk.t = first + 0.5
    faster = D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk(), first_at=first)
    assert faster == M38
    assert ldg.model_state(H)["state"] == "ok"            # it serves again: never busy for being slow
    assert D.next_lead(cands, ldg, stats, clk()) == M38
    ranked = [c.entry for c, place in D.rank(cands, ldg, stats, clk()) if place in D.USABLE]
    assert ranked[:2] == [M38, H]                         # R1a: the main is second, nothing else moves
    clk.t = first + D.SLOW_S[0] + 0.1
    assert D.next_lead(cands, ldg, stats, clk()) == H     # the window is over: the main leads again


def test_the_next_reply_after_a_slow_return_starts_at_once_on_the_winner():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    first = probe.started_at + 12.0
    clk.t = first + 1.0
    D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk(), first_at=first)
    nxt = call(conv="conv-2", at=clk())
    a = D.next_action(nxt, cands, ldg, stats, clk())
    assert (a.do, a.entry, a.role) == ("send", M38, D.LEAD), a


def test_the_measure_is_the_slow_verdicts_own_margin():
    for took, slow in ((5.9, False), (6.0, True)):
        ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
        first = probe.started_at + took
        clk.t = first + 0.5
        faster = D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk(), first_at=first)
        assert (faster == M38) is slow, took
        assert D.SPEED_RATIO == 2.0


def test_without_its_first_chunk_time_the_moment_it_was_heard_counts():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    clk.t = probe.started_at + 15.0
    assert D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk()) == M38


def test_a_probe_that_showed_a_first_sign_before_the_win_is_not_held():
    ldg, clk = ledger()
    cands, stats = owner(keys=KEYS), FakeStats()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "earlier", GOOGLE)
    clk.advance(D.PROBE_S[0] + 1.0)
    cs = call(at=clk())
    lead_leg = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    probe_leg = send(cs, ldg, _until(cs, ldg, cands, stats, "probe"))
    cs.sign(H, probe_leg.key, probe_leg.started_at + 1.0, leg=probe_leg)    # it was thinking already
    clk.t = lead_leg.started_at + 3.0
    D.note_win(cs, cands, ldg, stats, M38, lead_leg.key, clk(), first_word_s=3.0)
    clk.t = probe_leg.started_at + 20.0
    assert D.note_heard(ldg, H, probe_leg.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk()) is None
    assert D.next_lead(cands, ldg, stats, clk()) == H


def test_a_silent_probe_is_still_a_busy_sign_and_its_bar_is_forgotten():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    clk.t = probe.started_at + 60.0
    assert D.note_heard(ldg, H, probe.key, D.HEARD_SILENT, cs.conv, GOOGLE, at=clk()) is None
    assert ldg.model_state(H)["state"] != "ok"
    assert H not in ldg._back
    # a later probe heard without a win of its own is judged by nothing: the main leads again, as in 1.9.1.0
    D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk() + 1.0)
    assert D.next_lead(cands, ldg, stats, clk() + 1.0) == H


def test_a_bar_older_than_its_keep_is_dropped():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    clk.t = won + D.BACK_KEPT_S + 1.0
    assert D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk()) is None


def test_a_win_of_the_main_ends_the_window_as_r1a_always_did():
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    clk.t = probe.started_at + 12.0
    D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk())
    assert ldg.slow_state(H, clk()) is not None
    ldg.answered(H, "k01", "conv-3", GOOGLE, at=clk() + 1.0)
    assert ldg.slow_state(H, clk() + 1.0) is None


@pytest.mark.parametrize("bad", [None, "x", float("nan")])
def test_note_heard_never_raises(bad):
    ldg, _clk = ledger()
    D.note_heard(ldg, H, "k00", D.HEARD_OK, "c", GOOGLE, at=bad, first_at=bad)
    D.note_heard(ldg, H, "k00", bad, "c", GOOGLE, at=bad, first_at=bad)
    ldg.beat_probe(H, bad, bad, bad, at=bad)


# ---------------------------------------------------------------------------------- a main that leads again after R1a
def _main_leads_after_its_window(m38_words=(3.0,) * 8):
    """The main was judged slow against 3.8 (its probe back four times slower); its window ran out, and the next reply
    leads on the main again. Returns what the test needs to let that lead win."""
    ldg, clk, cands, stats, cs, probe, won = _reply_with_probe(first_word_s=3.0)
    first = probe.started_at + 12.0
    clk.t = first + 0.5
    assert D.note_heard(ldg, H, probe.key, D.HEARD_OK, cs.conv, GOOGLE, at=clk(), first_at=first) == M38
    stats.words[M38] = list(m38_words)
    clk.t = first + D.SLOW_S[0] + 0.5
    nxt = call(conv="conv-2", at=clk())
    lead = D.next_action(nxt, cands, ldg, stats, clk())
    assert (lead.entry, lead.role) == (H, D.LEAD), lead
    return ldg, clk, cands, stats, nxt, send(nxt, ldg, lead)


def test_a_main_still_slow_when_it_leads_again_keeps_its_window_one_step_longer():
    ldg, clk, cands, stats, cs, leg = _main_leads_after_its_window()
    clk.t = leg.started_at + 12.0                          # it wins, but four times 3.8's usual first word
    D.note_win(cs, cands, ldg, stats, H, leg.key, clk(), first_word_s=12.0)
    st = ldg.slow_state(H, clk())
    assert st is not None and st[0] and st[1] == M38
    assert st[2] == pytest.approx(clk() + D.SLOW_S[1])     # the second step, not the first again
    assert D.next_lead(cands, ldg, stats, clk()) == M38
    assert ldg.model_state(H)["state"] == "ok"             # it serves: never busy for being slow


def test_a_main_as_fast_when_it_leads_again_ends_its_window_as_before():
    ldg, clk, cands, stats, cs, leg = _main_leads_after_its_window()
    clk.t = leg.started_at + 5.9                           # under 2 x 3 s
    D.note_win(cs, cands, ldg, stats, H, leg.key, clk(), first_word_s=5.9)
    assert ldg.slow_state(H, clk()) is None
    assert D.next_lead(cands, ldg, stats, clk()) == H


def test_a_thinking_main_is_held_by_its_first_working_chunk():
    ldg, clk, cands, stats, cs, leg = _main_leads_after_its_window()
    cs.sign(H, leg.key, leg.started_at + 2.0, leg=leg)     # it showed its thinking after 2 s
    clk.t = leg.started_at + 12.0
    D.note_win(cs, cands, ldg, stats, H, leg.key, clk(), first_word_s=12.0)
    assert ldg.slow_state(H, clk()) is None


def test_without_a_known_pace_of_the_faster_model_the_window_ends_as_before():
    ldg, clk, cands, stats, cs, leg = _main_leads_after_its_window(m38_words=(3.0, 3.0))   # under five samples
    clk.t = leg.started_at + 12.0
    D.note_win(cs, cands, ldg, stats, H, leg.key, clk(), first_word_s=12.0)
    assert ldg.slow_state(H, clk()) is None


def test_a_main_never_judged_slow_is_not_judged_by_its_own_win():
    ldg, clk = ledger()
    cands, stats = owner(keys=KEYS), FakeStats(words={M38: [3.0] * 8})
    cs = call(at=clk())
    leg = send(cs, ldg, D.next_action(cs, cands, ldg, stats, clk()))
    assert leg.entry == H
    clk.t = leg.started_at + 12.0
    D.note_win(cs, cands, ldg, stats, H, leg.key, clk(), first_word_s=12.0)
    assert ldg.slow_state(H, clk()) is None
    assert D.next_lead(cands, ldg, stats, clk()) == H


def test_a_main_slow_for_half_an_hour_then_fast_leads_again_within_five_minutes():
    """The window grows (SLOW_S) but never past its last step (5 min), and the first reply the main leads within twice
    the faster model's pace ends it: a slow spell can never keep the main out for hours (1.9.1.0's 11 h)."""
    ldg, clk, cands, stats, cs, leg = _main_leads_after_its_window()
    start = clk()
    fast_from = start + 30 * 60
    trials, longest = 0, 0.0
    while True:
        took = 12.0 if clk() < fast_from else 3.0
        clk.t = leg.started_at + took
        D.note_win(cs, cands, ldg, stats, H, leg.key, clk(), first_word_s=took)
        st = ldg.slow_state(H, clk())
        if st is None:
            break
        assert st[2] - clk() <= max(D.SLOW_S) + 1e-6
        longest = max(longest, st[2] - clk())
        clk.t = st[2] + 0.1                                # the window is over: the main leads the next reply
        trials += 1
        cs = call(conv=f"conv-t{trials}", at=clk())
        a = D.next_action(cs, cands, ldg, stats, clk())
        assert (a.entry, a.role) == (H, D.LEAD), a
        leg = send(cs, ldg, a)
        assert trials < 50
    assert longest == pytest.approx(max(D.SLOW_S))
    assert clk() - fast_from <= max(D.SLOW_S) + 3.0 + 0.2  # back in the lead at most one window after it is fast
    assert D.next_lead(cands, ldg, stats, clk()) == H
