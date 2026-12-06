"""1.9.0.7 - the audit matrix of 1.9.0.1 (every user, every provider) on the decision core's own timers.

``test_1_9_0_1_matrix.py`` measured the quiet guard and its rescue legs (0.2 s here), the hand-over to Hermes'
fallback and the busy window; 1.9.0.7 deleted those (tests/RETIRED_1_9_0_7.md, RESCUE, HANDOVER, BUSY). The promise
stays: whatever the shape of the list, the number of keys and the way the provider fails, KAME answers from what it
can serve, and waits only where nothing else exists to ask. The rules that decide each row:

- a cold leader gets ONE same-model backup at its cold trigger (L3, decisions/0004), after the copy gap of its own
  call and model (L5, MIN_COPY_GAP_S, decisions/0003);
- a stall or silence lets the next model of the list race it at its trigger (L1/L2);
- never two legs of one call on one key (L8, PLAN_1.9.0.7 1.4: measured on fewkeys, B0.4 N4), but S1's one stall leg:
  with one key a silent or stalled stream gets one more request on that key at the stall point, the next model of the
  list first (rows 4, 5, 7; decisions/0006, 2026-12-06: they asserted a wait until the dead-connection ceiling);
- a 503 is the model's busy sign: the next model at once, or the same model again on its retry schedule;
- a model on another provider is Hermes' to switch to, never KAME's (the reply is not handed over while KAME can
  serve it: test_1_9_0_7_foreign_handover.py).

Real time and real threads. The core's cold triggers are 0.3 s here and its retry schedules 0.5 s; the answer quiet
bound is 0.5 s. Outcomes: ``answers <text>`` within the bound, or ``waits`` (still running at the cap).
"""
from __future__ import annotations

import importlib

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.h1901 import (  # noqa: F401
    G, G2, KEYS, MIXED, MIXED_SAME_FIRST, NO_LIST, SAME_ONLY, SeqCall, answer, busy, guard, run, settings, setup,
    silent, stall, transport)

D = importlib.import_module(f"{R.PACKAGE}.core.decide")
ONE = KEYS[:1]
GAP = "gap"      # the bound is the copy gap of the call and model plus slack: a same-model copy waits for it (L5)

# name, chain, keys, plans by model, never-switch, outcome, bound (seconds, or GAP), requests
ROWS = [
    # -- thinks, then stalls --------------------------------------------------------------------------------------
    ("1 stall | no list | 4 keys", NO_LIST, KEYS, {G: [stall(), answer("backup")]}, False, "answers backup done",
     GAP, 2),
    ("2 stall | [G, G2, groq] | 4 keys", MIXED_SAME_FIRST, KEYS, {G: [stall(), stall()], G2: [answer("g2")]}, False,
     "answers g2 done", GAP, 2),
    ("3 stall | [G, groq] | 4 keys", MIXED, KEYS, {G: [stall(), answer("backup")]}, False, "answers backup done",
     GAP, 2),
    ("4 stall | no list | 1 key", NO_LIST, ONE, {G: [stall(), answer("again")]}, False, "answers again done", GAP,
     2),
    ("5 stall | [G, G2] | 1 key", SAME_ONLY, ONE, {G: [stall()], G2: [answer("g2")]}, False, "answers g2 done", GAP,
     2),
    # the stall request shares the main's model and key (here it leaves at the 2 s copy gap, past the short stall
    # point) and is refused: the main's request stays open and answers, no third request (decisions/0006)
    ("5b silent, its stall request 503 | no list | 1 key", NO_LIST, ONE, {G: [answer("late", delay=3.0), busy()]},
     False, "answers late done", 4.5, 2),
    # -- silent from the start ------------------------------------------------------------------------------------
    ("6 silent | no list | 4 keys", NO_LIST, KEYS, {G: [silent(), answer("backup")]}, False, "answers backup done",
     GAP, 2),
    ("7 silent | no list | 1 key", NO_LIST, ONE, {G: [silent(), answer("x")]}, False, "answers x done", GAP, 2),
    # -- 503 ------------------------------------------------------------------------------------------------------
    ("8 503 | [G, G2] | 4 keys", SAME_ONLY, KEYS, {G: [busy(), silent()], G2: [answer("g2")]}, False,
     "answers g2 done", 1.0, 2),
    ("9 503 | no list | 4 keys", NO_LIST, KEYS, {G: [busy(), answer("late")]}, False, "answers late done", GAP, 2),
    ("10 503 | [G, groq] | 1 key", MIXED, ONE, {G: [busy(), answer("late")]}, False, "answers late done", GAP, 2),
    # -- "Never switch" ----------------------------------------------------------------------------------------------
    ("N1 never: 503 | [G, groq] | 4 keys", MIXED, KEYS, {G: [busy(), answer("retried")]}, True,
     "answers retried done", GAP, 2),
    ("N2 never: stall | [G, G2] | 4 keys", SAME_ONLY, KEYS, {G: [stall(), answer("backup")], G2: [answer("g2")]},
     True, "answers backup done", GAP, 2),
]


@pytest.fixture(autouse=True)
def _short_timers(guard, monkeypatch):
    monkeypatch.setenv("KAME_ANSWER_QUIET_S", "0.5")
    settings.forget()
    for name, value in (("COLD_LEG_S", 0.3), ("COLD_LEG_REASONING_S", 0.3), ("COLD_LATE_S", 0.6)):
        monkeypatch.setattr(D, name, value)
    monkeypatch.setattr(D, "ONLY_RETRY_S", (0.5,) * 5)
    monkeypatch.setattr(D, "PROBE_S", (0.5,) * 5)


@pytest.mark.parametrize("name,chain,keys,plans,never,outcome,bound,requests", ROWS, ids=[r[0] for r in ROWS])
def test_every_user_every_provider_on_the_core(guard, tmp_path, monkeypatch, name, chain, keys, plans, never, outcome,
                                               bound, requests):
    setup(tmp_path, chain)
    if never:
        monkeypatch.setattr(settings, "model_switch_mode", lambda: "never")
    bound = D.MIN_COPY_GAP_S + 2.0 if bound == GAP else bound
    call = SeqCall(by_model={m: list(p) for m, p in plans.items()}, keys=keys)
    res = run(guard, call, cap=bound if outcome == "waits" else bound + 3.0)
    where = f"{name}: {res.took:.2f}s, shown {res.shown!r}, err {type(res.err).__name__ if res.err else None}, " \
            f"opened {[(m, k[-30:-29]) for m, k, _ in call.opened]}"
    if outcome == "waits":
        assert res.cut and res.err is None, where              # nothing else to ask: never an error to Hermes
    else:
        assert res.err is None and not res.cut, where
        assert res.shown == outcome[len("answers "):], where
        assert res.took < bound, where
    assert len(call.opened) == requests, where
    if never:
        assert {m for m, _, _ in call.opened} == {G}, where      # Never switch: the main model only
    if len(keys) > 1 and requests > 1 and {m for m, _, _ in call.opened} == {G}:
        assert len({k for _, k, _ in call.opened}) == requests, where   # L8: each copy on its own key
