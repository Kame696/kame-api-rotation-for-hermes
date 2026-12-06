"""1.9.0.7 S2/S3 ``_more_is_never_slower``: adding a key, a model or a provider never raises the first-word median or
p90 beyond noise, over 20 seeds on each calibrated scenario (STRATEGY D1). Run on the virtual-time simulator
(``04_plugins/kame/tools/decide_sim.py``: the decision core against the shared fake Google), with the core under test
(``decide_under_test.PATH``). Noise is the gate's own allowance: ``max(1.1 x before, before + 0.3 s)``.

Also a few checks of the simulator itself, since the B0.3 sweep reads its numbers."""
from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path

import pytest

import decide_under_test

KTOOLS = Path(__file__).resolve().parents[2] / "tools"
if not (KTOOLS / "gate.py").is_file():
    pytest.skip("the shared tools folder is not beside this port (a public clone)", allow_module_level=True)


def _load_sim():
    spec = importlib.util.spec_from_file_location("kame_decide_sim_under_test", KTOOLS / "decide_sim.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SIM = _load_sim() if (KTOOLS / "decide_sim.py").is_file() else None
SEEDS = 20
CALIBRATED = ("lock", "storms", "quota", "replay")


def _pooled(scen, **kw):
    return SIM.aggregate([SIM.run(decide_under_test.D, scen, seed, **kw) for seed in range(SEEDS)])


def _noise(before):
    return max(1.1 * before, before + 0.3)


@pytest.mark.parametrize("scen", CALIBRATED)
def test_more_is_never_slower(scen):
    base = _pooled(scen)
    more = {
        "a key": _pooled(scen, keys_n=16),
        "a model": _pooled(scen, models=SIM.OWNER_MODELS + ["gemini-3.9-flash"]),
        "a provider": _pooled(scen, mixed=True),
    }
    for what, agg in more.items():
        assert agg["answered"] >= base["answered"], (scen, what, agg["answered"], base["answered"])
        assert agg["first_med"] <= _noise(base["first_med"]), (scen, what, "median", agg["first_med"], base["first_med"])
        assert agg["first_p90"] <= _noise(base["first_p90"]), (scen, what, "p90", agg["first_p90"], base["first_p90"])


def test_the_simulator_runs_the_replay_in_virtual_time_and_one_seed_is_one_outcome():
    started = time.perf_counter()
    a = SIM.run(decide_under_test.D, "replay", 3)
    assert time.perf_counter() - started < 10.0
    b = SIM.run(decide_under_test.D, "replay", 3)
    assert a == b
    assert a["calls"] == 12 and a["requests"] >= a["answers"] > 0
    assert a["internal_errors"] == 0


def test_the_simulator_knows_every_scenario_of_the_gate():
    assert set(SIM.SCENARIOS) >= {"calm", "main503", "storm", "identical", "daily", "onespent", "midspent",
                                  "thinking", "trickle", "lock", "storms", "quota", "replay", "mixed", "single",
                                  "fewkeys"}


def test_the_invariants_are_counted_from_the_requests():
    reqs = [
        {"t": 0.0, "entry": "gemini:gemini-4-hydrogen", "key": "k00", "host": 0, "stem": "s", "domain": "g",
         "outcome": "503", "end": 1.0, "first": None, "cut": None, "role": "lead", "bucket": "b"},
        {"t": 1.5, "entry": "gemini:gemini-4-hydrogen", "key": "k01", "host": 0, "stem": "s", "domain": "g",
         "outcome": "ident", "end": 2.0, "first": None, "cut": None, "role": "lead", "bucket": "b"},
        {"t": 10.0, "entry": "gemini:gemini-3.6-flash", "key": "k02", "host": 0, "stem": "s", "domain": "g",
         "outcome": "cut", "end": 20.0, "first": None, "cut": 20.0, "role": "lead", "bucket": "c"},
        {"t": 30.0, "entry": "gemini:gemini-3.6-flash", "key": "k03", "host": 0, "stem": "s", "domain": "g",
         "outcome": "daily", "end": 30.5, "first": None, "cut": None, "role": "lead", "bucket": "c"},
        {"t": 31.0, "entry": "gemini:gemini-3.6-flash", "key": "k03", "host": 0, "stem": "s", "domain": "g",
         "outcome": "answered", "end": 35.0, "first": 35.0, "cut": None, "role": "leg", "bucket": "c"},
    ]
    calls = [{"answered": True, "first": 35.0, "path": ["H", "3.6", "3.6"]}]
    inv = SIM.invariants(reqs, calls, calibrated=True, gap_s=2.0, schedule=(60.0,), one_model=False)
    assert inv["walk_503"] == 1            # after the 503 the next request went to H on another key
    assert inv["copy_gap"] == 1            # 1.5 s after a copy that reached the lock check
    assert inv["into_lock"] == 3           # three requests within 40 s of the "identical" told at 2.0
    assert inv["cut_alone"] == 1
    assert inv["spent_again"] == 1         # 3.6 again on the key and model just told "daily", inside the re-test rest
    assert inv["leg_to_busy"] == 1         # H was busy (503 told at 1.0, probe at 61): the 1.5 s request


# ------------------------------------------------------------------------------- B0.6: per model, the re-test, users
def test_the_shared_quota_users_are_gate_rows():
    """Keys in one Google project, all keys in one project, a provider whose day covers the whole key: coverage rows
    of ``--table`` (the core is never told and never infers it)."""
    assert {"sameproject", "oneproject", "accountscope", "accountmodel"} <= set(SIM.SCENARIOS) <= set(SIM.TARGETS)
    assert {"skip_inferred", "daily_twice", "spent_again", "lost_with_quota"} <= set(SIM.INVARIANTS)


@pytest.mark.parametrize("scen", ("replay", "quota", "sameproject", "oneproject", "accountscope", "daily"))
def test_nothing_is_skipped_without_its_own_refusal_and_one_daily_refusal_per_retest(scen):
    runs = [SIM.run(decide_under_test.D, scen, seed) for seed in range(5)]
    for r in runs:
        assert r["skip_inferred"] == 0 and r["daily_twice"] == 0 and r["spent_again"] == 0, (scen, r)
        assert r["lost_with_quota"] == 0, (scen, r)
    if scen in ("sameproject", "oneproject"):
        assert sum(r["shared_refused"] for r in runs) > 0      # what not inferring costs is reported
        assert all(r["answers"] == r["calls"] for r in runs)


def test_skip_inferred_catches_a_core_that_infers_a_shared_quota(monkeypatch):
    """The invariant is real: the P1 pairing put back as a seed makes the replay skip 3.5 on 3.6's refusals."""
    monkeypatch.setattr(decide_under_test.D, "DEFAULT_BUCKETS", {"gemini-3.5-flash": "gemini-3.6-flash"})
    assert sum(SIM.run(decide_under_test.D, "replay", seed)["skip_inferred"] for seed in range(3)) > 0


def test_a_retest_after_the_interval_is_not_spent_again():
    base = {"entry": "gemini:gemini-3.6-flash", "host": 0, "stem": "s", "domain": "g", "first": None, "cut": None,
            "role": "lead", "bucket": "b", "key": "k00"}
    reqs = [dict(base, t=0.0, outcome="daily", end=0.5), dict(base, t=100.0, outcome="daily", end=100.5),
            dict(base, t=4000.0, outcome="daily", end=4000.5)]
    inv = SIM.invariants(reqs, [{"answered": False, "first": None, "path": []}], calibrated=False, gap_s=2.0,
                         schedule=(60.0,), one_model=False, retest_s=3600.0)
    assert inv["spent_again"] == 1 and inv["daily_twice"] == 1       # the one at 100 s; 4000 s is the re-test


# -------------------------------------------------------------------------------- B0.4 C9: the simulator's additions
def test_a_request_closed_by_the_patience_stop_is_stopped_open_not_cut_alone():
    """N3: L7 lists the user's stop among the legitimate closes, so a request closed by the harness's patience stop
    (600 s calibrated, 120 s old nine) is reported as ``stopped_open``; its call counts as unanswered."""
    base = {"entry": "gemini:gemini-4-hydrogen", "stem": "s", "domain": "g", "first": None, "role": "lead",
            "bucket": "b"}
    reqs = [dict(base, t=0.0, key="k00", host=0, outcome="stopped", end=600.0, cut=600.0, stopped=True),
            dict(base, t=700.0, key="k01", host=1, outcome="cut", end=720.0, cut=720.0)]
    calls = [{"answered": False, "first": None, "path": ["H"]}, {"answered": False, "first": None, "path": ["H"]}]
    inv = SIM.invariants(reqs, calls, calibrated=True, gap_s=2.0, schedule=(60.0,), one_model=False)
    assert inv["stopped_open"] == 1 and inv["cut_alone"] == 1 and inv["no_answer"] == 2
    runs = [SIM.run(decide_under_test.D, "single", seed) for seed in range(SEEDS)]
    assert sum(r["cut_alone"] for r in runs) == 0
    assert sum(r["stopped_open"] for r in runs) > 0                  # B0.3 counted these as cut_alone
    assert all(r["stopped_open"] <= r["no_answer"] * decide_under_test.D.MAX_LEGS for r in runs)


def test_the_table_has_thinking60_and_per_run_bands():
    """The row ``thinking60`` (``thinking``, 60 turns), and per-run bands for the comparator: the 90th percentile over
    runs of requests per answer, first-word median and p90, and the 10th percentile of the answered share."""
    assert "thinking60" in SIM.SCENARIOS and SIM.TURNS_OF["thinking60"] == 60 and "thinking60" in SIM.TARGETS
    assert all(r["calls"] == 60 for r in (SIM.run(decide_under_test.D, "thinking60", seed) for seed in range(2)))
    runs = [SIM.run(decide_under_test.D, "lock", seed) for seed in range(10)]
    band = SIM.aggregate(runs)["band"]
    rpa = sorted(r["requests"] / r["answers"] for r in runs)
    meds = sorted(SIM._q(r["firsts"], 0.5) for r in runs)
    p90s = sorted(SIM._q(r["firsts"], 0.9) for r in runs)
    shares = sorted(r["answers"] / r["calls"] for r in runs)
    assert band == {"rpa_p90": round(rpa[9], 2), "med_p90": meds[9], "p90_p90": p90s[9],
                    "answered_p10": round(shares[1], 3)}


def test_warm_seeds_the_owners_five_days_and_only_on_the_calibrated_fake():
    cold = SIM.Sim(decide_under_test.D, "storms", 0)
    warm = SIM.Sim(decide_under_test.D, "storms", 0, warm=True)
    assert cold.stats.answer_rate("gemini:gemini-3.6-flash") == (0, 0)
    a, n = warm.stats.answer_rate("gemini:gemini-3.6-flash")
    assert n == 10 and 0 < a < 10
    assert len(warm.stats.words["gemini:gemini-3.6-flash"]) == 20
    assert warm.stats.answer_rate("gemini:gemini-3.7-flash")[0] < a                # 3.7 storms most of the time
    assert SIM.Sim(decide_under_test.D, "calm", 0, warm=True).stats.outcomes == {}


def test_check_reads_the_restated_bounds():
    """The bounds of the B0.4 decision's restated table (audit/2026-11-30-decide-sweep.md)."""
    t = SIM.TARGETS
    assert t["storm"]["rpa"] == (2.67, 2) and t["identical"]["rpa"] == (1.17, 2)
    assert (t["lock"]["rpa"], t["lock"]["med"], t["lock"]["p90"]) == ((1.50, 2), 8.0, 72.0)
    assert t["lock"]["runs"] == {"lock_max_s": (65.0, None), "lock_over_60s": (0.5, 2)}
    assert (t["storms"]["answered"], t["storms"]["rpa"], t["storms"]["med"], t["storms"]["p90"]) == \
        (0.999, (1.85, 2), 7.5, 45.0)
    assert t["storms"]["runs"] == {"sick_before_36": (1.3, 5)}
    assert (t["quota"]["rpa"], t["quota"]["med"], t["quota"]["p90"]) == ((1.30, 2), 6.6, 62.0)
    assert (t["replay"]["answered"], t["replay"]["rpa"], t["replay"]["med"], t["replay"]["p90"]) == \
        (0.98, (4.2, 2), 12.0, 120.0)
    assert t["replay"]["runs"] == {"lock_max_s": (110.0, None), "sick_before_36": (2.0, None)}
    assert (t["single"]["answered"], t["single"]["rpa"]) == (0.87, (2.8, 2))
    assert (t["fewkeys"]["answered"], t["fewkeys"]["rpa"], t["fewkeys"]["med"], t["fewkeys"]["p90"]) == \
        (0.999, (1.6, 2), 8.5, 62.0)
    assert (t["thinking60"]["rpa"], t["thinking60"]["med"], t["thinking60"]["p90"]) == ((1.3, 1), 2.7, 2.7)
    zero = {"total": 0, "mean": 0.0, "worst": 0, "per_run": [0, 0]}
    agg = {"seeds": 2, "calls": 24, "answered": 24, "requests": 36, "req_per_answer": 1.5, "first_med": 8.0,
           "first_p90": 72.0, "internal_errors": 0, "lock_max_s": {"total": 130, "mean": 65.0, "worst": 120},
           "lock_over_60s": {"total": 1, "mean": 0.5, "worst": 2}, "sick_before_36": {"total": 2, "mean": 1.0,
                                                                                     "worst": 2}}
    for name in ("no_answer", "try_again", "cut_alone", "copy_gap", "leg_to_busy", "spent_again", "into_lock",
                 "walk_503", "walk_503_scheduled"):
        agg[name] = dict(zero)
    assert SIM.check("lock", agg) == []                                   # every bound met exactly
    assert any("req/ans" in m for m in SIM.check("lock", dict(agg, req_per_answer=1.51)))
    assert any("first p90" in m for m in SIM.check("lock", dict(agg, first_p90=72.1)))
    assert any("lock_max_s mean" in m for m in SIM.check("lock", dict(agg, lock_max_s={"mean": 65.1, "worst": 0,
                                                                                       "total": 0})))
    assert any("lock_over_60s worst" in m for m in SIM.check("lock", dict(agg, lock_over_60s={"mean": 0.5,
                                                                                              "worst": 3,
                                                                                              "total": 1})))
    assert any("answered" in m for m in SIM.check("lock", dict(agg, answered=23)))
    assert not any("answered" in m for m in SIM.check("replay", dict(agg, answered=24 - 0)))
    assert any("answered" in m for m in SIM.check("storms", dict(agg, answered=23)))     # 95.8% < 99.9%
    for name in ("cut_alone", "into_lock", "copy_gap", "leg_to_busy", "spent_again"):
        assert any(name in m for m in SIM.check("lock", dict(agg, **{name: dict(zero, total=1, worst=1)})))
    assert any("walk_503" in m for m in SIM.check("lock", dict(agg, walk_503=dict(zero, per_run=[1, 0]))))
