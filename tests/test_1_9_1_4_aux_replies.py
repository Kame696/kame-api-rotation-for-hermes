"""1.9.1.4 (owner, 2026-12-17): "when the mini menu switches from main to utility, Last replies should show the
utility (secondary) model". Hermes calls that switch Auxiliary: its rows are the background jobs. The backend keeps the
jobs' own last answers apart (``aux_replies``); the conversation's rows, the reply line, the lifetime and the speed
ledger stay the chat's only. The menu's cases are in ``ui_mini_menu_1914.mjs``."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import test_1_9_0_7_aux_buckets as B

R = B.R
transport = B.transport


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_mini_menu_1914():
    script = Path(__file__).with_name("ui_mini_menu_1914.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def _progress(first=None):
    return SimpleNamespace(first_text_at=first, first_sign_at=None)


def _call(identity, channel="secondary", task="title_generation", started=None):
    return SimpleNamespace(identity=identity, channel=channel, task=task,
                           _kame_started=time.monotonic() - 2.0 if started is None else started)


def test_a_background_answer_is_a_row_of_its_own_and_not_the_chats(real):
    t = real
    lifetime_before = dict(transport.LIFETIME.snapshot()) if hasattr(transport.LIFETIME, "snapshot") else None
    t._after_answer(_call("gemini:gemini-3.5-flash-lite"), "gemini:gemini-3.5-flash-lite", _progress())
    assert list(t.replies) == []
    assert len(t.aux_replies) == 1
    row = t.aux_replies[0]
    assert row["model"] == "gemini-3.5-flash-lite" and row["task"] == "title_generation" and row["for"] == ""
    assert 1.5 < row["total_s"] < 10
    if lifetime_before is not None:
        assert dict(transport.LIFETIME.snapshot()) == lifetime_before


def test_a_background_answer_by_another_model_says_which_it_stood_in_for(real):
    t = real
    call = _call("gemini:gemini-3.5-flash-lite")
    call._kame_answered_by = "gemini:gemini-3.5-flash"
    t._after_answer(call, "gemini:gemini-3.5-flash-lite", _progress())
    assert t.aux_replies[-1]["model"] == "gemini-3.5-flash" and t.aux_replies[-1]["for"] == "gemini-3.5-flash-lite"


def test_a_background_failure_is_one_row_per_job_and_model_within_the_window(real):
    t = real
    err = R.Refusal(503, "The model is overloaded. Please try again later.")
    call = _call("gemini:gemini-3.5-flash-lite", task="compression")
    t._note_failed(call, err)
    t._note_failed(call, err)
    assert list(t.replies) == []
    assert len(t.aux_replies) == 1
    row = t.aux_replies[0]
    assert row["failed"] and row["reason"] == "the provider answered 503" and row["task"] == "compression"
    t._note_failed(_call("gemini:gemini-3.5-flash-lite", task="title_generation"), err)
    assert len(t.aux_replies) == 2


def test_the_chats_rows_are_as_before(real):
    t = real
    t._after_answer(_call("gemini:gemini-4-hydrogen", channel="main", task="chat"), "gemini:gemini-4-hydrogen",
                    _progress())
    assert len(t.replies) == 1 and list(t.aux_replies) == []


def test_the_snapshot_carries_them_newest_first():
    state = __import__(f"{R.PACKAGE}.state", fromlist=["x"])
    binding = SimpleNamespace(replies=[], aux_replies=[{"at": 1, "model": "a"}, {"at": 2, "model": "b"}])
    assert [r["model"] for r in state._reply_rows(binding, "aux_replies")] == ["b", "a"]
    assert state._reply_rows(SimpleNamespace(), "aux_replies") == []


real = B.real
