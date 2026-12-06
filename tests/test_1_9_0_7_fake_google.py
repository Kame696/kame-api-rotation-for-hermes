"""1.9.0.7 S1: the fake Google is one pure module (``04_plugins/kame/tools/fake_google.py``) with an injected clock and
random source, shared by the real-time speed gate (``tools/scenario_session.py``) and the virtual-time simulator.

The regression lock: on a recorded request list, the module gives exactly the outcomes (kind and seconds) that P1's
in-file classes gave (``Calibrated`` and the old nine scenarios' ``Google`` of ``tools/scenario_session.py`` at commit
d040388). ``fixtures/fake_google_p1_golden.json`` holds the list and P1's outcomes; it was produced by running P1's
own classes on a virtual clock (``python tests/test_1_9_0_7_fake_google.py --regen <P1 scenario_session.py>``, with
the file exported by ``git show d040388:04_plugins/kame/hermes/tools/scenario_session.py``).

B0.6 (the quota is per model): the regeneration runs P1's classes with two facts substituted from the shared module,
``QUOTA_BUCKET`` (empty) and each scenario's ``used`` (per key and model). Only ``quota`` and ``replay`` change:
``quota`` from its 14th request on (a 3.7 request P1's shared bucket refused as daily passes the day check, and its
draws shift every later outcome: 287 of 300 differ), ``replay`` from its first (a 3.5 request P1 refused as daily
reaches the lock: 300 of 300). ``lock`` and ``storms`` (fresh keys) give P1's original outcomes, byte for byte.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import random
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
KTOOLS = HERE.parents[1] / "tools"
GOLDEN = HERE / "fixtures" / "fake_google_p1_golden.json"
SESSION = HERE.parent / "tools" / "scenario_session.py"

if __name__ != "__main__" and not (KTOOLS / "gate.py").is_file():
    pytest.skip("the shared tools folder is not beside this port (a public clone)", allow_module_level=True)


def _load_fake():
    spec = importlib.util.spec_from_file_location("kame_fake_google_under_test", KTOOLS / "fake_google.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


FG = _load_fake() if (KTOOLS / "fake_google.py").is_file() else None
MAIN = "gemini-4-hydrogen"
MODELS = [MAIN, "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"]
OLD = ("calm", "main503", "storm", "identical", "daily", "onespent", "midspent", "thinking", "trickle")
CAL = ("lock", "storms", "quota", "replay")


def messages(conv, steps):
    """The harness's message shape: a system line, the first user message, then tool steps."""
    out = [{"role": "system", "content": f"Session c{conv}"}, {"role": "user", "content": "pergunta 1"}]
    for i in range(steps):
        tid = f"t{i}"
        out.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": tid, "type": "function", "function": {"name": "terminal", "arguments": "{}"}}]})
        out.append({"role": "tool", "tool_call_id": tid, "content": f"result {i}"})
    return out


def request_list(calibrated, seed):
    """A deterministic request list: (t, model, key index, conversation, steps). The calibrated one spans 45 minutes
    over 15 keys; the old one spans 60 s over 14 keys and repeats payloads within a second (the old identical rule)."""
    rng = random.Random(seed)
    rows, t = [], 0.0
    span, n, keys = (2700.0, 300, 15) if calibrated else (60.0, 120, 14)
    for _ in range(n):
        if rows and rng.random() < 0.3:
            t = round(t + rng.uniform(0.05, 1.2), 3)
            _t, model, _k, conv, steps = rows[-1]
            rows.append([t, rng.choice(MODELS) if rng.random() < 0.5 else model, rng.randrange(keys), conv, steps])
            continue
        t = round(t + rng.expovariate(n / span), 3)
        rows.append([t, rng.choice(MODELS), rng.randrange(keys), rng.randrange(3), rng.randrange(5)])
    return rows


