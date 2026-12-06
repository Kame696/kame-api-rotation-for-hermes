"""1.9.0.7 H2: the ledger's wiring (``core/ledger_store.py``): one process-wide ``decide.Ledger`` loaded from and saved
to ``ledger.json`` beside ``model-health.json``, and a ``Stats`` adapter over ``model_health`` (PLAN_1.9.0.7.md 1.2,
2.1 H2)."""
from __future__ import annotations

import importlib
import json
import threading
import time

from tests import test_1_8_2_5_stream_race as R

store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
model_health = importlib.import_module(f"{R.PACKAGE}.core.model_health")

H = "gemini:gemini-4-hydrogen"
M35 = "gemini:gemini-3.5-flash"
M36 = "gemini:gemini-3.6-flash"
GOOGLE = "generativelanguage.googleapis.com"


def _store(tmp_path, **kw):
    return store_mod.LedgerStore(directory=tmp_path, **kw)


def test_a_round_trip_keeps_the_quota_the_buckets_the_busy_models_and_the_lock(tmp_path):
    s = _store(tmp_path)
    ldg = s.ledger()
    ldg.sent(M35, "fp1", "conv1", GOOGLE, role="lead")
    ldg.refused(decide.Refusal(decide.DAY_SPENT, M35, "fp1", bucket="gemini-3.5-flash"), "conv1", GOOGLE)
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, H, "fp2"), "conv1", GOOGLE)
    ldg.refused(decide.Refusal(decide.IDENTICAL_LOCK, M36, "fp3"), "conv1", GOOGLE)
    s.changed()
    s.flush()
    assert (tmp_path / store_mod.FILE_NAME).exists()
    again = _store(tmp_path).ledger()
    assert again.bucket_of(M35) == M35            # B0.6: each model is its own bucket
    assert again.spent("fp1", M35) and not again.spent("fp1", M36)
    assert again.model_state(H)["state"] == "busy"
    assert again.lock_until(GOOGLE, "conv1") > 0


def test_a_corrupt_file_reads_as_empty(tmp_path):
    (tmp_path / store_mod.FILE_NAME).write_text("{not json", encoding="utf-8")
    ldg = _store(tmp_path).ledger()
    assert ldg.model_state(H)["state"] == "ok"
    assert ldg.bucket_of(M35) == M35            # B0.6: each model is its own bucket, nothing learned
    (tmp_path / store_mod.FILE_NAME).write_text(json.dumps({"schema": 99, "models": [[H, 0, 1, 0]]}),
                                                encoding="utf-8")
    assert _store(tmp_path).ledger().model_state(H)["state"] == "ok"


def test_two_profiles_share_the_file(tmp_path):
    a, b = _store(tmp_path), _store(tmp_path)
    a.ledger().refused(decide.Refusal(decide.MODEL_BUSY, H, "fp"), "c", GOOGLE)
    a.changed()
    a.flush()
    b.ledger().sent(M36, "fp9", "c2", GOOGLE)
    b.ledger().refused(decide.Refusal(decide.DAY_SPENT, M36, "fp9", bucket="gemini-3.6-flash"), "c2", GOOGLE)
    b.changed()
    b.flush()                       # b merges what a wrote; neither loses the other's facts
    c = _store(tmp_path).ledger()
    assert c.model_state(H)["state"] == "busy"
    assert c.spent("fp9", M36)
    a.flush()
    a.changed()
    a.flush()
    assert _store(tmp_path).ledger().spent("fp9", M36), "a later write of a keeps b's day"


def test_a_write_never_runs_on_the_requests_thread(tmp_path, monkeypatch):
    s = _store(tmp_path)
    writers = []
    real = s._put

    def spy(path, document):
        writers.append(threading.current_thread())
        return real(path, document)
    monkeypatch.setattr(s, "_put", spy)
    me = threading.current_thread()
    s.ledger().refused(decide.Refusal(decide.MODEL_BUSY, H, "fp"), "c", GOOGLE)
    s.changed()
    assert not writers, "changed() only schedules"
    deadline = time.monotonic() + 5.0
    while not writers and time.monotonic() < deadline:
        time.sleep(0.05)
    assert writers and all(t is not me for t in writers)


def test_the_stats_adapter_reads_model_health(tmp_path, monkeypatch):
    monkeypatch.delenv(model_health.ENV_OFF, raising=False)     # the suite turns remembered trouble off
    health = model_health.ModelHealth(directory=tmp_path)
    # events are kept per millisecond; Python 3.11/3.12's time.time() on Windows ticks every ~16 ms, so 2 ms apart
    # merged events (CI 47709350096: (2, 2)). 20 ms apart they are distinct on every platform.
    for ok in (1, 1, 0, 1, 0, 1):
        health.note(M36, bool(ok), call_id=f"c{time.monotonic_ns()}")
        time.sleep(0.02)
    for seconds in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0):
        health.note_first_word(M36, False, seconds)
        time.sleep(0.02)
    stats = store_mod.HealthStats(health)
    answered, tried = stats.answer_rate(M36)
    assert (answered, tried) == (4, 6)
    assert stats.first_word_q(M36, 0.5) == 6.0
    assert stats.first_word_q(M36, 0.95) == 10.0
    assert stats.answer_rate("gemini:never-seen") == (0, 0)
    assert stats.first_word_q("gemini:never-seen", 0.5) is None
    # a thinking model's first words are read from its own class; an identity map reaches a suffixed pool
    for seconds in (20.0, 21.0, 22.0, 23.0, 24.0):
        health.note_first_word(H + ":us-central1", True, seconds)
        time.sleep(0.02)
    stats2 = store_mod.HealthStats(health, identity_of={H: H + ":us-central1"}.get, reasoning_of={H: True}.get)
    assert stats2.first_word_q(H, 0.5) == 22.0


def test_the_adapter_never_raises():
    class Broken:
        def summary(self, *a, **k):
            raise RuntimeError("x")

        def first_words(self, *a, **k):
            raise RuntimeError("x")
    stats = store_mod.HealthStats(Broken())
    assert stats.answer_rate(H) == (0, 0)
    assert stats.first_word_q(H, 0.5) is None
