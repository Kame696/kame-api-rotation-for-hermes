"""1.9.0.7 H8: the panel's busy ring, its window count and "Try this model now" read the decision core's ledger.

1.8.2.9 (decisions/0031 P8, ``test_1_8_2_9_snapshot_for_rings.py``) and 1.9.0.5 E3 set their busy windows through
``KameTransport._busy_until``, which H8 deletes with the transport's busy dicts; the ledger holds the model state now.
These keep the product promises: a busy model says when it may be asked again, the count of open windows is right,
and "Try this model now" drops that model's window only."""
from __future__ import annotations

import time

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import GOOGLE, decide, fresh  # noqa: F401

P38, P37 = "gemini:gemini-3.8-flash", "gemini:gemini-3.7-flash"


def _busy(t, entry):
    t.ledger_store.ledger().refused(decide.Refusal(decide.MODEL_BUSY, entry, "x"), "c", GOOGLE)


def test_a_busy_model_says_when_it_may_be_asked_again(fresh):
    _busy(fresh, P38)
    view = fresh.busy_view(P38)
    assert view["busy_kind"] == "busy"
    assert view["busy_until"] and view["busy_until"] > time.time() - 1, view
    assert view["busy_until"] <= time.time() + decide.PROBE_S[0] + 5, "the window is its next probe"
    assert fresh.busy_view(P37) == {"busy_until": None, "busy_kind": None, "probe_at": None}


def test_the_open_windows_are_counted(fresh):
    assert fresh.open_windows() == 0
    _busy(fresh, P38)
    _busy(fresh, P37)
    assert fresh.open_windows() == 2


def test_try_this_model_now_drops_that_models_window_only(fresh):
    _busy(fresh, P38)
    _busy(fresh, P37)
    assert fresh.forget_busy(P38) == 1
    assert fresh.busy_view(P38)["busy_until"] is None
    assert fresh.busy_view(P37)["busy_kind"] == "busy"
    assert fresh.ledger_store.ledger().model_state(P38)["state"] != "busy"
    assert fresh.forget_busy(P38) == 0, "nothing left to drop"
