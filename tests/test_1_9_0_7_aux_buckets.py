"""1.9.0.7 H10: background jobs keep off the chat's quota buckets.

The owner's log (study, "Own-initiative checks" 2): 12 title timeouts and 32 more refusals were spent on the chat's
own models - the title's lite model timed out and Hermes' auxiliary fallback sent the job down the chat's models.
Now a background job's candidates are filtered before the core ranks them (``transport._aux_filter``):

* a title on a model off the chat's buckets runs there (one more key of it may join), never on a chat model;
* Hermes' own fallback hop of a title onto a chat model is stopped before any request (``_aux_off_lane``);
* an important job (vision) runs on its own model first, then off-chat models, and on a chat bucket only while that
  bucket's day is at least half left (or unknown);
* compression never changes model (0025 D6, kept).
The owner's config shape: hydrogen, 3.8, 3.7, 3.6, 3.5 for the chat; titles, vision and compression pinned to
gemini-3.5-flash-lite. Fake time where the job waits; real time (short) where a leg joins."""
from __future__ import annotations

import importlib
import os
import threading
import time
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import KEYS, OWNER, Owner

transport = R.transport
settings = R.settings
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
switch_budget = importlib.import_module(f"{R.PACKAGE}.core.switch_budget")

LITE = "gemini-3.5-flash-lite"
CHAT = {"gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"}
PINNED = OWNER + """\
auxiliary:
  title_generation:
    provider: gemini
    model: gemini-3.5-flash-lite
  vision:
    provider: gemini
    model: gemini-3.5-flash-lite
  compression:
    provider: gemini
    model: gemini-3.5-flash-lite
"""


class Clock:
    def __init__(self):
        self.now = 1_900_000_000.0
        self.lock = threading.Lock()

    def time(self):
        return self.now

    def monotonic(self):
        return self.now

    def time_ns(self):
        return int(self.now * 1e9)

    def sleep(self, seconds):
        with self.lock:
            self.now += max(0.0, float(seconds))


class Job(Owner):
    """A background job of Hermes on ``model``: ``plan(model, n)`` says what the n-th request to a model does."""

    def __init__(self, model, task, plan, clock=None):
        super().__init__({}, main=model)
        self.kwargs["messages"][-1]["content"] = f"{task} please"
        self.channel, self.task, self.task_known = "secondary", task, True
        self.plan, self.clock, self.per_model = plan, clock, {}

    def _create(self, key):
        def create(**request):
            model = request.get("model")
            with self.lock:
                self.per_model[model] = n = self.per_model.get(model, 0) + 1
                self.asked.append((self.clock.now if self.clock else time.monotonic(), model, key))
            how = self.plan(model, n)
            if how[0] == "503":
                raise R.Refusal(503, "The model is overloaded. Please try again later.")
            if how[0] == "fast":
                return R.FakeStream([how[1], R.chunk(f"{model} "), R.chunk("here", finish="stop")])
            return R.FakeStream([how[1], R.chunk("late", finish="stop")])
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _home(monkeypatch, tmp_path, config=PINNED):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(config, encoding="utf-8")
    settings.forget()
    monkeypatch.setattr(chain_mod, "_STAMP_EVERY_S", 0.0)     # why: the ``fresh`` of test_1_9_0_7_walk_stream
    chain_mod.forget()
    switch_budget.reset_all()
    R.hedging_mod.HEDGE_TRACKER.clear()


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    c = Clock()
    fake_time = SimpleNamespace(time=c.time, monotonic=c.monotonic, time_ns=c.time_ns, sleep=c.sleep,
                                strftime=time.strftime, localtime=time.localtime, gmtime=time.gmtime,
                                perf_counter=time.perf_counter)
    monkeypatch.setattr(R.carousel_mod, "time", fake_time)
    monkeypatch.setattr(transport, "time", fake_time)
    t = transport.KameTransport(engine=R.carousel_mod.Carousel())
    yield t, c
    settings.forget()
    chain_mod.forget()


