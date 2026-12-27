"""1.9.1.6, section 4: what KAME costs his PC when nobody talks (research/1.9.1.6/PLAN.md).

With no reply running it wrote ``state.json`` (178 KB) every 5 s, about 3 GB a day, and ``ledger.json`` kept 171 conversation
locks since 11-30 (203 of its 211 KB) though a lock is void after 120 s: each save took the dead ones back from the file.
"""
from __future__ import annotations

import importlib
import time

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_8_2_9_publish_off_the_call import clean  # noqa: F401  (fixture used by name)

pkg = importlib.import_module(R.PACKAGE)
state = importlib.import_module(f"{R.PACKAGE}.state")
store = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
NOW = 1_797_800_000.0


def doc(locks, at=NOW):
    return {"schema": decide.SCHEMA, "saved_at": at, "cleared": 0.0, "locks": locks}


def lock(conv, last, refused=None):
    return ["google", conv, refused, last, [[last, "gemini:h", "key:1"]]]


# --------------------------------------------------------------------------------------------------- the ledger's file
def test_a_save_does_not_take_a_void_lock_back_from_the_file():
    old, live = NOW - decide.LOCK_MEMORY_S - 1, NOW - 10
    disk = doc([lock("dead", old), lock("dead-refused", old - 500, refused=old), lock("theirs", live),
                lock("held", old, refused=live), ["google", "broken", None, "x", []]], at=live)
    merged = store._merge(disk, doc([lock("mine", NOW)]))
    assert sorted(row[1] for row in merged["locks"]) == ["held", "mine", "theirs"]


# --------------------------------------------------------------------------------------------------- at rest
@pytest.fixture
def beats(clean, monkeypatch):  # noqa: F811
    """The real heartbeat with its times shortened 100 times, and each snapshot it writes counted."""
    written = []
    monkeypatch.setattr(pkg, "_CONTROL_TICK_S", 0.01)
    monkeypatch.setattr(pkg, "_SNAPSHOT_TICK_S", 0.05)
    monkeypatch.setattr(pkg, "_REST_WRITE_S", 0.45)
    monkeypatch.setattr(state, "publish", lambda *a, **k: written.append(time.monotonic()) or True)
    look = {"pools": [{"identity": "gemini:h", "healthy": 14}], "next": "gemini:h"}
    monkeypatch.setattr(state, "_pool_rows", lambda: look["pools"])
    monkeypatch.setattr(state, "_next_model", lambda binding=None: look["next"])
    monkeypatch.setattr(state, "_shown", None)
    pkg._start_state_heartbeat()
    time.sleep(0.2)
    written.clear()
    return written, look


def test_at_rest_it_writes_nine_times_less(beats):
    written, _look = beats
    time.sleep(1.0)
    assert 1 <= len(written) <= 4, "about one in 0.45 s; one in 0.05 s were 20"


@pytest.mark.parametrize("name, value", [("pools", [{"identity": "gemini:h", "healthy": 13}]), ("next", "gemini:m")])
def test_what_the_panel_shows_is_written_as_soon_as_it_changes(beats, name, value):
    written, look = beats
    look[name] = value
    time.sleep(0.2)
    assert written, "a key came back, or another model leads: the panel says so at the old pace"


def test_a_file_the_user_edited_is_seen(beats, clean):  # noqa: F811
    written, _look = beats
    (clean / "config.yaml").write_text("model: {default: x}\n", encoding="utf-8")
    time.sleep(0.2)
    assert written


def test_a_running_reply_keeps_the_old_pace(beats):
    written, _look = beats
    state.request_publish(None, activity={"kind": "calling"})
    # six at the old pace (one in 0.05 s) take 0.3 s, at rest (one in 0.45 s) 2.7 s: a slow machine (GitHub's Macs wrote
    # 4 or 5 in 0.6 s) is told from a resting heartbeat by the time six take, not by a count in a fixed time
    end = time.monotonic() + 2.0
    while len(written) < 6 and time.monotonic() < end:
        time.sleep(0.02)
    assert len(written) >= 6
    state.request_publish(None, activity={"kind": "ended", "reason": "x"})
    time.sleep(0.3)
    written.clear()
    time.sleep(0.6)
    assert len(written) <= 3, "a reply that ended is rest again"


def test_a_settled_hermes_is_never_shown_as_stopped():
    """Every reader's limit is above the longest silence of a live process."""
    import re

    panel = (R.ROOT / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")
    limit = float(re.search(r"const STALE_AFTER_S = (\d+)", panel).group(1))
    assert "readAge > STALE_AFTER_S" in panel and not re.search(r"readAge > \d", panel)
    assert 1.5 * pkg._REST_WRITE_S < limit < state._PROCESS_STALE_S
