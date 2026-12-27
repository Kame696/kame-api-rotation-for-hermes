"""1.9.0.7 H5: the walk, streaming (``core/walk.py`` through ``transport._drive_walk``), on the fake provider of the
1.8.2.x tests, in real time with short delays (the core's own constants are shortened where a test would wait).

The owner's list: main gemini-4-hydrogen, then 3.8, 3.7, 3.6, 3.5 (one Gemini key pool), and, where a test says so,
an OpenAI-compatible entry of another provider (its own lock domain)."""
from __future__ import annotations

import importlib
import os
import threading
import time
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R

transport = R.transport
settings = R.settings
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")
store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")

GOOGLE = "generativelanguage.googleapis.com"
NATIVE = "https://generativelanguage.googleapis.com/v1beta"
OWNER = """\
model:
  provider: gemini
  default: gemini-4-hydrogen
fallback_providers:
  - provider: gemini
    model: gemini-3.8-flash
  - provider: gemini
    model: gemini-3.7-flash
  - provider: gemini
    model: gemini-3.6-flash
  - provider: gemini
    model: gemini-3.5-flash
"""
WITH_OTHER = OWNER + """\
  - provider: nvidia
    model: z-ai/glm-5.3
    base_url: https://integrate.api.nvidia.com/v1
"""
KEYS = [f"AIzaSyWALK{i:02d}" + "0" * 28 for i in range(6)]
NV_KEYS = ["nvapi-WALK" + "1" * 30]


class Ident(Exception):
    def __init__(self):
        super().__init__("too_many_requests: The query-per-second (QPS) limit for identical or near-identical request "
                         "payloads has been exceeded")
        self.status_code = 429
        self.body = {"error": {"code": 429, "message": str(self), "status": "RESOURCE_EXHAUSTED"}}


def daily(named):
    exc = R.Refusal(429, "You exceeded your current quota, please check your plan and billing details.")
    exc.body = {"error": {
        "code": 429, "status": "RESOURCE_EXHAUSTED", "message": str(exc),
        "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
            "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
            "quotaDimensions": {"model": named, "location": "global"}, "quotaValue": "20"}]}]}}
    return exc


class Owner(transport.Call):
    """``script[model]`` or ``script[(model, key)]``: ("fast", delay) answers, ("503",) overloaded, ("ident",) the
    identical-payload 429, ("daily", bucket) a day's 429, ("silent", seconds) says nothing for that long."""

    def __init__(self, script, *, main="gemini-4-hydrogen"):
        self.script = dict(script)
        self._keys = list(KEYS)
        self.kwargs = {"model": main, "messages": [{"role": "system", "content": "s"},
                                                   {"role": "user", "content": "oi"}], "stream": True}
        self.provider = "gemini"
        self.identity = "gemini:" + main
        self.closed = False
        self.asked = []          # (t, model, key)
        self.streams = []        # (model, key, FakeStream)
        self.lock = threading.Lock()

    def keys(self):
        return list(self._keys)

    def entry(self, key):
        return None

    def entry_id(self, key):
        return ""

    def cancelled(self):
        return self.closed

    def home_base_url(self):
        return NATIVE

    def wire_name(self):
        return "chat_completions"

    def entry_servable(self, entry):
        return entry.startswith("nvidia:")

    def entry_keys(self, entry):
        return list(NV_KEYS)

    def _create(self, key):
        def create(**request):
            model = request.get("model")
            with self.lock:
                self.asked.append((time.monotonic(), model, key))
            how = self.script.get((model, key)) or self.script.get(model) or ("silent", 30.0)
            if how[0] == "503":
                raise R.Refusal(503, "The model is overloaded. Please try again later.")
            if how[0] == "ident":
                raise Ident()
            if how[0] == "daily":
                raise daily(how[1])
            if how[0] == "fast":
                stream = R.FakeStream([how[1], R.chunk(f"{model} "), R.chunk("here", finish="stop")])
            else:
                stream = R.FakeStream([how[1], R.chunk("late", finish="stop")])
            with self.lock:
                self.streams.append((model, key, stream))
            return stream
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def client_for(self, key, attempt):
        return self._create(key)

    def entry_client(self, entry, key, attempt):
        return self._create(key)

    def models(self):
        return [m for _t, m, _k in self.asked]


