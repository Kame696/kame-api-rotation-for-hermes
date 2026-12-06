"""1.9.0.7 H12 V2a: one ``calls.jsonl`` row per speech request, with its time to first audio.

The five interrupted voice turns of the owner's log could not be told apart (slow chat, or slow speech?). Each
request of ``kame-gemini`` speech now writes a row on channel ``voice`` with ``ms_to_first_audio``; a refused one
writes its outcome. No key and no text in any row.

V2b (the first sentence alone) is not built: on Hermes v0.23.5 ``stream()`` is handed one sentence by the host's own
sentence buffer (``tools/tts_streaming.py``), and ``synthesize()`` writes one file for a whole text, so splitting it
cannot start playback sooner (the build report says so)."""
from __future__ import annotations

import json
import os

from tests import test_1_8_4_0_voice as V
from tests.test_1_8_4_0_voice import host, make, model, ok, per_minute, K1, K2  # noqa: F401  (fixture by name)

timings = __import__(f"{V.PACKAGE}.timings", fromlist=["x"])


def _rows():
    path = timings._destination()
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def test_each_speech_request_writes_a_voice_row_with_its_first_audio(host, monkeypatch, tmp_path):
    timings.forget()
    endpoint = V.Gemini({K1: [per_minute()], K2: [ok()]})
    provider = make(monkeypatch, endpoint)
    provider.synthesize("Olá, tudo bem?", str(tmp_path / "a.wav"), model=model())
    rows = [r for r in _rows() if r.get("channel") == "voice"]
    assert len(rows) == len(endpoint.asked) == 2, rows
    refused, answered = rows
    assert refused["outcome"] == "rotate" and refused["ms_to_first_audio"] is None and refused["status"] == 429
    assert answered["outcome"] == "answered" and isinstance(answered["ms_to_first_audio"], int)
    assert answered["task"] == "tts"
    raw = open(timings._destination(), encoding="utf-8").read()
    assert K1 not in raw and K2 not in raw and "tudo bem" not in raw


def test_a_chat_row_reads_as_it_always_did(host):
    timings.forget()
    timings.record(identity="gemini:x", key_fingerprint="abc", attempt=1, outcome="answered", call_id="old-row")
    row = next(r for r in _rows() if r.get("call_id") == "old-row")
    assert "ms_to_first_audio" not in row and "channel" not in row
