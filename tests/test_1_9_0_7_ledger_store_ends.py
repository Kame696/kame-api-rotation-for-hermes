"""1.9.0.7: Hermes' save (``core/ledger_store.py``) keeps an ended busy state ended (the owner's "oi", 2026-12-05).

Every save merged ``ledger.json`` with the live ledger and loaded the result back; the merge kept every busy row the
file had, so a model that answered was busy again within ``SAVE_EVERY_S``, and the file kept 2026-12-01's busy rows
for good (his file of 10:15:17 on 12-05: all five models busy, hydrogen's after four answers). The same merge undid
Clear pool: the file's busy rows, slow windows and key rests came back on the next save.
See ``test_1_9_0_7_decide_busy_ends.py`` for the core's side (the end is saved, a load keeps the later fact).
Reached here: ``_merge`` and ``_rest_rows`` (after Clear pool a save drops the older file's rests), through ``flush``."""
from __future__ import annotations

import importlib
import json
import time

from tests import test_1_8_2_5_stream_race as R

store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")

H = "gemini:gemini-4-hydrogen"
M35, M36, M37, M38 = ("gemini:gemini-3.5-flash", "gemini:gemini-3.6-flash", "gemini:gemini-3.7-flash",
                      "gemini:gemini-3.8-flash")
GOOGLE = "generativelanguage.googleapis.com"
#: his rows in ledger.json (entry, busy strikes, seconds after hydrogen's last 503 of 2026-12-01 09:52)
HIS_BUSY = ((H, 158, 0.0), (M36, 133, 6.7), (M37, 105, 9.9), (M35, 112, 8.7), (M38, 100, 12.3))
AGE_S = 329539.0


def _his_file(tmp_path, **extra):
    base = time.time() - AGE_S
    doc = {"schema": decide.SCHEMA, "saved_at": time.time() - 200.0,
           "models": [[e, base - 58000.0, n, base + dt] for e, n, dt in HIS_BUSY]}
    doc.update(extra)
    (tmp_path / store_mod.FILE_NAME).write_text(json.dumps(doc), encoding="utf-8")


def _store(tmp_path):
    return store_mod.LedgerStore(directory=tmp_path)


def _saved(tmp_path):
    return json.loads((tmp_path / store_mod.FILE_NAME).read_text(encoding="utf-8"))


def test_an_answer_stays_an_answer_after_the_save(tmp_path):
    _his_file(tmp_path)
    s = _store(tmp_path)
    assert s.ledger().model_state(H)["state"] == "busy"
    s.ledger().answered(H, "fb76c5", "01e6d04a", GOOGLE)
    s.changed()
    s.flush()
    assert s.ledger().model_state(H)["state"] == "ok", "the save brought the file's busy row back"
    assert _store(tmp_path).ledger().model_state(H)["state"] == "ok", "the next Hermes start reads it busy"
    assert _store(tmp_path).ledger().model_state(M36)["state"] == "busy"   # 3.6 never answered
    row = next(r for r in _saved(tmp_path)["models"] if r[0] == H)
    assert row[2] == 0                                                         # the end is in the file


def test_an_answer_during_the_save_is_not_undone(tmp_path, monkeypatch):
    """The answer lands between the save's snapshot and its reload of the merged file."""
    _his_file(tmp_path)
    s = _store(tmp_path)
    ldg = s.ledger()
    real = store_mod._merge

    def merge_then_answer(disk, mine):
        out = real(disk, mine)
        ldg.answered(H, "fb76c5", "01e6d04a", GOOGLE)
        return out
    monkeypatch.setattr(store_mod, "_merge", merge_then_answer)
    s.changed()
    s.flush()
    assert ldg.model_state(H)["state"] == "ok"


def test_another_profiles_answer_ends_this_ones_busy_state(tmp_path):
    _his_file(tmp_path)
    a, b = _store(tmp_path), _store(tmp_path)
    assert a.ledger().model_state(H)["state"] == "busy" and b.ledger().model_state(H)["state"] == "busy"
    b.ledger().answered(H, "fb76c5", "c2", GOOGLE)
    b.changed()
    b.flush()
    a.ledger().sent(M36, "2c604b", "c1", GOOGLE)
    a.changed()
    a.flush()                                       # a merges b's end: its own older busy row goes
    assert a.ledger().model_state(H)["state"] == "ok"
    assert _store(tmp_path).ledger().model_state(H)["state"] == "ok"


def test_a_later_503_in_another_profile_is_kept(tmp_path):
    _his_file(tmp_path)
    a, b = _store(tmp_path), _store(tmp_path)
    a.ledger().answered(H, "fb76c5", "c1", GOOGLE)
    a.changed()
    a.flush()
    time.sleep(0.04)        # "later" on every clock: Python 3.11/3.12's time.time() on Windows ticks every ~16 ms
    b.ledger().refused(decide.Refusal(decide.MODEL_BUSY, H, "2c604b"), "c2", GOOGLE)
    b.changed()
    b.flush()
    a.changed()
    a.flush()
    st = a.ledger().model_state(H)
    assert st["state"] == "busy" and st["n"] == 1


def test_clear_pool_holds_after_the_save(tmp_path):
    soon = time.time() + 50.0
    _his_file(tmp_path, rests=[["fb76c5", H, soon], ["2c604b", "*", soon]],
              slow=[[H, time.time() - 30.0, 3, time.time() - 10.0, M36]])
    s = _store(tmp_path)
    ldg = s.ledger()
    now = ldg.clock()
    assert ldg.rest_until("fb76c5", H) > now and ldg.slow_state(H, now)[0]
    ldg.clear_pool()
    s.changed()
    s.flush()
    for check in (ldg, _store(tmp_path).ledger()):
        now = check.clock()
        assert all(check.model_state(e)["state"] == "ok" for e, _n, _dt in HIS_BUSY)
        assert check.rest_until("fb76c5", H) == 0.0 and check.rest_until("2c604b", M36) == 0.0
        assert check.slow_state(H, now) is None


def test_a_rest_after_clear_pool_is_kept(tmp_path):
    _his_file(tmp_path)
    s = _store(tmp_path)
    ldg = s.ledger()
    ldg.clear_pool()
    s.changed()
    s.flush()
    time.sleep(0.01)
    ldg.refused(decide.Refusal(decide.MINUTE_SPENT, M36, "aa51d2"), "c1", GOOGLE)
    s.changed()
    s.flush()
    assert _store(tmp_path).ledger().rest_until("aa51d2", M36) > 0.0