@pytest.fixture()
def real(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    yield transport.KameTransport(engine=R.carousel_mod.Carousel())
    settings.forget()
    chain_mod.forget()


def _stream(t, call, limit=60.0):
    out, err = [], []

    def go():
        try:
            for item in t.stream(call):
                out.append(item)
        except BaseException as exc:  # noqa: BLE001
            err.append(exc)
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(limit)
    assert not th.is_alive(), "the job never ended"
    return out, err


def test_a_title_on_a_busy_lite_model_never_reaches_a_chat_list_model(fake):
    t, clock = fake
    call = Job(LITE, "title_generation", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert err and isinstance(err[0], (transport.KameAuxTimeout, transport.KameAuxStopped)), (out, err)
    assert {m for _t, m, _k in call.asked} == {LITE}, "no request on a chat-list model"
    assert len(call.asked) <= 3, "within the title's three requests"


def test_hermes_fallback_hop_of_a_title_onto_the_chat_is_stopped_before_any_request(fake):
    t, clock = fake
    call = Job("gemini-4-hydrogen", "title_generation", lambda model, n: ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert err and isinstance(err[0], transport.KameAuxStopped), (out, err)
    assert call.asked == [], "no request: the chat's keys are kept for the chat"
    text = str(err[0])
    assert "not sent to" in text and "kept for your chat" in text


def test_a_title_hop_with_no_pin_is_stopped_too_but_its_first_request_is_not(fake, monkeypatch, tmp_path):
    t, clock = fake
    (tmp_path / "config.yaml").write_text(OWNER, encoding="utf-8")         # no auxiliary block: Hermes' default
    chain_mod.forget()
    first = Job("gemini-3.6-flash", "title_generation", lambda model, n: ("503",), clock)
    out, err = _stream(t, first)
    assert err and first.asked and first.asked[0][1] == "gemini-3.6-flash", "Hermes' default title model is asked"
    clock.sleep(2.0)                                     # Hermes' auxiliary fallback: the main model, moments later
    hop = Job("gemini-4-hydrogen", "title_generation", lambda model, n: ("fast", 0.0), clock)
    out, err = _stream(t, hop)
    assert err and isinstance(err[0], transport.KameAuxStopped) and hop.asked == []
    answered = Job("gemini-3.6-flash", "title_generation", lambda model, n: ("fast", 0.0), clock)
    clock.sleep(200.0)
    out, err = _stream(t, answered)
    assert not err and answered.asked, "a later title (no hop) is sent again; its busy model's free sibling answers"


def test_a_lite_model_hanging_answers_through_its_second_leg_before_the_30_s_aux_timeout(real):
    """The core's L3: the same model on another key once the leader is silent past the model's own p95 first word
    (learned: here about 1.5 s), within the title's three requests."""
    t = real
    health = R.transport.HEALTH
    for i in range(20):
        health.note_first_word(f"gemini:{LITE}", False, 0.5 + i * 0.05)
    warm = Job(LITE, "title_generation", lambda model, n: ("fast", 0.0))
    warm.kwargs["messages"][-1]["content"] = "warm-up"
    _stream(t, warm)
    call = Job(LITE, "title_generation", lambda model, n: ("silent", 30.0) if n == 1 else ("fast", 0.05))
    started = time.monotonic()
    out, err = _stream(t, call, limit=40.0)
    assert not err, err
    assert R.shown(out) == f"{LITE} here"
    (t0, m0, k0), (t1, m1, k1) = call.asked[:2]
    assert m0 == m1 == LITE and k1 != k0, "the same bucket, another key"
    assert t1 - started < 30.0, f"the second leg left at {t1 - started:.1f}s"
    assert len(call.asked) <= 3 and {m for _t, m, _k in call.asked} == {LITE}


def _spare(t, monkeypatch, share):
    ldg = t.ledger_store.ledger()
    monkeypatch.setattr(ldg, "spare", lambda bucket, keys: share)


def test_a_vision_call_during_a_chat_storm_leaves_the_chats_buckets_alone_while_their_day_is_short(fake, monkeypatch):
    t, clock = fake
    _spare(t, monkeypatch, 0.3)
    call = Job(LITE, "vision", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert err, "the vision job stops inside its own budget"
    assert {m for _t, m, _k in call.asked} == {LITE}, call.asked


def test_a_vision_call_may_use_a_chat_bucket_with_half_its_day_left(fake, monkeypatch):
    # 1.9.0.9 (RULES P17, the owner's order of 2026-12-07: "that behavior is removed"): a background job no longer
    # walks the chat's list; it walks its own. This test keeps H10's sharing rule where the user put the chat's models
    # in vision's own list too (tests/test_1_9_0_9_lanes.py holds the new rule itself).
    lanes = importlib.import_module(f"{R.PACKAGE}.lanes")
    lanes.forget()
    lanes.set_secondary("vision", [f"gemini/{m}" for m in sorted(CHAT)])
    t, clock = fake
    _spare(t, monkeypatch, 0.6)
    call = Job(LITE, "vision", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out).split(" ")[0] in CHAT
    assert call.asked[0][1] == LITE, "its own model first"


def test_compression_never_changes_model(fake):
    t, clock = fake
    call = Job(LITE, "compression", lambda model, n: ("503",) if n <= 2 else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert {m for _t, m, _k in call.asked} == {LITE}, call.asked
    assert not err and R.shown(out) == f"{LITE} here", err


# --- the 1.8.2.9 budget promises, on the walk (their old tests used deleted seams: tests/RETIRED_1_9_0_7.md) -----
def test_an_unpinned_title_on_a_busy_chat_model_is_made_by_a_free_sibling_within_three_requests(fake, tmp_path):
    t, clock = fake
    (tmp_path / "config.yaml").write_text(OWNER, encoding="utf-8")
    chain_mod.forget()
    call = Job("gemini-3.8-flash", "title_generation",
               lambda model, n: ("503",) if model == "gemini-3.8-flash" else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out).split(" ")[0] in CHAT - {"gemini-3.8-flash"}
    assert len(call.asked) <= 3


def test_a_title_never_waits_on_a_busy_or_resting_model(fake):
    t, clock = fake
    ldg = t.ledger_store.ledger()
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, f"gemini:{LITE}", "x", clock.now), "c", "generativelanguage.googleapis.com")
    call = Job(LITE, "title_generation", lambda model, n: ("fast", 0.0), clock)
    before = clock.now
    out, err = _stream(t, call)
    assert err and isinstance(err[0], (transport.KameAuxTimeout, transport.KameAuxStopped)), (out, err)
    assert call.asked == [] and clock.now - before < 1.0, "no request and no wait"
    for key in KEYS:
        t.engine.mark(f"gemini:{LITE}", key, False, 3600.0, "daily")
    ldg.answered(f"gemini:{LITE}", "", "", "")
    t._aux_memo.clear()
    again = Job(LITE, "title_generation", lambda model, n: ("fast", 0.0), clock)
    before = clock.now
    out, err = _stream(t, again)
    assert err and again.asked == [] and clock.now - before < 1.0, "every key resting: no request, no wait"


def test_a_stopped_job_is_answered_without_a_request_for_thirty_seconds(fake):
    t, clock = fake
    call = Job(LITE, "title_generation", lambda model, n: ("503",), clock)
    _out, err = _stream(t, call)
    assert err
    seen = len(call.asked)
    clock.sleep(1.0)
    retry = Job(LITE, "title_generation", lambda model, n: ("fast", 0.0), clock)
    _out, err = _stream(t, retry)
    assert err and isinstance(err[0], (transport.KameAuxStopped, transport.KameAuxTimeout)), err
    assert retry.asked == [], "Hermes' retry costs nothing"
    assert len(call.asked) == seen
    clock.sleep(31.0 + 120.0)
    later = Job(LITE, "title_generation", lambda model, n: ("fast", 0.0), clock)
    out, err = _stream(t, later)
    assert not err and later.asked, "after the memo the job is sent again"


def test_one_request_of_a_job_never_outlives_its_time(fake):
    t, clock = fake
    seen = []

    class Timed(Job):
        def _create(self, key):
            inner = super()._create(key)

            def create(**request):
                seen.append(request.get("timeout"))
                return inner.chat.completions.create(**request)
            return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    call = Timed(LITE, "vision", lambda model, n: ("fast", 0.0), clock)
    call.kwargs["timeout"] = 500.0
    call.kwargs["stream"] = False
    original = call.kwargs
    result = t.complete(call)
    assert result is not None
    assert seen and seen[0] <= 300.0, f"the request's own timeout is the job's time left, at most 300 s ({seen})"
    assert original["timeout"] == 500.0 and call.kwargs is original, "Hermes' own dict is untouched"
