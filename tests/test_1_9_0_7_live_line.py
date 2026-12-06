"""1.9.0.7 H13: the live line names the model answering and why it moved.

The ``live_1907`` rows of ``fixtures/live_words_1831.json`` (byte-identical in both ports): overloaded, locked (the
identical-payload hold), out of today's quota, a model asked beside the lead, and the slower main (R1a). Python
(``state.live_line``) and the page (``ui_live_1907.mjs``) say the same words; the walk publishes each state where it
happens. A leg that loses is not an error: no "did not answer in time"."""
from __future__ import annotations

import importlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import Owner, fresh, run  # noqa: F401  (fixture by name)

transport = R.transport
state = importlib.import_module(f"{R.PACKAGE}.state")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
HERE = Path(__file__).resolve().parent
ROWS = json.loads((HERE / "fixtures" / "live_words_1831.json").read_text(encoding="utf-8"))["live_1907"]


@pytest.mark.parametrize("row", ROWS, ids=[r["kind"] for r in ROWS])
def test_every_row_renders_to_its_words_in_python(row):
    assert state.live_line(row["activity"]) == row["line"]


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_page_says_the_same_words():
    done = subprocess.run(["node", str(HERE / "ui_live_1907.mjs")], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture()
def published(monkeypatch):
    seen = []
    real = transport._publish

    def spy(binding, activity=None):
        if activity:
            seen.append(dict(activity))
        return real(binding, activity)
    monkeypatch.setattr(transport, "_publish", spy)
    return seen


def _kinds(seen):
    return [a.get("kind") for a in seen]


def test_an_overloaded_main_names_the_model_answering(fresh, published):
    call = Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    row = next(a for a in published if a.get("kind") == "overloaded")
    assert row["main"] == "gemini-4-hydrogen" and row["model"] == "gemini-3.8-flash"
    assert state.live_line(row) == "gemini-4-hydrogen is overloaded - gemini-3.8-flash is answering"


def test_a_main_out_of_its_day_names_the_next(fresh, published):
    call = Owner({"gemini-4-hydrogen": ("daily", "gemini-4-hydrogen"), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    row = next((a for a in published if a.get("kind") == "out_of_day"), None)
    assert row is not None, _kinds(published)
    assert row["model"] == "gemini-4-hydrogen" and row["next"] == "gemini-3.8-flash"
    assert state.live_line(row) == "gemini-4-hydrogen is out of today's quota - gemini-3.8-flash is answering"


def test_a_list_model_out_of_its_day_names_the_next(fresh, published):
    """D1 (decisions/0003): the main overloaded, the reply moved to 3.8, spent for the day; 3.7 is asked beside."""
    call = Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("daily", "gemini-3.8-flash"),
                  "gemini-3.7-flash": ("fast", 0.05)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.7-flash here"
    row = next((a for a in published if a.get("kind") == "out_of_day"), None)
    assert row is not None, _kinds(published)
    assert row["model"] == "gemini-3.8-flash" and row["next"] == "gemini-3.7-flash"


def test_a_model_asked_beside_the_lead_is_said_so(fresh, published, monkeypatch):
    for name, value in (("COLD_LEG_S", 0.25), ("COLD_LEG_REASONING_S", 0.25), ("COLD_LATE_S", 0.25),
                        ("MIN_COPY_GAP_S", 0.2), ("MAX_COPIES_60S", 3), ("LEG_SHARE", 5.0)):
        monkeypatch.setattr(decide, name, value)
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.8-flash": ("fast", 0.2)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    row = next(a for a in published if a.get("kind") == "beside")
    assert row["model"] == "gemini-3.8-flash" and row["main"] == "gemini-4-hydrogen"
    assert state.live_line(row) == "asking gemini-3.8-flash beside gemini-4-hydrogen"


def test_a_slower_main_yields_and_the_line_says_why(fresh, published):
    ldg = fresh.ledger_store.ledger()
    ldg.slow("gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash")
    call = Owner({"gemini-4-hydrogen": ("fast", 0.3), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    first = published[0]
    assert first["kind"] == "slower" and first["main"] == "gemini-4-hydrogen" and first["model"] == "gemini-3.8-flash"
    assert state.live_line(first) == ("gemini-4-hydrogen is slower than gemini-3.8-flash right now - "
                                      "gemini-3.8-flash is answering")


def test_the_identical_payload_hold_is_said_with_its_time(fresh, published):
    ldg = fresh.ledger_store.ledger()
    for e in ("gemini:gemini-4-hydrogen",):
        ldg.refused(decide.Refusal(decide.IDENTICAL_LOCK, e, "x", ldg.clock()), decide.conversation_fp(
            Owner({}).kwargs["messages"]), "generativelanguage.googleapis.com")
    call = Owner({"gemini-4-hydrogen": ("fast", 0.05)})
    out, err, stuck, _s, _t = run(fresh, call, limit=3.0)
    call.closed = True
    row = next((a for a in published if a.get("kind") == "locked"), None)
    assert row is not None, _kinds(published)
    assert 0 < row["eta_s"] <= decide.LOCK_HOLD_S
    assert state.live_line(row).startswith("waiting: Google is refusing repeated copies of this conversation - "
                                           "asking again in ")


def test_no_line_calls_a_losing_leg_late(fresh, published, monkeypatch):
    for name, value in (("COLD_LEG_S", 0.25), ("COLD_LEG_REASONING_S", 0.25), ("COLD_LATE_S", 0.25),
                        ("MIN_COPY_GAP_S", 0.2), ("MAX_COPIES_60S", 3), ("LEG_SHARE", 5.0)):
        monkeypatch.setattr(decide, name, value)
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.8-flash": ("fast", 0.2)})
    run(fresh, call)
    assert not any("did not answer in time" in state.live_line(a) for a in published)
