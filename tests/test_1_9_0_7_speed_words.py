"""1.9.0.7 - the Speed words say what the decision core does, the counter counts what the walk sends, and Fallback
"Set time" at 0 s keeps every reply on the picked model.

Found 2026-12-06 reading the panel against the core: the Speed labels and help still promised a cap from
``hedge_budget_pct`` ("Balanced · up to 1.1x", "Faster · up to 1.3x", "at most about 10% more requests"), a Faster
that races sooner and steps back for 10 minutes, and three timing settings that nothing reads since 1.9.0.7; the
counter under the buttons said +0% while requests went out beside replies (only the replies were tallied); and
"Set time" at 0 s, which the panel calls "never hand over", still walked the list in Hermes (Agent Zero's
``_kame_switch_on`` honoured it). Retired pins: tests/RETIRED_1_9_0_7.md (SPEED_WORDS).

Run:  python tools/run_tests_low.py hermes tests/test_1_9_0_7_speed_words.py
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.h1901 import (  # noqa: F401
    G, G2, KEYS, NO_LIST, SAME_ONLY, SeqCall, answer, guard, run, settings, setup, stall, transport)

D = importlib.import_module(f"{R.PACKAGE}.core.decide")
walk = importlib.import_module(f"{R.PACKAGE}.core.walk")
listen = importlib.import_module(f"{R.PACKAGE}.listen")
PLUGIN = Path(R.PLUGIN_DIR)

#: the settings whose words speak of racing a late reply
SPEED = (settings.HEDGE_MODE, settings.HEDGING_DISABLED, settings.HEDGE_MAX_LEGS, settings.THOUGHT_QUIET_S,
         settings.MODEL_SWITCH, settings.FIRST_TOKEN_WAIT, settings.FAILOVER_AFTER)
#: kept only so an older configuration still loads
UNREAD = (settings.HEDGE_QUANTILE, settings.HEDGE_COLD_S, settings.HEDGE_COLD_REASONING_S)


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    settings.forget()
    yield monkeypatch
    settings.forget()


def _set(monkeypatch, key, value):
    monkeypatch.setenv(settings.env_name(key), str(value))
    settings.forget()


def _texts(key):
    row = settings.describe(key)
    out = [row["title"], row["help"], row["recommendation"], row["when"], row["detail"], row["choice_footnote"]]
    out += list((row["choice_labels"] or {}).values()) + list((row["choice_help"] or {}).values())
    return [str(text) for text in out if text]


# -- the words -------------------------------------------------------------------------------------------------------

def test_the_speed_labels_promise_no_multiplier_whatever_the_old_budget_says(env):
    # 1.9.1.1 (owner points 124, 125): one switch, "Save requests (one at a time)"; "max" reads as the switch off
    want = {"off": "On", "adaptive": "Off", "max": "Off"}
    assert settings.describe(settings.HEDGE_MODE)["choice_labels"] == want
    _set(env, settings.HEDGE_BUDGET_PCT, 40)            # nothing reads the budget since 1.9.0.7
    assert settings.describe(settings.HEDGE_MODE)["choice_labels"] == want


def test_no_speed_text_promises_a_budget_a_third_key_or_a_sooner_faster(env):
    for key in SPEED:
        for text in _texts(key):
            for stale in ("budget", "third key", "a notch sooner", "up to 1.", "Speed allows"):
                assert stale not in text, (key, stale, text)
    row = settings.describe(settings.HEDGE_MODE)
    for text in list(row["choice_labels"].values()) + list(row["choice_help"].values()) + [row["choice_footnote"]]:
        assert "%" not in text and "10 minutes" not in text, text


def test_faster_says_it_is_balanced(env):
    # 1.9.1.1 (owner points 124, 125): Faster is gone from the screen; a stored "max" is the switch off, said in the
    # same words as Balanced, and nothing names three modes any more
    row = settings.describe(settings.HEDGE_MODE)
    assert row["choice_labels"]["max"] == row["choice_labels"]["adaptive"] == "Off"
    assert row["choice_help"]["max"] == row["choice_help"]["adaptive"]
    assert row["title"] == "Save requests (one at a time)"
    for text in (row["detail"], row["when"], row["help"], row["choice_footnote"]):
        assert "Faster" not in text and "Balanced" not in text and "Saver" not in text, text


def test_the_three_timing_settings_say_nothing_reads_them(env):
    for key in UNREAD:
        row = settings.describe(key)
        assert row["title"].endswith("(no longer used)"), row["title"]
        assert row["help"].startswith("Not read since 1.9.0.7"), row["help"]
        assert row["recommendation"] == "Ignore it."
        assert row["when"].startswith("Never"), row["when"]


def test_no_shipped_path_reads_the_three_timing_settings():
    """What makes "Not read since 1.9.0.7" true: only ``core/hedging.py``'s threshold names them, and nothing calls
    it (or its aliases)."""
    names = ("HEDGE_QUANTILE", "HEDGE_COLD_S", "HEDGE_COLD_REASONING_S",
             "hedge_quantile", "hedge_cold_s", "hedge_cold_reasoning_s")
    readers = []
    for root, dirs, files in os.walk(PLUGIN):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if not name.endswith(".py"):
                continue
            path = Path(root) / name
            rel = path.relative_to(PLUGIN).as_posix()
            if rel in ("settings.py", "core/hedging.py"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            readers += [(rel, n) for n in names + (".threshold(", ".p95(", ".percentile(") if n in text]
    assert readers == []


# -- "Set time" at 0 s -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode,seconds,off", [
    ("auto", None, False), ("never", None, True), ("timed", 0, True), ("timed", 30, False), ("auto", 0, False),
])
def test_switching_is_off_for_never_and_for_a_set_time_of_zero(env, mode, seconds, off):
    _set(env, settings.MODEL_SWITCH, mode)
    if seconds is not None:
        _set(env, settings.FAILOVER_AFTER, seconds)
    assert settings.switching_off() is off
    assert walk._never_switch() is off
    assert listen._never_switch() is off


def test_ignore_my_fallback_list_turns_switching_off(env):
    _set(env, settings.NO_MODEL_FALLBACK, "1")
    assert settings.switching_off() and walk._never_switch() and listen._never_switch()


def test_the_switching_sentence_says_a_set_time_works_as_automatic_and_zero_is_off(env):
    """The panel's sentence for the list (Agent Zero's twin: test_v1_9_0_7_speed_words.py, the same words)."""
    state = importlib.import_module(f"{R.PACKAGE}.state")
    chain = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
    env.setattr(chain, "read", lambda home=None: ("gemini:gemini-3.8-flash", ("gemini:gemini-3.7-flash",)))
    _set(env, settings.MODEL_SWITCH, "timed")
    _set(env, settings.FAILOVER_AFTER, 60)
    view = state._fallback_view([])
    assert view["state"] == "on"
    assert view["why"].startswith("Switching: automatic - when your provider is busy, Hermes answers with the next "
                                  "model below at once; the same when your model is out of today's quota or every "
                                  "key is resting")
    assert view["why"].endswith("is always tried first."), view["why"]      # 1.9.1.6 (owner point 281)
    assert view["held"] is False
    _set(env, settings.FAILOVER_AFTER, 0)
    view = state._fallback_view([])
    assert (view["state"], view["why"]) == ("off_by_zero", "Fallback: off - turn it on with the switch of your list.")
    assert view["held"] is True
    _set(env, settings.MODEL_SWITCH, "auto")
    assert "set time" not in state._fallback_view([])["why"]


@pytest.fixture()
def short(guard, monkeypatch):
    """The 1.9.0.7 matrix's timers: cold triggers 0.3 s, retry schedules 0.5 s, answer quiet bound 0.5 s."""
    monkeypatch.setenv("KAME_ANSWER_QUIET_S", "0.5")
    settings.forget()
    for name, value in (("COLD_LEG_S", 0.3), ("COLD_LEG_REASONING_S", 0.3), ("COLD_LATE_S", 0.6)):
        monkeypatch.setattr(D, name, value)
    monkeypatch.setattr(D, "ONLY_RETRY_S", (0.5,) * 5)
    monkeypatch.setattr(D, "PROBE_S", (0.5,) * 5)
    return guard


