"""1.9.0.7 S2 ``_quota``: the quota ledger per (key, model) (PLAN_1.9.0.7.md 1.1, 1.2; B0.6 correction).

Every request counts when it is sent, whatever its role. Each model is its own quota: 3.5-flash answers on a key whose
3.6-flash day is spent (the owner's logs, B0.6), and a daily 429 whose body names another model teaches no alias: it is
counted as a mismatch and rests only the key and model it came from. A daily refusal rests that key and model for the
re-test interval (1.9.0.6's ``daily_quota_cooldown_seconds``, 1 h), then the key is asked again: KAME re-tests and holds
no provider's reset clock. A stated return time is kept for display only. Learned limits count from the last daily
refusal of the (key, model), restarting at its first answer after a rest."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from decide_under_test import (D, GOOGLE, H, KEYS, M35, M36, M37, M38, OTHER, WALL0, FakeStats, VClock, call, ledger,
                               other, owner)

S = FakeStats()


def test_every_role_counts_when_it_is_sent_on_its_own_model():
    ldg, clk = ledger()
    for n, role in enumerate(D.ROLES, start=1):
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk(), role=role, lead=H)
        assert ldg.count("k00", M36) == n
    ldg.sent(M35, "k00", "c", GOOGLE, at=clk())          # 3.5 counts on its own quota, not on 3.6's
    assert ldg.count("k00", M36) == len(D.ROLES) and ldg.count("k00", M35) == 1
    ldg.sent(M37, "k00", "c", GOOGLE, at=clk())
    assert ldg.count("k00", M37) == 1 and ldg.count("k00", M38) == 0


def test_each_model_is_its_own_bucket_and_the_seed_table_is_empty():
    """B0.6: Google counts per model (and per project, which the core never infers). A seed row needs the provider's
    docs cited beside it; there is none."""
    ldg, _ = ledger()
    assert D.DEFAULT_BUCKETS == {}
    for e in (H, M38, M37, M36, M35, "gemini-3.5-flash", "other:calm-model", "gemini:gemini-3.5-flash:global"):
        assert ldg.bucket_of(e) == e


def test_3_5_answers_on_a_key_whose_3_6_day_is_spent():
    """The owner's evidence: 3.6-flash had its daily 429 on a key and 3.5-flash answered on that key minutes later."""
    ldg, clk = ledger()
    for k in KEYS[:-1]:
        ldg.refused(D.Refusal(D.DAY_SPENT, M36, k, clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    a = D.next_action(call(at=clk()), [D.Candidate(M35, GOOGLE, keys=KEYS, main=True)], ldg, S, clk())
    assert a.do == "send" and a.keys == KEYS                  # every key: 3.6's day is not 3.5's
    ranked = dict((c.entry, why) for c, why in D.rank(owner(), ldg, S, clk(), call=call(conv="c2")))
    assert ranked[M36] in D.USABLE                            # the last key of 3.6 is still free
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, KEYS[-1], clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    ranked = dict((c.entry, why) for c, why in D.rank(owner(), ldg, S, clk(), call=call(conv="c3")))
    assert ranked[M36] == "spent"
    assert ranked[M35] in D.USABLE and ranked[H] == "lead"
    # 3.5's own daily refusal rests only that key for 3.5
    ldg.refused(D.Refusal(D.DAY_SPENT, M35, "k03", clk(), bucket="gemini-3.5-flash"), "c", GOOGLE)
    assert ldg.spent("k03", M35) and not any(ldg.spent(k, M35) for k in KEYS if k != "k03")


def test_a_daily_429_teaches_the_limit():
    ldg, clk = ledger()
    assert ldg.spare(M36, KEYS) is None                   # no 429 seen: unknown, never assumed
    for _ in range(21):
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    assert ldg.learned_limit(M36) == 20                   # the 21st was refused: 20 passed
    assert ldg.spare(M36, KEYS) == pytest.approx(14 / 15)  # k00 is spent, 14 keys have their 20 left


def test_a_daily_429_naming_another_model_teaches_nothing_and_rests_only_its_own_key_and_model():
    """1.9.0.6 recorded a leg's refusal under the call's model and primary key: 116 daily 429s logged under 3.5 named
    3.6, 38 under 3.7 named 3.8. Such a body must never teach an alias (that is how the pairing came in); the port
    logs the mismatch once."""
    ldg, clk = ledger()
    before = int(D.BUCKET_MISMATCHES["n"])
    for _ in range(5):
        ldg.sent(M35, "k01", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M35, "k01", clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    assert int(D.BUCKET_MISMATCHES["n"]) == before + 1
    last = str(D.BUCKET_MISMATCHES["last"])
    assert "gemini-3.5-flash" in last and "gemini-3.6-flash" in last and "k01" not in last   # never a key
    assert ldg.bucket_of(M35) == M35
    assert ldg.spent("k01", M35)                          # the key and model it came from
    assert not ldg.spent("k01", M36) and not any(ldg.spent(k, M35) for k in KEYS if k != "k01")
    assert ldg.learned_limit(M35) is None and ldg.learned_limit(M36) is None
    a = D.next_action(call(conv="c2", at=clk()), [D.Candidate(M36, GOOGLE, keys=("k01",), main=True)], ldg, S, clk())
    assert a.do == "send" and a.keys == ("k01",)          # 3.6 is not skipped on k01 by inference


@pytest.mark.parametrize("entry, named", [
    (M36, "gemini-3.6-flash"), (M36, "models/gemini-3.6-flash"), (M36, "gemini:gemini-3.6-flash"),
    ("gemini:gemini-3.6-flash:global", "gemini-3.6-flash"), (M36, None), (M36, ""), ("other:m1", None)])
def test_a_body_naming_its_own_model_or_none_is_no_mismatch(entry, named):
    ldg, clk = ledger()
    before = int(D.BUCKET_MISMATCHES["n"])
    ldg.refused(D.Refusal(D.DAY_SPENT, entry, "k00", clk(), bucket=named), "c", GOOGLE)
    assert int(D.BUCKET_MISMATCHES["n"]) == before
    assert ldg.spent("k00", ldg.bucket_of(entry))


def test_a_daily_refusal_rests_for_the_retest_interval_not_the_stated_time():
    """B0.6: KAME re-tests; it never sleeps until a provider's reset. A refusal stating 12 h is asked again after the
    re-test interval (1.9.0.6 default 3600 s), and the stated time is there for the live line and panel."""
    assert D.DAILY_COOLDOWN_S == 3600.0
    ldg, clk = ledger()
    t0, w0 = clk(), clk.wall()
    ldg.sent(M36, "k00", "c", GOOGLE, at=t0)
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", t0, retry_after_s=12 * 3600.0, bucket="gemini-3.6-flash"),
                "c", GOOGLE)
    assert abs(ldg.spent_until("k00", M36) - (t0 + D.DAILY_COOLDOWN_S)) < 1e-6
    assert abs(ldg.stated_until("k00", M36) - (w0 + 12 * 3600.0)) < 1e-6        # display only
    cands = [D.Candidate(M36, GOOGLE, keys=("k00",), main=True)]
    clk.advance(D.DAILY_COOLDOWN_S - 1.0)
    assert ldg.spent("k00", M36)
    w = D.next_action(call(conv="c2", at=clk()), cands, ldg, S, clk())
    assert w.do == "wait" and abs(w.until - (t0 + D.DAILY_COOLDOWN_S)) < 1e-6
    clk.advance(2.0)
    assert not ldg.spent("k00", M36)
    a = D.next_action(call(conv="c3", at=clk()), cands, ldg, S, clk())
    assert a.do == "send" and a.keys == ("k00",)          # asked again, 11 h before the stated time


@pytest.mark.parametrize("stated", [None, 5.0, 60.0, 3599.0, 3601.0, 12 * 3600.0, 86400.0 * 3])
def test_a_stated_time_never_changes_the_rest(stated):
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk(), retry_after_s=stated), "c", GOOGLE)
    assert abs(ldg.spent_until("k00", M36) - (clk() + D.DAILY_COOLDOWN_S)) < 1e-6
    assert (ldg.stated_until("k00", M36) > 0) == (stated is not None)


