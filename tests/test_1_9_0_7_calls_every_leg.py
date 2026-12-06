"""1.9.0.7 H9: every leg in ``calls.jsonl``. Each leg of a call writes exactly one row when it ends (its role, the entry
asked, the conversation, the bucket and how it ended), so the real spend is measured, not guessed. The rows that
existed keep their fields byte for byte; no key and no text is ever written."""
from __future__ import annotations

import importlib
import json
import os
import time

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import KEYS, OWNER, Owner, run

transport = R.transport
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
timings = importlib.import_module(f"{R.PACKAGE}.timings")
state = importlib.import_module(f"{R.PACKAGE}.state")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")

OLD_FIELDS = ["at", "identity", "key", "attempt", "outcome", "kind", "status", "ms_total", "ms_to_first_sign",
              "ms_to_first_text", "ms_waited_before", "ms_elapsed_before", "ms_pool_waited_before", "call_id",
              "chars_seen", "rest_s", "rest_source"]
NEW_FIELDS = ["role", "entry", "conv", "bucket", "leg_outcome"]


@pytest.fixture()
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(OWNER, encoding="utf-8")
    R.settings.forget()
    chain_mod.forget()
    timings.forget()
    R.hedging_mod.HEDGE_TRACKER.clear()
    t = transport.KameTransport(engine=R.carousel_mod.Carousel())
    yield t, tmp_path
    R.settings.forget()
    chain_mod.forget()


def rows():
    path = timings._destination()
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _fast_legs(monkeypatch):
    for name, value in (("COLD_LEG_S", 0.25), ("COLD_LEG_REASONING_S", 0.25), ("COLD_LATE_S", 0.25),
                        ("MIN_COPY_GAP_S", 0.2), ("MAX_COPIES_60S", 3), ("LEG_SHARE", 5.0)):
        monkeypatch.setattr(decide, name, value)


def test_a_three_leg_race_writes_three_rows_with_one_call_id(home, monkeypatch):
    t, _home = home
    _fast_legs(monkeypatch)
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.8-flash": ("silent", 10.0),
                  "gemini-3.7-flash": ("fast", 0.2)})
    out, err, stuck, _s, _ = run(t, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.7-flash here"
    mine = [r for r in rows() if r.get("call_id") == call._kame_call_id and r.get("role")]
    assert len(mine) == 3, mine
    by_entry = {r["entry"]: r for r in mine}
    assert by_entry["gemini:gemini-4-hydrogen"]["role"] == "lead"
    assert by_entry["gemini:gemini-3.8-flash"]["role"] == "leg"
    assert by_entry["gemini:gemini-3.7-flash"]["role"] == "leg"
    assert by_entry["gemini:gemini-3.7-flash"]["leg_outcome"] == "won"
    assert by_entry["gemini:gemini-4-hydrogen"]["leg_outcome"] == "lost"
    assert by_entry["gemini:gemini-3.8-flash"]["leg_outcome"] == "lost"
    conv = decide.conversation_fp(call.kwargs["messages"])[:8]
    assert {r["conv"] for r in mine} == {conv}
    assert by_entry["gemini:gemini-3.7-flash"]["bucket"] == "gemini:gemini-3.7-flash", "B0.6: its own day"


def test_a_probe_writes_its_own_row(home, monkeypatch):
    t, _home = home
    _fast_legs(monkeypatch)
    ldg = t.ledger_store.ledger()
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, "gemini:gemini-4-hydrogen", "x", ldg.clock() - 61.0),
                "c", "generativelanguage.googleapis.com")
    call = Owner({"gemini-4-hydrogen": ("silent", 10.0), "gemini-3.8-flash": ("fast", 0.6)})
    out, err, stuck, _s, _ = run(t, call)
    assert not stuck and not err, err
    # R6 (M4, restored 2026-12-04): a probe that lost is heard to its first word (here at 10 s), not cut at the win;
    # its request ends then, and so its one row is written then
    end = time.monotonic() + 15.0
    while True:
        mine = [r for r in rows() if r.get("call_id") == call._kame_call_id and r.get("role")]
        if any(r["entry"] == "gemini:gemini-4-hydrogen" for r in mine) or time.monotonic() > end:
            break
        time.sleep(0.05)
    roles = {r["entry"]: r["role"] for r in mine}
    assert roles.get("gemini:gemini-4-hydrogen") == "probe", mine
    assert roles.get("gemini:gemini-3.8-flash") == "lead"


def test_a_refused_leg_writes_its_kind_and_the_old_fields_stay_as_they_were(home):
    t, _home = home
    call = Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _ = run(t, call)
    assert not stuck and not err, err
    mine = [r for r in rows() if r.get("call_id") == call._kame_call_id]
    refused = next(r for r in mine if r.get("entry") == "gemini:gemini-4-hydrogen")
    assert refused["leg_outcome"] == decide.MODEL_BUSY and refused["outcome"] == "rotate"
    assert [k for k in refused if k not in NEW_FIELDS] == OLD_FIELDS, "the old fields, in their old order"
    timings.record(identity="gemini:x", key_fingerprint="abc", attempt=1, outcome="answered", call_id="old-row")
    old = next(r for r in rows() if r.get("call_id") == "old-row")
    assert list(old) == OLD_FIELDS, "a row written without the leg fields is the 1.9.0.6 row"


def test_no_key_and_no_text_is_written(home):
    t, _home = home
    call = Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("fast", 0.05)})
    call.kwargs["messages"][-1]["content"] = "a secret question nobody may log"
    run(t, call)
    path = timings._destination()
    raw = open(path, encoding="utf-8").read()
    assert "a secret question" not in raw and "gemini-3.8-flash here" not in raw
    for key in KEYS:
        assert key not in raw
