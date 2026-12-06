"""1.9.0.7: the proof that the REQUEST is at fault (1.8.x ``_pool_agrees_it_is_the_request``) comes back in the walk.

The walk (H5) replaced the loop that called it, and the plan deleted it nowhere: with no caller, a request every key
refuses with the same unrecognised error was asked again for ever (each key rested 5 s as a dead connection, then
asked again), and a continuation every key dropped before its first byte never ended (1.6.0.0's one lap). Found by
test_1_9_0_3_surfaced_paths and test_transport_1819 (red on 1.9.0.7). The rule is unchanged: every key of the model
refused this call the same way, with a kind that may end a turn (``vocabulary.MAY_END_A_TURN``: unknown errors only);
then the core treats it as a refused request (each other model once, then the error goes back to Hermes).
"""
from __future__ import annotations

import threading

import pytest

from tests.test_1_8_2_5_stream_race import FakeCall, KEYS, Pool, fresh, transport  # noqa: F401


class Odd(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status_code = status
        self.body = {"error": {"code": status, "message": message, "status": "UNKNOWN"}}


def _drive(t, call, limit=15.0):
    box = {}

    def go():
        try:
            box["out"] = list(t.stream(call))
        except BaseException as exc:  # noqa: BLE001
            box["err"] = exc
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(limit)
    if th.is_alive():
        call.closed = True
        th.join(5.0)
        return "still asking", box
    return ("raised" if "err" in box else "answered"), box


@pytest.mark.parametrize("n", [1, 3])
def test_every_key_refusing_the_same_unknown_error_hands_it_back_after_one_lap(fresh, n, monkeypatch):
    # an unknown error reads as a dead connection; twice on one model is its busy sign (decide_dead_twice), so the
    # third key is asked on the one-model retry schedule (15 s first): shortened here, the lap is the promise
    import importlib
    from tests.test_1_8_2_5_stream_race import PACKAGE
    monkeypatch.setattr(importlib.import_module(f"{PACKAGE}.core.decide"), "ONLY_RETRY_S", (0.3, 0.3, 0.3, 0.3, 0.3))
    teapot = Odd(418, "I am a teapot")
    keys = KEYS[:n]
    pool = Pool({k: [[teapot]] * 5 for k in keys})
    call = FakeCall(pool, keys=keys)
    how, box = _drive(fresh, call)
    assert how == "raised", (how, box)
    assert "teapot" in str(box["err"])
    assert len(pool.opened) == n, pool.opened                # one lap: each key once, then the error goes back


def test_different_errors_on_different_keys_are_not_agreement(fresh):
    keys = KEYS[:2]
    pool = Pool({keys[0]: [[Odd(418, "I am a teapot")]], keys[1]: [[Odd(419, "something else")]]})
    how, box = _drive(fresh, FakeCall(pool, keys=keys), limit=4.0)
    assert how != "raised" or "teapot" not in str(box.get("err")), (how, box)
