"""1.9.0.7 decisions/0006 in the Hermes walk: one key, a stream that says nothing, on the real transport.

decisions/0004 kept as a known cost that a one-key user whose stream says nothing before its first word gets no second
request (L8 keeps every leg on a key of its own, S1's too), so the reply waited for the dead-connection ceiling, at
least 600 s; 1.9.0.6 sent one. Now S1 sends its one stall request on the call's own key when no model is usable without
it: the next model of the list, else the same model again, at the stall point, once per call, and the first to answer
is shown. The core decides it (``test_1_9_0_7_decide_one_key``); these prove the walk sends it, since its quota-group
filter (``Walk._off_open_groups``) drops the key an open request of the same model holds. The late point is shortened
to 0.3 s; on a reused key it is the stall point itself (decisions/0007, REUSE_STALL_X); the 2 s copy gap is the real
one.
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
from types import SimpleNamespace

from tests import test_1_8_2_5_stream_race as R
from tests import test_1_9_0_7_walk_stream as WS
from tests.test_1_9_0_7_walk_stall import LATE, _run, _sent_at, _short_late
from tests.test_1_9_0_7_walk_stream import KEYS, Owner

decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
fresh = WS.fresh

H, M38 = "gemini-4-hydrogen", "gemini-3.8-flash"
ALONE = "model:\n  provider: gemini\n  default: gemini-4-hydrogen\n"


class OneKey(Owner):
    """The owner's call on one key. ``turns[model]``: one script item per request of that model, in order."""

    def __init__(self, turns):
        super().__init__({})
        self._keys = KEYS[:1]
        self.turns = {model: list(items) for model, items in turns.items()}

    def _create(self, key):
        inner = super()._create(key)

        def create(**request):
            model = request.get("model")
            with self.lock:
                queue = self.turns.get(model)
                if queue:
                    self.script[model] = queue.pop(0)
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _alone():
    """No fallback list: the owner's model and nothing else."""
    (Path(os.environ["HERMES_HOME"]) / "config.yaml").write_text(ALONE, encoding="utf-8")
    R.settings.forget()
    WS.chain_mod.forget()


def _sent(call):
    return [(model, key) for _t, model, key in call.asked]


def test_one_key_and_one_model_asks_it_again_on_that_key_at_the_stall_point(fresh, monkeypatch):
    _short_late(monkeypatch)
    _alone()
    call = OneKey({H: [("silent", 30.0), ("fast", 0.1)]})
    out, err, stuck, _started, th = _run(fresh, call, limit=10.0)
    try:
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-4-hydrogen here", "the second request answered; the first is still silent"
        assert _sent(call) == [(H, KEYS[0]), (H, KEYS[0])], call.asked
        gap = call.asked[1][0] - call.asked[0][0]
        # the same model again: its copy gap (2 s) ends after the stall point (0.3 s here) and sets the time
        assert gap >= max(decide.REUSE_STALL_X * LATE, decide.MIN_COPY_GAP_S) - 0.05, gap
    finally:
        call.closed = True
        th.join(5.0)


def test_one_key_and_a_list_asks_the_next_model_on_that_key_at_the_stall_point(fresh, monkeypatch):
    _short_late(monkeypatch)
    call = OneKey({H: [("silent", 30.0)], M38: [("fast", 0.1)]})
    out, err, stuck, started, th = _run(fresh, call, limit=10.0)
    try:
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-3.8-flash here"
        assert _sent(call) == [(H, KEYS[0]), (M38, KEYS[0])], call.asked
        t = _sent_at(call, started)
        assert decide.REUSE_STALL_X * LATE - 0.05 <= t[M38] - t[H] < decide.STALL_LATE_X * LATE, t
    finally:
        call.closed = True
        th.join(5.0)


def test_one_key_sends_one_stall_request_per_call(fresh, monkeypatch):
    _short_late(monkeypatch)
    _alone()
    call = OneKey({H: [("silent", 30.0), ("silent", 30.0), ("fast", 0.1)]})
    out, err, stuck, _started, th = _run(fresh, call, limit=5.0)
    try:
        assert stuck and not err and R.shown(out) == "", (err, R.shown(out))
        assert _sent(call) == [(H, KEYS[0]), (H, KEYS[0])], call.asked     # the third waits for a hung one to end
    finally:
        call.closed = True
        th.join(5.0)