# ------------------------------------------------------------------------------------------- P1's classes, re-run
def _p1_namespace(source_path):
    """P1's constants, helpers and the two fake classes, executed on a virtual clock (``VT``) with sleeps recorded."""
    src = Path(source_path).read_text(encoding="utf-8")
    tree = ast.parse(src)
    wanted_assign = {"MAIN", "IDENT", "DAILY_LIMIT", "QUOTA_BUCKET", "LOCK_P", "LOCK_WINDOW_S", "LOCK_TRIGGER",
                     "P503_BUSY", "P503_CALM", "STORMS_POOLED", "STORMS_1125", "FIRST_WORD", "LATENCY",
                     "USED_1125_2213", "CAL"}
    wanted_def = {"Refusal", "daily", "per_minute", "busy", "_stem", "_sample", "_lock_p", "Calibrated", "Google"}
    body = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)]
            if any(name in wanted_assign for name in names):
                body.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in wanted_def:
            body.append(node)
    vt, slept = [0.0], []
    fake_time = SimpleNamespace(monotonic=lambda: vt[0], sleep=lambda s: slept.append(s))
    ns = {"__name__": "p1", "time": fake_time, "random": random, "threading": threading, "json": json,
          "hashlib": __import__("hashlib"), "KEYS": [f"K{i:02d}" for i in range(16)],
          "REQ_LOCK": threading.Lock(), "_clock": lambda: vt[0]}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(source_path), "exec"), ns)
    return ns, vt, slept


def _p1_kind(exc, ident_text):
    status = getattr(exc, "status_code", None)
    text = json.dumps(getattr(exc, "body", {}), default=str)
    if status == 503:
        return "503"
    if ident_text in text:
        return "ident"
    if "PerDay" in text:
        return "daily"
    if "PerMinute" in text:
        return "minute"
    return f"err{status}"


def regenerate(source_path):
    """Run P1's own classes on the recorded lists and write the golden file."""
    out = {"how": "P1's Calibrated (seed 1907) and Google (seed 7) of tools/scenario_session.py at commit d040388, "
                  "run on a virtual clock over the request lists below; outcome = [kind, seconds] where seconds is "
                  "the first-word delay of an answer or the refusal's latency (P1 slept it). B0.6: P1's calibrated "
                  "class runs with the shared module's QUOTA_BUCKET (per model) and each scenario's used counts "
                  "(per key and model) substituted; only quota and replay change.",
           "calibrated": {}, "old": {}}
    for scen in CAL:
        ns, vt, slept = _p1_namespace(source_path)
        ns["QUOTA_BUCKET"] = dict(FG.QUOTA_BUCKET)                         # B0.6: per model
        ns["CAL"][scen] = dict(ns["CAL"][scen], used=FG.CAL[scen]["used"])  # B0.6: the day spent per key and model
        fake = ns["Calibrated"](ns["CAL"][scen])
        rows = request_list(True, seed=CAL.index(scen) + 11)
        outcomes = []
        for t, model, k, conv, steps in rows:
            vt[0] = t
            req = {}
            try:
                delay = fake.ask(model, ns["KEYS"][k], messages(conv, steps), req)
                outcomes.append(["answer", delay])
            except ns["Refusal"] as exc:  # the refusal is the outcome
                outcomes.append([_p1_kind(exc, ns["IDENT"][:40]), slept[-1]])
        out["calibrated"][scen] = {"requests": rows, "outcomes": outcomes}
    for scen in OLD:
        ns, vt, slept = _p1_namespace(source_path)
        fake = ns["Google"](scen)
        rows = request_list(False, seed=OLD.index(scen) + 31)
        outcomes = []
        for t, model, k, conv, steps in rows:
            vt[0] = t
            before = len(slept)
            try:
                delay = fake.ask(model, ns["KEYS"][k], messages(conv, steps))
                outcomes.append(["answer", delay])
            except ns["Refusal"] as exc:
                outcomes.append([_p1_kind(exc, ns["IDENT"][:40]), sum(slept[before:])])
        out["old"][scen] = {"requests": rows, "outcomes": outcomes}
    GOLDEN.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------------------------- the tests
GOLD = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.is_file() else None


@pytest.mark.parametrize("scen", CAL)
def test_the_calibrated_fake_gives_p1s_outcomes_on_the_recorded_list(scen):
    rows = GOLD["calibrated"][scen]["requests"]
    vt = [0.0]
    fake = FG.Calibrated(FG.CAL[scen], lambda: vt[0], random.Random(1907))
    got = []
    for t, model, k, conv, steps in rows:
        vt[0] = t
        got.append(list(fake.ask(model, k, messages(conv, steps))))
    assert got == GOLD["calibrated"][scen]["outcomes"]
    assert {kind for kind, _ in got} >= {"answer"}