@pytest.mark.parametrize("domain, entry", [(GOOGLE, M36), (OTHER, "other:calm-model")])
def test_with_no_stated_time_the_retest_interval_then_a_new_ask_on_any_provider(domain, entry):
    ldg, clk = ledger()
    cands = [D.Candidate(entry, domain, keys=("k00",), main=True)]
    cs = call(at=clk())
    a = D.next_action(cs, cands, ldg, S, clk())
    ldg.sent(a.entry, "k00", cs.conv, domain, at=clk(), role=a.role, bucket=a.bucket)
    ldg.refused(D.Refusal(D.DAY_SPENT, entry, "k00", clk()), cs.conv, domain)
    assert abs(ldg.spent_until("k00", ldg.bucket_of(entry)) - (clk() + D.DAILY_COOLDOWN_S)) < 1e-6
    assert ldg.stated_until("k00", ldg.bucket_of(entry)) == 0.0
    clk.advance(D.DAILY_COOLDOWN_S)
    b = D.next_action(call(conv="c2", at=clk()), cands, ldg, S, clk())
    assert b.do == "send" and b.keys == ("k00",)


def test_the_retest_interval_is_the_ports_setting(monkeypatch):
    """The port sets it from its own ``daily_quota_cooldown_seconds`` (a module global, read at call time)."""
    monkeypatch.setattr(D, "DAILY_COOLDOWN_S", 120.0)
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk()), "c", GOOGLE)
    assert abs(ldg.spent_until("k00", M36) - (clk() + 120.0)) < 1e-6


