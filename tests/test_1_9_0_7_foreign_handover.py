"""1.9.0.7 H7: a hand-over goes only to an entry KAME cannot serve.

The list is walked inside KAME's call: an all-Gemini list never hands a reply to Hermes, whatever the storm. With an
entry only Hermes can serve (an OAuth provider), a reply goes there only after every entry KAME serves is blocked for
the next 60 s, never after text, and at most the configured limit minus one times between two answers. Fake time:
the transport's clock moves only when it waits."""
from __future__ import annotations

import importlib
import os
import threading
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R

#: Half an hour of storm is walked tick by tick: 3 to 5 minutes a test on GitHub's Windows, against its 5 for every test
#: (2026-12-30: cut at 300 s; the same storm took the same reads, requests and seconds in the build before).
pytestmark = pytest.mark.timeout(1200)

transport = R.transport
settings = R.settings
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
switch_budget = importlib.import_module(f"{R.PACKAGE}.core.switch_budget")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")

ALL_GEMINI = """\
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
WITH_OAUTH = ALL_GEMINI + """\
  - provider: codex-oauth
    model: gpt-9
"""
KEYS = [f"AIzaSyHAND{i:02d}" + "0" * 28 for i in range(4)]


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


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    c = Clock()
    fake_time = SimpleNamespace(time=c.time, monotonic=c.monotonic, time_ns=c.time_ns, sleep=c.sleep,
                                strftime=__import__("time").strftime, localtime=__import__("time").localtime,
                                gmtime=__import__("time").gmtime, perf_counter=__import__("time").perf_counter)
    monkeypatch.setattr(R.carousel_mod, "time", fake_time)
    monkeypatch.setattr(transport, "time", fake_time)
    settings.forget()
    chain_mod.forget()
    switch_budget.reset_all()
    t = transport.KameTransport(engine=R.carousel_mod.Carousel())
    yield t, c, tmp_path
    settings.forget()
    chain_mod.forget()
    switch_budget.reset_all()


class Storm(transport.Call):
    """Every Gemini model answers 503 until ``calm_at`` (fake time); then hydrogen answers."""

    def __init__(self, clock, calm_at, *, text_first=False):
        self.clock, self.calm_at = clock, calm_at
        self._keys = list(KEYS)
        self.kwargs = {"model": "gemini-4-hydrogen", "messages": [{"role": "user", "content": "oi"}], "stream": True}
        self.provider = "gemini"
        self.identity = "gemini:gemini-4-hydrogen"
        self.asked = []
        self.closed = False

    def keys(self):
        return list(self._keys)

    def entry_id(self, key):
        return ""

    def cancelled(self):
        return self.closed

    def entry_servable(self, entry):
        return False          # the OAuth entry: Hermes alone serves it

    def client_for(self, key, attempt):
        def create(**request):
            self.asked.append((self.clock.now, request.get("model")))
            if self.clock.now < self.calm_at:
                raise R.Refusal(503, "The model is overloaded. Please try again later.")
            return R.FakeStream([R.chunk("calm "), R.chunk("again", finish="stop")])
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _stream(t, call):
    out, err = [], []
    try:
        for item in t.stream(call):
            out.append(item)
    except BaseException as exc:  # noqa: BLE001
        err.append(exc)
    return out, err


def test_an_all_gemini_list_of_five_never_hands_over_in_a_30_minute_storm(fake):
    t, clock, home = fake
    (home / "config.yaml").write_text(ALL_GEMINI, encoding="utf-8")
    chain_mod.forget()
    call = Storm(clock, calm_at=clock.now + 1800.0)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out) == "calm again"
    assert t.handed_over == 0, "no KamePoolResting: every entry is KAME's own"
    assert clock.now - (call.asked[0][0]) >= 1800.0 - 1.0


def test_with_an_oauth_entry_a_hand_over_comes_only_after_60_s_blocked_and_at_most_twice(fake):
    t, clock, home = fake
    (home / "config.yaml").write_text(WITH_OAUTH, encoding="utf-8")
    chain_mod.forget()
    raised = []
    started = clock.now
    for _attempt in range(4):
        call = Storm(clock, calm_at=clock.now + 1800.0)
        out, err = _stream(t, call)
        if err and isinstance(err[0], transport.KamePoolResting):
            raised.append(clock.now)
            continue
        assert not err, err
        break
    assert len(raised) == switch_budget.allowed() == 2, raised
    first_handover = raised[0]
    assert first_handover - started >= 1.0, "never at once: only once every servable entry is blocked"
    # the third ask of the same answer found the budget spent and stayed in KAME until the storm ended
    assert R.shown(out) == "calm again"


def test_no_hand_over_after_text(fake, monkeypatch):
    t, clock, home = fake
    (home / "config.yaml").write_text(WITH_OAUTH, encoding="utf-8")
    chain_mod.forget()
    call = Storm(clock, calm_at=clock.now)
    walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")
    w = walk_mod.Walk(t, call, stream=True, identity=call.identity, keys=list(KEYS))
    check = t._foreign_hand_over_check(call, w)

    def all_busy():
        for e in w.order:
            if w.entries[e].servable:
                w.ledger.refused(decide.Refusal(decide.MODEL_BUSY, e, "x", clock.now), w.cs.conv,
                                 w.entries[e].domain)
    all_busy()
    w.cs.seen = True
    assert check() is None, "text on the screen: the model never changes"
    w.cs.seen = False
    # 2026-12-03: busy models are retried within RETRY_CAP_S, so a busy list is blocked only once it has been so for
    # FOREIGN_HANDOVER_S (a retry due exactly at the cap is the retry schedule, not a long block)
    assert check() is None, "every model busy this instant: their retries come first"
    clock.now += transport.FOREIGN_HANDOVER_S
    all_busy()                                           # the retries were refused too: still blocked, 60 s on
    w.cs.seen = True
    assert check() is None, "text on the screen: the model never changes, however long the block"
    w.cs.seen = False
    assert isinstance(check(), transport.KamePoolResting), "blocked 60 s without text: hands over"


def test_the_budget_never_resets_while_in_use(fake):
    t, clock, home = fake
    switch_budget.note_switch("")
    switch_budget.note_switch("")
    assert not switch_budget.may_hand_over("")
    clock.sleep(60.0)
    switch_budget.turn_started("")            # a new turn while a walk is using the shared key
    assert not switch_budget.may_hand_over(""), "in use (asked in the last 120 s): not reset"
    switch_budget._COUNTS[""][1] -= switch_budget.SHARED_IDLE_S + 1.0
    switch_budget.turn_started("")
    assert switch_budget.may_hand_over(""), "idle 120 s: reset"