@pytest.mark.parametrize("seconds,shown,models", [
    (0, "backup done", {G}),            # 0 means never hand over: the stall gets its backup on the picked model
    (30, "g2 done", {G, G2}),           # any other number works as Automatic: the next model races the stall
])
def test_a_set_time_of_zero_keeps_the_reply_on_the_picked_model(short, tmp_path, monkeypatch, seconds, shown, models):
    setup(tmp_path, SAME_ONLY)
    _set(monkeypatch, settings.MODEL_SWITCH, "timed")
    _set(monkeypatch, settings.FAILOVER_AFTER, seconds)
    call = SeqCall(by_model={G: [stall(), answer("backup")], G2: [answer("g2")]}, keys=KEYS)
    res = run(short, call, cap=D.MIN_COPY_GAP_S + 5.0)
    assert res.err is None and not res.cut and res.shown == shown, (res.err, res.cut, res.shown, call.opened)
    assert {m for m, _, _ in call.opened} == models


# -- the counter under the Speed buttons -----------------------------------------------------------------------------

@pytest.mark.parametrize("chain,plans,shown,column", [
    (SAME_ONLY, {G: [stall(), stall()], G2: [answer("g2")]}, "g2 done", "race"),
    (NO_LIST, {G: [stall(), answer("backup")]}, "backup done", "backup"),
], ids=["another model races the stall", "the same model backs the stall up"])
def test_the_counter_counts_each_request_sent_beside_a_reply(short, tmp_path, chain, plans, shown, column):
    setup(tmp_path, chain)
    call = SeqCall(by_model={m: list(p) for m, p in plans.items()}, keys=KEYS)
    res = run(short, call, cap=D.MIN_COPY_GAP_S + 5.0)
    assert res.err is None and res.shown == shown and len(call.opened) == 2, (res.err, res.shown, call.opened)
    hour = short.speed_view()["hour"]
    assert hour["replies"] == 1 and hour[column] == 1 and hour["extra_pct"] == 100.0, hour


def test_a_reply_that_needed_nothing_beside_it_counts_no_extra_request(short, tmp_path):
    setup(tmp_path, SAME_ONLY)
    call = SeqCall(by_model={G: [answer("fast")], G2: [answer("g2")]}, keys=KEYS)
    res = run(short, call, cap=5.0)
    assert res.err is None and res.shown == "fast done" and len(call.opened) == 1
    hour = short.speed_view()["hour"]
    assert hour["replies"] == 1 and hour["extra_pct"] == 0.0, hour