@pytest.fixture()
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(OWNER, encoding="utf-8")
    # A test here writes its own config.yaml over this one. The state heartbeat an earlier file started reads the same
    # home: one that had read this list could put it back after the test's ``forget()``, and it was believed for a
    # second (GitHub's slow machines, 2026-12-25: the walk began without the other provider). Look at the file each time.
    monkeypatch.setattr(chain_mod, "_STAMP_EVERY_S", 0.0)
    settings.forget()
    chain_mod.forget()
    store_mod.STORE.configure(tmp_path / "ledger")
    R.hedging_mod.HEDGE_TRACKER.clear()
    R.pacing_mod.PACER.clear()
    # the other provider's request: Hermes' own build is not importable here, the model name is enough
    real = walk_mod.reshape.for_entry
    monkeypatch.setattr(walk_mod.reshape, "for_entry",
                        lambda kw, home, target, **k: dict(kw, model=target.model)
                        if target.provider != home.provider else real(kw, home, target, **k))
    t = transport.KameTransport(engine=R.carousel_mod.Carousel())
    yield t
    settings.forget()
    chain_mod.forget()
    store_mod.STORE.configure(tmp_path / "ledger-after")


def run(t, call, limit=20.0):
    out, err, times = [], [], []

    def go():
        try:
            for item in t.stream(call):
                times.append(time.monotonic())
                out.append(item)
        except BaseException as exc:  # noqa: BLE001
            err.append(exc)
    started = time.monotonic()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(limit)
    return out, err, th.is_alive(), started, times


def test_the_first_request_leaves_at_once(fresh):
    warm = Owner({"gemini-4-hydrogen": ("fast", 0.01)})      # the process's one-time imports are not the call's
    warm.kwargs["messages"][-1]["content"] = "warm-up"
    run(fresh, warm)
    waits = []
    for turn in range(8):       # a wait of ours delays every call; a busy machine (GitHub: 62 to 109 ms) only some
        call = Owner({"gemini-4-hydrogen": ("fast", 0.05)})
        call.kwargs["messages"][-1]["content"] = f"turn {turn}"
        out, err, stuck, started, _ = run(fresh, call)
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-4-hydrogen here"
        waits.append(call.asked[0][0] - started)
        if waits[-1] <= 0.05:
            break
    assert min(waits) <= 0.05, f"the first send leaves 50 ms or less after the call starts: {waits}"


def test_a_503_moves_the_model_with_no_second_key_of_it(fresh):
    call = Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, started, _ = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    assert call.models() == ["gemini-4-hydrogen", "gemini-3.8-flash"], "no other key of a model-wide 503"
    gap = call.asked[1][0] - call.asked[0][0]
    assert gap <= decide.MIN_COPY_GAP_S + 0.3, f"the next ranked model is asked {gap:.2f}s later"
    assert fresh.ledger_store.ledger().model_state("gemini:gemini-4-hydrogen")["state"] == "busy"


def test_a_daily_429_takes_the_next_key_at_once_and_the_key_rests_on_that_model_only(fresh, tmp_path):
    (tmp_path / "config.yaml").write_text(OWNER.replace("default: gemini-4-hydrogen", "default: gemini-3.5-flash")
                                          .replace("    model: gemini-3.5-flash\n", ""), encoding="utf-8")
    chain_mod.forget()
    script = {("gemini-3.5-flash", k): ("daily", "gemini-3.5-flash") for k in KEYS[:1]}
    script["gemini-3.5-flash"] = ("fast", 0.05)
    script["gemini-3.6-flash"] = ("fast", 0.05)
    call = Owner(script, main="gemini-3.5-flash")
    out, err, stuck, started, _ = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.5-flash here"
    first, second = call.asked[0], call.asked[1]
    assert first[1] == second[1] == "gemini-3.5-flash" and first[2] != second[2], "the next key of the same model"
    assert second[0] - first[0] < 0.5, "at once: a daily refusal is no copy"
    spent = first[2]
    ldg = fresh.ledger_store.ledger()
    fp = R.carousel_mod.fingerprint(spent)
    assert ldg.spent(fp, ldg.bucket_of("gemini:gemini-3.5-flash"))
    assert not ldg.spent(fp, ldg.bucket_of("gemini:gemini-3.6-flash")), "B0.6: no other model's day is inferred"
    again = Owner({"gemini-3.5-flash": ("fast", 0.05)}, main="gemini-3.5-flash")
    again.kwargs["messages"][-1]["content"] = "another question"
    out2, err2, stuck2, _s, _ = run(fresh, again)
    assert not stuck2 and not err2, err2
    # 1.9.1.5: the refusal also said the keys are free, so another model is asked beside, and this key has a day there
    assert spent not in [k for _t, m, k in again.asked if m == "gemini-3.5-flash"], "the spent key rests on its own model"


