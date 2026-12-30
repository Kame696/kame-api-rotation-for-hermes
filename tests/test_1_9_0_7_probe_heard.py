"""1.9.0.7, MECHANISMS M4 (R6): a probe that lost the race is heard to its first working chunk, as 1.8.4.2 (S1e)
to 1.9.0.6 did, so a busy model the user put first comes back once it serves again.

The owner's live A/B of 2026-12-04 (his keys, his list): after one 503 the main was asked beside every reply (a probe),
cut at the fallback's win before it could say a word, and never led again (rounds 7-12 all on gemini-3.5-flash). The
1.9.0.7 walk closed every loser at the win; the judge that heard the probe went with the old transport paths
(f09b7ab). Same defect for any model of the list: one 503 and it stayed out. These tests run the walk on the fake
provider of the 1.8.2.x tests, in real time with short delays."""
from __future__ import annotations

import importlib
import json
import os
import time
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import OWNER, Owner, run

transport = R.transport
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
timings = importlib.import_module(f"{R.PACKAGE}.timings")

GOOGLE = "generativelanguage.googleapis.com"
MAIN = "gemini:gemini-4-hydrogen"


@pytest.fixture()
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(OWNER, encoding="utf-8")
    R.settings.forget()
    chain_mod.forget()
    timings.forget()
    store_mod.STORE.configure(tmp_path / "ledger")
    R.hedging_mod.HEDGE_TRACKER.clear()
    R.pacing_mod.PACER.clear()
    t = transport.KameTransport(engine=R.carousel_mod.Carousel())
    yield t
    R.settings.forget()
    chain_mod.forget()
    timings.forget()
    store_mod.STORE.configure(tmp_path / "ledger-after")


class Late(Owner):
    """Adds ("late503", seconds): the stream opens, says nothing for that long, then fails with a 503."""

    def _create(self, key):
        base = super()._create(key)

        def create(**request):
            model = request.get("model")
            how = self.script.get(model)
            if not how or how[0] != "late503":
                return base.chat.completions.create(**request)
            with self.lock:
                self.asked.append((time.monotonic(), model, key))
            stream = R.FakeStream([how[1], R.Refusal(503, "The model is overloaded. Please try again later.")])
            with self.lock:
                self.streams.append((model, key, stream))
            return stream
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _busy_main_due(t):
    """The main gave one 503 more than PROBE_S[0] ago: busy, its probe due (the A/B's round 7)."""
    ldg = t.ledger_store.ledger()
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, MAIN, "x", at=ldg.clock() - decide.PROBE_S[0] - 1.0), "c", GOOGLE)
    assert ldg.model_state(MAIN)["state"] == "busy"
    return ldg


def _until(check, limit=4.0):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return bool(check())


def _main_stream(call):
    return next(s for m, _k, s in call.streams if m == "gemini-4-hydrogen")


def _rows(call):
    path = timings._destination()
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    return [r for r in rows if r.get("call_id") == call._kame_call_id and r.get("role")]


# -- the decision core ------------------------------------------------------------------------------------------------
def test_the_core_hears_a_probe_ok_and_silent():
    clock = [100.0]
    ldg = decide.Ledger(lambda: clock[0], lambda: 1_000_000.0 + clock[0])
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, MAIN, "k", at=100.0), "c", GOOGLE)
    ldg.slow(MAIN, "gemini:gemini-3.5-flash", at=100.0)
    decide.note_heard(ldg, MAIN, "k", decide.HEARD_OK, "c", GOOGLE, at=101.0)
    assert ldg.model_state(MAIN)["state"] == "ok", "heard serving: its busy state ends"
    assert ldg.slow_state(MAIN, 101.0) is not None, "a lost race is no proof of speed: a slow window stays"
    decide.note_heard(ldg, MAIN, "k", decide.HEARD_SILENT, "c", GOOGLE, at=102.0)
    assert ldg.model_state(MAIN)["state"] == "busy", "heard silent: a busy sign"
    decide.note_heard(ldg, MAIN, "k", decide.HEARD_SILENT, "c", GOOGLE, at=103.0)
    st = ldg.model_state(MAIN)
    assert st["n"] == 2 and st["probe_due"] == 103.0 + decide.PROBE_S[1], "each silence one probe step longer"
    decide.note_heard(ldg, MAIN, "k", None, "c", GOOGLE, at=104.0)
    assert ldg.model_state(MAIN)["n"] == 2, "no verdict (a probe cut by a stop, an empty end) teaches nothing"


def test_a_probe_is_heard_at_least_probe_hear_s_and_as_long_as_its_models_slow_first_words():
    class Stats:
        def __init__(self, p95):
            self.p95 = p95

        def first_word_q(self, entry, q):
            return self.p95 if q == 0.95 else None
    assert decide.hear_s(MAIN, None) == decide.PROBE_HEAR_S
    assert decide.hear_s(MAIN, Stats(4.0)) == decide.PROBE_HEAR_S
    assert decide.hear_s(MAIN, Stats(75.0)) == 75.0, "a thinking model's usual silence is no busy sign"


