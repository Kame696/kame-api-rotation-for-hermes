"""1.9.0.9: two defects of his real use on 2026-12-08 (owner points 101, 102), shaped on his own records.

1. Lane name (new 1.9.0.9 code). His title, vision, compression and voice_chat jobs are pinned to
   ``gemini-3.5-flash-lite`` in Hermes' config; KAME names the call ``gemini:gemini-3.5-flash-lite:global``. The lane
   check compared the two strings and stopped every such job before sending (4 of 4 titles that morning; 1.9.0.8
   answered 11 of 11 in about 1 s).
2. Stale ranking (since 1.9.0.7). His model-health.json still held 3.8's and 3.7's failures of the 12-06 storm
   (7-day memory), so they ranked sick and were never asked again while "13 of 13 ready". The ranking now reads the
   outcomes of the last ``RATE_FRESH_S`` only; an older record leaves the model cold, in the user's list order.
"""
from __future__ import annotations

import importlib

import pytest

from tests import test_1_8_2_5_stream_race as R

lanes = importlib.import_module(f"{R.PACKAGE}.lanes")
fallback_chain = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
mh = importlib.import_module(f"{R.PACKAGE}.core.model_health")
ledger_store = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")

PIN = "gemini-3.5-flash-lite"                          # auxiliary.<task>.model in his config.yaml
HIS_ID = "gemini:gemini-3.5-flash-lite:global"         # the identity in his calls.jsonl rows of that job
NOW = 1_800_000_000.0


@pytest.fixture
def pinned(monkeypatch):
    monkeypatch.setattr(fallback_chain, "auxiliary_model", lambda task, home=None: PIN)
    monkeypatch.setattr(lanes, "secondary_list", lambda task: [])


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("KAME_NO_REMEMBERED_TROUBLE", raising=False)


def test_his_pinned_title_job_is_in_its_own_lane(pinned):
    assert lanes.in_lane("title_generation", HIS_ID)


def test_another_model_is_still_outside_the_lane(pinned):
    assert not lanes.in_lane("title_generation", "gemini:gemini-4-hydrogen:global")
    assert not lanes.in_lane("title_generation", "gemini:gemini-3.5-flash:global")


@pytest.mark.parametrize("ident, pin, same", [
    (HIS_ID, PIN, True),
    ("gemini:gemini-3.5-flash-lite", PIN, True),
    (HIS_ID, "gemini", True),                            # a provider written for the task (its default model)
    (HIS_ID, "gemini:gemini-3.5-flash-lite", True),
    ("gemini:gemini-3.5-flash:global", PIN, False),
    ("ollama:llama3:8b", "llama3", False),               # a model's own colon tag is another model
    ("ollama:llama3:8b", "llama3:8b", True),             # ... and a pin that writes the tag names it (1.9.0.8 did)
])
def test_a_pin_names_the_model_whatever_suffix_kame_adds(ident, pin, same):
    assert lanes.is_pin(ident, pin) is same


def _health(tmp_path):
    return mh.ModelHealth(directory=tmp_path, calls_path=tmp_path / "absent-calls.jsonl")


def test_the_ranking_rate_forgets_a_storm_after_the_fresh_window(tmp_path):
    h = _health(tmp_path)
    storm = NOW - 40 * 3600                              # 3.8's 503s of 12-06, read on 12-08
    for n in range(8):
        h.note("gemini:gemini-3.8-flash:global", False, call_id=f"s{n}", now=storm + n)
    assert h.summary("gemini:gemini-3.8-flash:global", now=NOW) == (8, 8)          # risky still reads its 7 days
    assert h.summary("gemini:gemini-3.8-flash:global", now=NOW, max_age_s=decide.RATE_FRESH_S) == (0, 0)


def test_recent_outcomes_still_count(tmp_path):
    h = _health(tmp_path)
    for n in range(6):
        h.note("gemini:gemini-3.6-flash:global", n != 0, call_id=f"r{n}", now=NOW - 600 + n)
    assert h.summary("gemini:gemini-3.6-flash:global", now=NOW, max_age_s=decide.RATE_FRESH_S) == (1, 6)


def test_the_core_reads_the_fresh_rate(monkeypatch):
    seen = {}

    class Health:
        def summary(self, identity, now=None, max_age_s=None):
            seen["max_age_s"] = max_age_s
            return (1, 6)

    stats = ledger_store.HealthStats(health=Health())
    assert stats.answer_rate("gemini:gemini-3.6-flash") == (5, 6)
    assert seen["max_age_s"] == decide.RATE_FRESH_S


def test_a_tool_call_cut_halfway_writes_its_row(monkeypatch):
    """His 08:47:27 call: hydrogen's stream stopped inside a tool call, the next key answered; the cut attempt left no
    calls.jsonl row, so reply_times read its 51 s as time with no request open."""
    from tests import test_transport_1819 as T

    rows = []
    monkeypatch.setattr(T.transport.timings, "record", lambda **row: rows.append(row))
    script = T.Script({
        T.KEYS[0]: [[T.tool("search", '{"q": "par'), ConnectionError("stream reset")]],
        T.KEYS[1]: [[T.tool("search", '{"q": "paris"}'), T.finish("tool_calls")]],
    })
    t = T._transport(T.Clock())
    list(t.stream(T.FakeCall(script)))
    assert t.tool_call_retries == 1
    cut = [r for r in rows if r.get("kind") == "tool_call_cut"]
    assert len(cut) == 1 and cut[0]["attempt"] == 1, rows
