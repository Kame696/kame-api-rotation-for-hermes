"""1.9.1.1 K4 (study C5): each calls.jsonl row also carries what the provider said the request was: prompt, cached,
thought and output tokens, and the finish reason. The 46 empty answers of 2026-12-13 and the cache gain could not be
explained for lack of them (no finish reason, no thought tokens were logged). Only the fields the provider gave."""
from __future__ import annotations

import json
from types import SimpleNamespace

from test_1_9_1_0_next_model import _pkg


def test_usage_fields_reads_an_openai_chunk_and_a_dict():
    timings = _pkg("timings")
    chunk = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop")],
                            usage=SimpleNamespace(prompt_tokens=79101, completion_tokens=12,
                                                  prompt_tokens_details=SimpleNamespace(cached_tokens=77046),
                                                  completion_tokens_details=SimpleNamespace(reasoning_tokens=55)))
    assert timings.usage_fields(chunk) == {"tokens_in": 79101, "tokens_cached": 77046, "tokens_thought": 55,
                                           "tokens_out": 12, "finish": "stop"}
    assert timings.usage_fields({"choices": [{"finish_reason": "length"}]}) == {"finish": "length"}
    assert timings.usage_fields(SimpleNamespace(choices=[], usage=None)) == {}
    assert timings.usage_fields(object()) == {}


def test_a_row_carries_the_usage_and_nothing_else_new(tmp_path, monkeypatch):
    timings = _pkg("timings")
    path = tmp_path / "calls.jsonl"
    monkeypatch.setattr(timings, "_destination", lambda: path)
    monkeypatch.setattr(timings, "_off", lambda: False)
    monkeypatch.setattr(timings, "_silenced", False)
    timings.record(identity="gemini:gemini-4-hydrogen", outcome="answered",
                   usage={"tokens_in": 10, "tokens_cached": 0, "finish": "stop", "text": "never"})
    timings.record(identity="gemini:gemini-4-hydrogen", outcome="answered")
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["tokens_in"] == 10 and rows[0]["tokens_cached"] == 0 and rows[0]["finish"] == "stop"
    assert "text" not in rows[0] and "tokens_in" not in rows[1]


def test_the_transport_meters_every_chunk():
    transport = _pkg("transport")
    p = transport._Progress()
    p.meter(SimpleNamespace(choices=[SimpleNamespace(finish_reason=None)], usage=None))
    p.meter(SimpleNamespace(choices=[], usage=SimpleNamespace(prompt_tokens=5, completion_tokens=1)))
    p.meter(SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop")], usage=None))
    assert p.usage == {"tokens_in": 5, "tokens_out": 1, "finish": "stop"}


def test_only_known_counts_reach_the_row():
    timings = _pkg("timings")
    row = {}
    timings._put_usage(row, {"tokens_in": 4, "finish": "stop", "prompt": "never", "tokens_out": None})
    assert row == {"tokens_in": 4, "finish": "stop"} and set(row) <= set(timings.USAGE_FIELDS)
    assert timings._count(True) is None and timings._count(-1) is None and timings._count(3.0) == 3