def test_the_recorded_lists_cover_every_outcome_of_the_calibrated_fake():
    kinds = {kind for scen in CAL for kind, _ in GOLD["calibrated"][scen]["outcomes"]}
    assert kinds == {"answer", "daily", "ident", "503"}


def _identical_per_model(rows, p1):
    """decisions/0003: the old ``identical`` window counts the copies of a payload on the same MODEL (P1: on any
    model). A request P1 refused only because of a copy on another model gets what P1's ``identical`` gave a request
    outside the window: a 503 on the main, an answer in 1.5 s on any other model. Every other outcome is P1's."""
    last, out = {}, []
    for (t, model, k, conv, steps), outcome in zip(rows, p1):
        fp = json.dumps(messages(conv, steps), sort_keys=True, default=str)
        prev = last.get((fp, model))
        last[(fp, model)] = t
        if outcome[0] == "ident" and not (prev is not None and t - prev < 1.5):
            outcome = ["503", 0.3] if model == MAIN else ["answer", 1.5]
        out.append(outcome)
    return out


@pytest.mark.parametrize("scen", OLD)
def test_the_old_nine_give_p1s_outcomes_on_the_recorded_list(scen):
    rows = GOLD["old"][scen]["requests"]
    vt = [0.0]
    fake = FG.OldGoogle(scen, lambda: vt[0], random.Random(7), main=MAIN)
    got = []
    for t, model, k, conv, steps in rows:
        vt[0] = t
        got.append(list(fake.ask(model, k, messages(conv, steps))))
    want = GOLD["old"][scen]["outcomes"]
    if scen == "identical":
        want = _identical_per_model(rows, want)
        assert want != GOLD["old"][scen]["outcomes"], "the recorded list holds copies on other models"
    assert got == want


def test_the_old_lists_cover_every_outcome_of_the_old_fake():
    kinds = {kind for scen in OLD for kind, _ in GOLD["old"][scen]["outcomes"]}
    assert kinds == {"answer", "daily", "ident", "503", "minute"}


def test_the_stem_is_p1s_conversation_scope():
    a = messages(1, 0)
    b = messages(1, 3)          # a tool step later: the same conversation
    c = messages(2, 0)          # another system line: another conversation
    assert FG.stem(a) == FG.stem(b) != FG.stem(c)
    assert len(FG.stem(a)) == 12


def test_the_fake_never_sleeps_and_a_45_minute_replay_runs_in_under_10_s(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("the fake slept")))
    vt = [0.0]
    fake = FG.Calibrated(FG.CAL["replay"], lambda: vt[0], random.Random(5))
    rng = random.Random(3)
    started = time.perf_counter()
    kinds = {}
    while vt[0] < 2700.0:
        kind, seconds = fake.ask(rng.choice(MODELS), rng.randrange(15), messages(0, rng.randrange(6)))
        assert seconds >= 0.0
        kinds[kind] = kinds.get(kind, 0) + 1
        vt[0] += 0.25
    assert time.perf_counter() - started < 10.0
    assert kinds.get("answer") and kinds.get("503") and kinds.get("daily") and kinds.get("ident")


def test_a_key_counts_every_request_that_passes_the_day_check_on_its_own_model():
    """B0.6: the quota is per key and model. 3.5 answers on a key whose 3.6 day is spent (the owner's logs)."""
    vt = [0.0]
    cfg = {"steps": [1], "gap": 0.0, "lock": False, "start_locked": False, "storms": None,
           "used": {"gemini-3.6-flash": [FG.DAILY_LIMIT - 2]}}
    fake = FG.Calibrated(cfg, lambda: vt[0], random.Random(1))
    assert FG.QUOTA_BUCKET == {}
    first = fake.ask("gemini-3.6-flash", 0, messages(0, 0))[0]
    second = fake.ask("gemini-3.6-flash", 0, messages(0, 0))[0]
    third = fake.ask("gemini-3.6-flash", 0, messages(0, 0))[0]
    assert first != "daily" and second != "daily" and third == "daily"
    assert all(fake.ask("gemini-3.5-flash", 0, messages(0, 0))[0] != "daily" for _ in range(5))   # its own day
    assert fake.ask("gemini-3.6-flash", 1, messages(0, 0))[0] != "daily"   # another key has its own day