def test_the_count_runs_from_the_last_daily_refusal_and_restarts_at_the_first_answer_after_a_rest():
    ldg, clk = ledger()
    for _ in range(21):
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk()), "c", GOOGLE)
    assert ldg.learned_limit(M36) == 20 and ldg.count("k00", M36) == 0
    # a re-test refused again teaches nothing (one request since the last refusal)
    clk.advance(D.DAILY_COOLDOWN_S)
    ldg.sent(M36, "k00", "c", GOOGLE, at=clk(), role=D.RETRY)
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk()), "c", GOOGLE)
    assert ldg._limits[M36] == [20] and ldg.count("k00", M36) == 0
    # a re-test that answers: the quota is back, the count of the new day starts at that request
    clk.advance(D.DAILY_COOLDOWN_S)
    ldg.sent(M36, "k00", "c", GOOGLE, at=clk(), role=D.RETRY)
    ldg.answered(M36, "k00", "c", GOOGLE, first_word_s=3.0, at=clk())
    assert ldg.count("k00", M36) == 1 and not ldg.spent("k00", M36)
    for _ in range(19):
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
        ldg.answered(M36, "k00", "c", GOOGLE, first_word_s=3.0, at=clk())
    assert ldg.count("k00", M36) == 20
    ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk()), "c", GOOGLE)
    assert ldg._limits[M36] == [20, 20]


def test_an_answer_on_a_spent_key_and_bucket_ends_the_spent_flag():
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    assert ldg.spent("k00", M36)
    ldg.answered(M36, "k00", "c", GOOGLE, first_word_s=3.0, at=clk())
    assert not ldg.spent("k00", M36)


def test_the_core_holds_no_clock_rule():
    """B0.6: no provider's reset hour in the plugin (Google states its return time in every daily 429: 350 of 350 in
    the owner's logs, all at 04:59-05:01 BRT; KAME re-tests instead of trusting it)."""
    text = Path(D.__file__).read_text(encoding="utf-8").lower()
    assert "pacific" not in text and "import datetime" not in text and "los_angeles" not in text
    assert not any(hasattr(D, name) for name in ("pacific_reset_after", "pacific_day", "_pacific_offset_s"))


