"""1.9.1.0 defect B (owner point 112): one 503 kept his main model off for hours.

His Hermes, 2026-12-12 20:41: gemini-4-hydrogen (his main) answered one 503. From then until 12-13 07:49 it was never
asked again: about 45 replies led on gemini-3.6-flash, and the first "oi" of the morning took 61.7 s (3.6 silent, 3.8
silent, hydrogen raced only at 50 s by S1 and answered in 10 s). Replayed with the shipped core on his ledger.json:
R6 skipped hydrogen's probe because ``_spare_ok`` read 0.0. The spare comes from the learned daily limit, the median
of [4, 1, 5] = 4 sends for hydrogen, against Google's stated 20 a day (refusals.jsonl; RULES F6): every key that had
sent 4 hydrogen requests in 24 h read as having nothing left.

A probe is one request on a key that is not resting (``_free_keys`` skips a key refused for the day), and it is how
the main comes back (R6, MECHANISMS M4). It is never held by the spare (``_probe_leg`` no longer asks ``_spare_ok``): P1 (the main leads) and P2 (never idle).
Speed legs keep L6 (``test_1_9_0_7_decide_legs`` L6 tests unchanged)."""
from __future__ import annotations

from decide_under_test import D, GOOGLE, H, M38, FakeStats, call, ledger, owner, send

HIS_KEYS = tuple(f"k{i:02d}" for i in range(14))
#: learned daily limits in his ledger.json on 12-13 (sends counted before a daily 429)
HIS_LIMITS = {H: [4, 1, 5]}


def _until_send(cs, ldg, cands, stats, limit_s):
    start = ldg.clock()
    while ldg.clock() - start <= limit_s:
        a = D.next_action(cs, cands, ldg, stats, ldg.clock())
        if a.do != "wait":
            return a
        ldg.clock.advance(min(a.until - ldg.clock(), 1.0))      # the ports ask the core again every second
    return None


def his_night():
    """Hydrogen sent 5 requests on each of his 14 keys that afternoon, then one 503 at night; 11 h later, a new chat."""
    ldg, clk = ledger()
    ldg.from_json({"schema": D.SCHEMA, "limits": {ldg.bucket_of(H): HIS_LIMITS[H]}})
    for k in HIS_KEYS:
        for n in range(5):
            ldg.sent(H, k, "afternoon", GOOGLE, at=clk() - 20000.0 + n)
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k03", clk()), "night", GOOGLE)
    clk.advance(11 * 3600.0)
    return ldg, clk


def test_his_spare_reads_zero_for_the_main():
    ldg, _clk = his_night()
    assert ldg.learned_limit(ldg.bucket_of(H)) == 4
    assert ldg.spare(ldg.bucket_of(H), HIS_KEYS) == 0.0


def test_the_morning_reply_asks_the_main_again_at_once():
    ldg, clk = his_night()
    cands, stats = owner(keys=HIS_KEYS), FakeStats()
    t0 = clk()
    cs = call(at=t0)
    first = D.next_action(cs, cands, ldg, stats, clk())
    assert (first.entry, first.role) == (M38, D.LEAD), first       # hydrogen still reads busy: the next model leads
    send(cs, ldg, first)
    a = _until_send(cs, ldg, cands, stats, limit_s=5.0)
    assert a is not None, "the main was not asked in the first 5 s"
    assert (a.entry, a.role, a.why) == (H, D.PROBE, D.PROBE), a
    assert clk() - t0 < D.MIN_COPY_GAP_S + 1.0