# -- the walk ---------------------------------------------------------------------------------------------------------
def test_a_probe_that_lost_is_heard_and_its_model_leads_the_next_reply(fresh):
    ldg = _busy_main_due(fresh)
    # 1.9.1.3: the probe's first word comes within twice the winner's (1.0 s against 0.55 s), so the main is as fast
    # and leads again; at SPEED_RATIO times or more it would wait behind the winner (test_1_9_1_3_main_back_slow.py)
    call = Owner({"gemini-4-hydrogen": ("fast", 1.0), "gemini-3.8-flash": ("fast", 0.55)})
    out, err, stuck, _started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    assert sorted(call.models()) == ["gemini-3.8-flash", "gemini-4-hydrogen"], "the lead and the main's probe"
    first_send = min(t for t, _m, _k in call.asked)      # the process's one-time imports are not the call's
    assert times[-1] - first_send < 0.8, "the reply is never held for the probe (its word comes at 1.0 s)"
    assert _until(lambda: ldg.model_state(MAIN)["state"] == "ok"), \
        "the probe's first word, after the win, ends the main's busy state"
    assert _until(lambda: _main_stream(call).response.closed.is_set()), "heard, then closed"
    # the probe's row is written after its stream closes: read the file until it is there (CI 49680073782, macOS)
    assert _until(lambda: sorted((r["role"], r["leg_outcome"]) for r in _rows(call))
                  == [("lead", "won"), ("probe", "lost")]), _rows(call)
    again = Owner({"gemini-4-hydrogen": ("fast", 0.05), "gemini-3.8-flash": ("fast", 0.05)})
    again.kwargs["messages"][-1]["content"] = "another question"
    out2, err2, stuck2, _s, _t2 = run(fresh, again)
    assert not stuck2 and not err2, err2
    assert again.models() == ["gemini-4-hydrogen"], "the next reply starts on the main again"
    assert R.shown(out2) == "gemini-4-hydrogen here"


def test_a_probe_heard_silent_is_busy_one_step_longer_and_closed(fresh, monkeypatch):
    monkeypatch.setattr(decide, "PROBE_HEAR_S", 0.6)
    ldg = _busy_main_due(fresh)
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.8-flash": ("fast", 0.15)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    assert _until(lambda: ldg.model_state(MAIN)["n"] == 2), "silence past the hearing time is one more busy sign"
    assert _until(lambda: _main_stream(call).response.closed.is_set()), "the silent probe is closed"
    # the row is written after the stream closes (a slow macOS runner read the file first: CI 47709350096)
    assert _until(lambda: [r["role"] for r in _rows(call) if r.get("entry") == MAIN] == ["probe"]), \
        "one row for its one request"


def test_a_probe_heard_failing_is_read_as_any_refusal(fresh):
    ldg = _busy_main_due(fresh)
    call = Late({"gemini-4-hydrogen": ("late503", 0.6), "gemini-3.8-flash": ("fast", 0.15)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    assert _until(lambda: ldg.model_state(MAIN)["n"] == 2), "its 503 after the win is one more busy sign"
    mine = [r for r in _rows(call) if r.get("entry") == MAIN]
    assert len(mine) == 1 and mine[0]["role"] == "probe" and mine[0]["leg_outcome"] == decide.MODEL_BUSY, mine


# -- 1.9.1.9: the way back from the Reserve -----------------------------------------------------------------------------
@pytest.mark.parametrize("main_after,leads", [(0.9, True), (0.9, False)])
def test_a_good_model_heard_beside_the_reserve_leads_the_next_reply(fresh, monkeypatch, tmp_path, main_after, leads):
    """The good models were silent a moment ago: the reply starts on the Reserve at once with the main beside it. The main
    speaks after the win: inside RESERVE_S of when it left it leads the next reply, later it does not."""
    lanes = importlib.import_module(f"{R.PACKAGE}.lanes")
    monkeypatch.setattr(lanes, "_path", lambda: tmp_path / "lanes.json")
    lanes.forget()
    lite = "gemini:gemini-3.5-flash"
    assert lanes.set_reserve(lite, True)[0]
    good = ["gemini:" + m for m in ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash")]
    if not leads:
        monkeypatch.setattr(decide, "RESERVE_S", 0.5)
    ldg = fresh.ledger_store.ledger()
    for e in good:
        ldg.slow(decide.SILENT_MARK + e, lite, ldg.clock())
    call = Owner({m.split(":")[1]: ("fast", main_after) for m in good} | {"gemini-3.5-flash": ("fast", 0.2)})
    out, err, stuck, _started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.5-flash here" and call.models()[0] == "gemini-3.5-flash"
    assert times[-1] - min(t for t, _m, _k in call.asked) < 0.7, "nothing is waited for the good ones"
    beside = [m for m in call.models() if m != "gemini-3.5-flash"]
    assert len(beside) == 1, call.models()
    entry = "gemini:" + beside[0]
    assert _until(lambda: [r["leg_outcome"] for r in _rows(call) if r.get("entry") == entry] == ["lost"]), _rows(call)
    assert (not decide._silent_lately([SimpleNamespace(entry=entry, patient=False)], ldg, ldg.clock())) is leads
    again = Owner({m.split(":")[1]: ("fast", 0.05) for m in good} | {"gemini-3.5-flash": ("fast", 0.05)})
    again.kwargs["messages"][-1]["content"] = "another question"
    out2, err2, stuck2, _s, _t2 = run(fresh, again)
    lanes.forget()
    assert not stuck2 and not err2, err2
    assert again.models()[0] == ("gemini-4-hydrogen" if leads else "gemini-3.5-flash"), again.models()
