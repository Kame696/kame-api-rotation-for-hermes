"""1.9.0.7 B0.6 (orchestrator, 2026-11-30): a daily refusal rests its key and model for the re-test interval; the time
the provider states is kept for display only (``Ledger.stated_until``).

- ``core/kinds.py`` passes the stated return of a daily refusal (``retry-after`` header, ``retryDelay``, or the body's
  "retry in Nh Nm Ns") as ``retry_after_s``; the core never uses it as the rest.
- ``decide.DAILY_COOLDOWN_S`` follows the ``daily_quota_cooldown_seconds`` setting (stock 3600 s).
- ``decide.BUCKET_MISMATCHES`` (a daily 429 naming another model than the one asked) is logged once per process."""
from __future__ import annotations

import importlib
import logging
from types import SimpleNamespace

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import KEYS, Owner, fresh, run  # noqa: F401

kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")
settings = R.settings
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")

TEXT = ("You exceeded your current quota, please check your plan and billing details. Please retry in 7h32m10.5s. "
        "[quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier]")


def _daily(text=TEXT, headers=None):
    exc = R.Refusal(429, text)
    exc.body = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": text}}
    if headers is not None:
        exc.response = SimpleNamespace(headers=headers)
    return exc


def test_the_bodys_retry_in_is_the_stated_return():
    k = kinds.to_kind(_daily(), "daily", status=429)
    assert k.kind == decide.DAY_SPENT
    assert abs(k.retry_after_s - (7 * 3600 + 32 * 60 + 10.5)) < 0.01


def test_a_retry_after_header_is_the_stated_return():
    k = kinds.to_kind(_daily("Daily quota spent. GenerateRequestsPerDayPerProjectPerModel", {"retry-after": "3600"}),
                      "daily", status=429)
    assert k.kind == decide.DAY_SPENT and k.retry_after_s == 3600.0


def test_with_nothing_stated_there_is_no_return_time():
    k = kinds.to_kind(_daily("Daily quota spent. GenerateRequestsPerDayPerProjectPerModel"), "daily", status=429)
    assert k.kind == decide.DAY_SPENT and k.retry_after_s is None


def test_the_retest_interval_is_the_users_setting(fresh, monkeypatch, tmp_path):
    monkeypatch.setattr(decide, "DAILY_COOLDOWN_S", 3600.0)
    monkeypatch.setenv("KAME_DAILY_COOLDOWN", "1800")
    settings.forget()
    run(fresh, Owner({"gemini-4-hydrogen": ("fast", 0.01)}))
    assert decide.DAILY_COOLDOWN_S == 1800.0


def test_the_stock_retest_interval_is_an_hour(fresh, monkeypatch):
    monkeypatch.setattr(decide, "DAILY_COOLDOWN_S", 99.0)
    settings.forget()
    run(fresh, Owner({"gemini-4-hydrogen": ("fast", 0.01)}))
    assert decide.DAILY_COOLDOWN_S == 3600.0


def test_a_bucket_mismatch_is_logged_once(fresh, monkeypatch, caplog):
    monkeypatch.setattr(decide, "BUCKET_MISMATCHES", {"n": 0, "last": ""})
    monkeypatch.setattr(walk_mod, "_MISMATCH_LOGGED", [False])
    script = {("gemini-4-hydrogen", k): ("daily", "gemini-3.6-flash") for k in KEYS[:2]}
    script["gemini-4-hydrogen"] = ("fast", 0.05)
    with caplog.at_level(logging.WARNING):
        for n in range(2):
            call = Owner(dict(script))
            call.kwargs["messages"][-1]["content"] = f"question {n}"
            run(fresh, call)
    lines = [r.getMessage() for r in caplog.records if "named another model" in r.getMessage()]
    assert decide.BUCKET_MISMATCHES["n"] >= 1
    assert len(lines) == 1, lines
    assert not any(k in lines[0] for k in KEYS), "no key in the log"