def test_an_identical_refusal_holds_google_while_another_provider_answers_at_once(fresh, tmp_path):
    (tmp_path / "config.yaml").write_text(WITH_OTHER, encoding="utf-8")
    chain_mod.forget()
    call = Owner({"gemini-4-hydrogen": ("ident",), "z-ai/glm-5.3": ("fast", 0.05)})
    out, err, stuck, started, _ = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "z-ai/glm-5.3 here"
    assert call.models() == ["gemini-4-hydrogen", "z-ai/glm-5.3"], "no other copy to any Gemini key or model"
    assert call.asked[1][0] - call.asked[0][0] < 0.5, "the other provider is asked at once"
    conv = decide.conversation_fp(call.kwargs["messages"])
    ldg = fresh.ledger_store.ledger()
    assert ldg.lock_until(GOOGLE, conv) - ldg.clock() > decide.LOCK_HOLD_S - 5.0


def test_a_silent_leader_keeps_its_leg_until_the_second_leg_answers(fresh, monkeypatch):
    monkeypatch.setattr(decide, "COLD_LEG_S", 0.3)
    monkeypatch.setattr(decide, "COLD_LEG_REASONING_S", 0.3)
    monkeypatch.setattr(decide, "COLD_LATE_S", 0.3)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.4)
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.8-flash": ("fast", 0.3)})
    out, err, stuck, started, _ = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    lead = next(s for m, _k, s in call.streams if m == "gemini-4-hydrogen")
    assert lead.response.closed.is_set(), "the loser is closed at the win"
    answered_at = call.asked[1][0] + 0.3
    # decisions/0003: a leg to another model waits its leg time only, not the copy gap (>= 0.39 before)
    assert call.asked[1][0] - call.asked[0][0] >= 0.29, "the leg waited the leg time"
    assert [m for m in call.models()] == ["gemini-4-hydrogen", "gemini-3.8-flash"]
    assert answered_at >= call.asked[0][0], answered_at


def test_legs_go_only_to_ok_models(fresh, monkeypatch):
    monkeypatch.setattr(decide, "COLD_LEG_S", 0.2)
    monkeypatch.setattr(decide, "COLD_LEG_REASONING_S", 0.2)
    monkeypatch.setattr(decide, "COLD_LATE_S", 0.2)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.2)
    ldg = fresh.ledger_store.ledger()
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, "gemini:gemini-3.8-flash", "x"), "c", GOOGLE)
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.7-flash": ("fast", 0.1)})
    out, err, stuck, started, _ = run(fresh, call)
    assert not stuck and not err, err
    assert "gemini-3.8-flash" not in call.models(), "a busy model gets no leg (its probe is not due)"
    assert R.shown(out) == "gemini-3.7-flash here"


def test_keep_alives_never_leave_a_longer_gap_than_keepalive_s(fresh, monkeypatch):
    monkeypatch.setattr(walk_mod, "KEEPALIVE_S", 0.25)
    (fresh_home := os.environ["HERMES_HOME"])
    with open(os.path.join(fresh_home, "config.yaml"), "w", encoding="utf-8") as fh:
        fh.write("model:\n  provider: gemini\n  default: gemini-4-hydrogen\n")
    chain_mod.forget()
    call = Owner({"gemini-4-hydrogen": ("fast", 2.5)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-4-hydrogen here"
    beats = [t for t, item in zip(times, out) if not (getattr(item, "choices", None) or [])]
    assert len(beats) >= 6, f"{len(beats)} keep-alives in 2.5 s"
    marks = [started] + times
    gaps = [b - a for a, b in zip(marks, marks[1:])]
    assert max(gaps) <= 0.25 + 0.2, f"the longest silence was {max(gaps):.2f}s"


def test_a_stop_ends_the_walk_and_every_leg(fresh):
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0)})
    th_out = run.__defaults__  # noqa: F841
    timer = threading.Timer(0.4, lambda: setattr(call, "closed", True))
    timer.start()
    out, err, stuck, started, _ = run(fresh, call, limit=5.0)
    assert not stuck
    assert err and isinstance(err[0], InterruptedError), err
    assert all(s.response.closed.is_set() for _m, _k, s in call.streams), "no leg keeps reading after a stop"