def test_the_quota_survives_a_save_and_a_load():
    ldg, clk = ledger()
    for _ in range(3):
        ldg.sent(M36, "k02", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M35, "k03", clk(), retry_after_s=7200.0, bucket="gemini-3.6-flash"),
                "c", GOOGLE)
    data = json.loads(json.dumps(ldg.to_json()))
    assert data["schema"] == D.SCHEMA == 1
    assert "buckets" not in data
    fresh = D.Ledger(clk, clk.wall).from_json(data)
    assert fresh.count("k02", M36) == 3 and fresh.spent("k03", M35) and not fresh.spent("k03", M36)
    assert abs(fresh.spent_until("k03", M35) - ldg.spent_until("k03", M35)) < 1e-6
    assert abs(fresh.stated_until("k03", M35) - ldg.stated_until("k03", M35)) < 1e-6
    assert fresh.bucket_of(M35) == M35


def test_the_saved_quota_row_keeps_the_stores_merge_shape():
    """``[key, bucket, since, count, re-test due]``: Hermes' ``core/ledger_store.py`` merges two profiles' rows by the
    third field as a string (the later wins, equal ones take the larger count and due), so ``since`` is a fixed-width
    text of when the count last restarted."""
    ldg, clk = ledger()
    ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    row = ldg.to_json()["quota"][0]
    assert row[:2] == ["k00", M36] and row[2] == "%017.3f" % 0.0 and row[3] == 1 and row[4] == 0.0
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", clk()), "c", GOOGLE)
    first = ldg.to_json()["quota"][0]
    assert first[2] == "%017.3f" % clk.wall() and first[3] == 0
    assert abs(first[4] - (clk.wall() + D.DAILY_COOLDOWN_S)) < 1e-3
    clk.advance(D.DAILY_COOLDOWN_S + 5.0)
    ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    ldg.answered(M36, "k00", "c", GOOGLE, first_word_s=2.0, at=clk())
    later = ldg.to_json()["quota"][0]
    assert later[2] > first[2] and len(later[2]) == len(first[2]) == 17 and later[3] == 1 and later[4] == 0.0


def test_an_old_file_brings_back_no_alias_and_no_day_rows():
    """A ledger saved by the B0 builds (never released) may hold the 3.5 -> 3.6 alias and Pacific-day quota rows."""
    ldg, clk = ledger()
    old = {"schema": 1, "buckets": {M35: M36, M37: M38},
           "quota": [["k00", M36, "2026-11-25", 20, clk.wall() + 3600.0]],
           "limits": {M36: [20]}}
    fresh = D.Ledger(clk, clk.wall).from_json(old)
    assert fresh.bucket_of(M35) == M35 and fresh.bucket_of(M37) == M37
    assert not fresh.spent("k00", M36) and fresh.count("k00", M36) == 0
    assert fresh.learned_limit(M36) == 20


def test_a_corrupt_or_foreign_file_reads_as_empty():
    ldg, clk = ledger()
    for junk in (None, 7, "x", {"schema": 99, "quota": [["k", "b", 1, 0, 0]]}, {"schema": 1, "quota": "bad"},
                 {"schema": 1, "quota": [[1, 2]], "models": [["x"]], "locks": [None], "rests": [[None, None, "z"]]}):
        fresh = D.Ledger(clk, clk.wall).from_json(junk)
        assert fresh.count("k", "b") == 0
        assert D.next_action(call(at=clk()), owner(), fresh, S, clk()).do == "send"


def test_spare_ignores_a_spent_key_and_counts_what_is_left():
    ldg, clk = ledger()
    ldg.sent(M36, "a", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "a", clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    for _ in range(18):
        ldg.sent(M36, "b", "c", GOOGLE, at=clk())
    # learned limit: the first 429 came with 0 passed requests counted here: nothing learned from it
    assert ldg.learned_limit(M36) is None and ldg.spare(M36, ("a", "b")) is None
    for _ in range(3):
        ldg.sent(M36, "b", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "b", clk(), bucket="gemini-3.6-flash"), "c", GOOGLE)
    assert ldg.learned_limit(M36) == 20
    assert ldg.spare(M36, ("a", "b", "c")) == pytest.approx(20 / 60)