def test_the_replay_starts_from_the_day_spent_per_key_and_model():
    """B0.6: the owner's 2026-11-25 22:13 state, correctly attributed rows only: 3.6's day spent on 6 keys (P1's
    shared-bucket table said 11 of 14), and every model of the list with its own counts."""
    used = FG.CAL["replay"]["used"]
    assert set(used) == set(FG.MODELS) and all(len(v) == 15 for v in used.values())
    assert sum(1 for n in used["gemini-3.6-flash"] if n >= FG.DAILY_LIMIT) == 6
    assert all(n < FG.DAILY_LIMIT for m in FG.MODELS if m != "gemini-3.6-flash" for n in used[m])
    assert set(FG.CAL["quota"]["used"]) == set(FG.MODELS)                  # one left on every key and model


def test_keys_of_one_project_share_its_day_and_the_core_is_never_told():
    """B0.6 coverage scenarios: ``keys_per_project`` puts keys in one Google project (one quota per project and
    model); the harness still hands the core 15 separate keys."""
    vt = [0.0]
    fake = FG.Calibrated(FG.CAL["sameproject"], lambda: vt[0], random.Random(2))
    assert [fake.project_of(k) for k in range(15)] == [k // 3 for k in range(15)]
    kinds = [fake.ask("gemini-3.6-flash", k, messages(0, 0))[0] for k in (0, 1, 2, 3)]
    assert kinds[0] != "daily" and kinds[1] == kinds[2] == "daily" and kinds[3] != "daily"
    assert fake.ask("gemini-3.5-flash", 1, messages(0, 0))[0] != "daily"   # per model inside the project
    one = FG.Calibrated(FG.CAL["oneproject"], lambda: vt[0], random.Random(2))
    assert {one.project_of(k) for k in range(15)} == {0}
    assert [one.ask("gemini-3.6-flash", k, messages(0, 0))[0] == "daily" for k in range(6)] == [False] * 5 + [True]


def test_a_daily_refusal_states_the_return_time_for_display():
    vt = [0.0]
    fake = FG.Calibrated(FG.CAL["replay"], lambda: vt[0], random.Random(1))
    assert fake.reset_in_s() == FG.RESET_IN_S == 6 * 3600 + 47 * 60       # 22:13 -> 05:00 BRT
    vt[0] = 600.0
    assert fake.reset_in_s() == FG.RESET_IN_S - 600.0


def test_the_speed_gate_imports_the_shared_fake():
    text = SESSION.read_text(encoding="utf-8")
    assert "import fake_google" in text
    assert "class Calibrated:" in text and "FG.Calibrated(" in text and "FG.OldGoogle(" in text
    assert "LOCK_P = (" not in text and "STORMS_POOLED = {" not in text     # the constants live in the shared module


def test_the_speed_gate_takes_the_simulators_seed():
    """B0.4 C9: env SEED s gives the calibrated fake ``Random(1907 + s)`` and the old nine ``Random(7 + s)``, the
    simulator's seed s (``tools/decide_sim.py``), for the comparator's re-run rule (section 3: SEED=1, SEED=2)."""
    text = SESSION.read_text(encoding="utf-8")
    assert 'SEED = int(os.environ.get("SEED", "0"))' in text
    assert "random.Random(1907 + SEED)" in text and "random.Random(7 + SEED)" in text
    assert "random.Random(1907))" not in text and "random.Random(7)," not in text
    sim = (HERE.parents[1] / "tools" / "decide_sim.py")
    if sim.is_file():
        sim_text = sim.read_text(encoding="utf-8")
        assert "random.Random(1907 + seed)" in sim_text and "random.Random(7 + seed)" in sim_text


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--regen":
        regenerate(sys.argv[2])
        print(f"wrote {GOLDEN}")
    else:
        print(__doc__)