def test_another_provider_is_per_model_too_and_never_skipped_by_inference():
    """No provider-scope seed: a daily refusal on one model of a provider rests that key for that model only."""
    ldg, clk = ledger()
    m1, m2 = other(entry="other:m1", keys=("o0", "o1")), other(entry="other:m2", keys=("o0", "o1"))
    ldg.refused(D.Refusal(D.DAY_SPENT, "other:m1", "o0", clk()), "c", OTHER)
    ldg.refused(D.Refusal(D.DAY_SPENT, "other:m1", "o1", clk()), "c", OTHER)
    ranked = dict((c.entry, why) for c, why in D.rank([m1, m2], ldg, S, clk(), call=call(conv="c2")))
    assert ranked["other:m1"] == "spent" and ranked["other:m2"] in D.USABLE


# ---------------------------------------------------------------------------- B0.7: counts over a rolling 24 hours
@pytest.mark.parametrize("wall_shift_h", [0.0, 7.3, 17.0])
def test_eight_sends_a_day_over_four_days_never_read_as_spent_and_keep_their_spare_share(wall_shift_h):
    """B0.7: in B0.6 a key and model that never met a daily refusal kept counting across days, so the owner's 3.6 use
    (about 8 sends a day per key) read under ``SPARE_SHARE`` after about three days and held optional legs back. The
    count is the sends of the last 24 hours, a rolling window of KAME's own send times, never a provider's clock: any
    wall time of day reads the same."""
    ldg, clk = ledger(VClock(wall=WALL0 + wall_shift_h * 3600.0))
    for _ in range(21):
        ldg.sent(M36, "k14", "c", GOOGLE, at=clk())
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k14", clk()), "c", GOOGLE)
    assert ldg.learned_limit(M36) == 20
    lead = D.Candidate(M36, GOOGLE, keys=("k00",), main=True)
    reads = []
    for _ in range(4 * 8):
        clk.advance(3 * 3600.0)
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
        ldg.answered(M36, "k00", "c", GOOGLE, first_word_s=3.0, at=clk())
        reads.append(ldg.count("k00", M36))
        assert not ldg.spent("k00", M36)
        assert ldg.spare(M36, ("k00",)) == pytest.approx((20 - reads[-1]) / 20.0) and D._spare_ok(lead, ldg)
    assert reads == list(range(1, 9)) + [8] * 24


def test_sends_older_than_24_hours_stop_counting_and_a_save_keeps_their_times():
    ldg, clk = ledger()
    for _ in range(5):
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    clk.advance(2 * 3600.0)
    for _ in range(3):
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    assert ldg.count("k00", M36) == 8
    clk.advance(20 * 3600.0)                                   # 22 h after the first five: saved, loaded elsewhere
    data = json.loads(json.dumps(ldg.to_json()))
    assert data["schema"] == 1 and data["quota"][0][3] == 8
    other_clk = VClock(t=50.0, wall=clk.wall())                # another process: another monotonic origin
    fresh = D.Ledger(other_clk, other_clk.wall).from_json(data)
    for step, want in ((2 * 3600.0 - 1.0, 8), (1.0, 3), (2 * 3600.0 - 1.0, 3), (1.0, 0)):
        clk.advance(step)
        other_clk.advance(step)
        assert ldg.count("k00", M36) == want and fresh.count("k00", M36) == want
    assert ldg.to_json()["quota"][0][3] == 0 and not ldg.to_json().get("sends")


def test_the_stored_send_times_stay_bounded_whatever_the_rate():
    """At most ``SENDS_KEPT`` entries per key and model, in memory and on disk. A send close to the newest entry joins
    it, so the count stays whole past the bound (a provider allowing hundreds a day is counted in full) and an entry
    leaves the window with its first send, at most one grain (``COUNT_WINDOW_S / SENDS_KEPT``) early."""
    import random

    rnd = random.Random(7)
    ldg, clk = ledger()
    grain = D.COUNT_WINDOW_S / D.SENDS_KEPT
    times = []
    for i in range(3000):
        clk.advance(rnd.choice((0.5, 3.0, 40.0, 600.0, 3000.0)))
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
        times.append(clk())
        if i % 25 == 0 or i == 2999:
            assert len(ldg._q[("k00", M36)][0]) <= D.SENDS_KEPT
            saved = [r for r in ldg.to_json()["sends"] if r[:2] == ["k00", M36]]
            assert len(saved) == 1 and 0 < len(saved[0][2]) <= D.SENDS_KEPT
            now = clk()
            whole = sum(1 for t in times if now - t < D.COUNT_WINDOW_S)
            sure = sum(1 for t in times if now - t <= D.COUNT_WINDOW_S - grain)
            assert sure <= ldg.count("k00", M36) <= whole
    assert max(ldg.count("k00", M36), whole) > D.SENDS_KEPT       # the bound was passed, the count kept whole
    ldg2, clk2 = ledger()
    for _ in range(100):
        clk2.advance(30.0)
        ldg2.sent(M38, "k00", "c", GOOGLE, at=clk2())
    ldg2.refused(D.Refusal(D.DAY_SPENT, M38, "k00", clk2()), "c", GOOGLE)
    assert ldg2.learned_limit(M38) == 99                       # a limit past the bound is learned in full


def test_a_daily_refusal_learns_the_sends_of_the_last_24_hours_and_still_rests_for_the_retest_interval():
    ldg, clk = ledger()
    for _ in range(10):                                        # sends of more than 24 h before the refusal
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    clk.advance(25 * 3600.0)
    for _ in range(21):
        clk.advance(1800.0)
        ldg.sent(M36, "k00", "c", GOOGLE, at=clk())
    t = clk()
    ldg.refused(D.Refusal(D.DAY_SPENT, M36, "k00", t, retry_after_s=9 * 3600.0), "c", GOOGLE)
    assert ldg.learned_limit(M36) == 20 and ldg.count("k00", M36) == 0
    assert abs(ldg.spent_until("k00", M36) - (t + D.DAILY_COOLDOWN_S)) < 1e-6
    clk.advance(D.DAILY_COOLDOWN_S - 1.0)
    assert ldg.spent("k00", M36)
    clk.advance(1.0)
    assert not ldg.spent("k00", M36)
    ldg.sent(M36, "k00", "c", GOOGLE, at=clk(), role=D.RETRY)   # the re-test answers: the count restarts at it
    ldg.answered(M36, "k00", "c", GOOGLE, first_word_s=3.0, at=clk())
    assert ldg.count("k00", M36) == 1 and ldg.stated_until("k00", M36) == 0.0


def test_a_b0_6_row_keeps_its_rest_and_a_loaded_count_starts_at_its_rows_restart():
    """A B0.6 row has a count but no send times: its rest comes back, its count does not (it could never age out).
    Hermes' store may load a row whose count another profile restarted later than this process's sends: those sends
    no longer count."""
    ldg, clk = ledger()
    w = clk.wall()
    old = {"schema": 1, "quota": [["k00", M36, "%017.3f" % (w - 600.0), 7, w + 1800.0]]}
    fresh = D.Ledger(clk, clk.wall).from_json(old)
    assert fresh.spent("k00", M36) and abs(fresh.spent_until("k00", M36) - (clk() + 1800.0)) < 1e-3
    assert fresh.count("k00", M36) == 0
    for _ in range(4):
        ldg.sent(M37, "k01", "c", GOOGLE, at=clk())
    clk.advance(D.COUNT_WINDOW_S / D.SENDS_KEPT + 60.0)       # past the grain: its own entry
    ldg.sent(M37, "k01", "c", GOOGLE, at=clk())
    data = json.loads(json.dumps(ldg.to_json()))
    assert D.Ledger(clk, clk.wall).from_json(data).count("k01", M37) == 5
    data["quota"][0][2] = "%017.3f" % (clk.wall() - 30.0)      # another profile's daily refusal, 30 s ago
    assert D.Ledger(clk, clk.wall).from_json(data).count("k01", M37) == 1
