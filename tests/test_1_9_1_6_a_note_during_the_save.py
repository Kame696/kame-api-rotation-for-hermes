"""1.9.1.6: what the walk learns while ``ledger.json`` is being saved stays learned.

A save takes a picture of the ledger, merges it with the file and loads the result back. A day refusal that landed
between the two was undone: the spent key was asked again and its refused request held the next key for 2 s
(seen on a clean install, 2026-12-23 17:12:57). The note comes from another thread here, as the walk's does."""
from __future__ import annotations

import importlib
import threading

import pytest

from tests import test_1_8_2_5_stream_race as R

store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")

E = "deepseek:good-model"
HOST = "api.deepseek.com"


def _save_while(monkeypatch, tmp_path, note):
    """One save of a ledger that sent one request, with ``note(ledger)`` arriving in the middle of it."""
    store = store_mod.LedgerStore(directory=tmp_path)
    ledger = store.ledger()
    ledger.sent(E, "fp1", "conv1", HOST, role="lead")
    real, walkers = store_mod._merge, []

    def merge(disk, mine):
        walker = threading.Thread(target=note, args=(ledger,), daemon=True)
        walkers.append(walker)
        walker.start()
        walker.join(0.3)            # it lands now, or it waits for the save to end: both are right
        return real(disk, mine)

    monkeypatch.setattr(store_mod, "_merge", merge)
    store.changed()
    store.flush()
    for walker in walkers:
        walker.join(5.0)
        assert not walker.is_alive(), "the walk was left waiting for the save"
    assert walkers, "the save never merged"
    return ledger


@pytest.mark.parametrize("kind", [decide.DAY_SPENT, decide.MINUTE_SPENT])
def test_a_refusal_during_a_save_is_kept(monkeypatch, tmp_path, kind):
    ledger = _save_while(monkeypatch, tmp_path,
                         lambda l: l.refused(decide.Refusal(kind, E, "fp1"), "conv1", HOST))
    if kind == decide.DAY_SPENT:
        assert ledger.spent("fp1", E), "a key whose day is over was forgotten by the save"
    assert ledger.copy_gap_until(HOST, "conv1", None, E, 0.0) == 0.0, "a request refused at the door holds the next key"


def test_a_lock_during_a_save_is_kept(monkeypatch, tmp_path):
    ledger = _save_while(monkeypatch, tmp_path,
                         lambda l: l.refused(decide.Refusal(decide.IDENTICAL_LOCK, E, "fp1"), "conv1", HOST))
    assert ledger.lock_until(HOST, "conv1") > 0, "the lock was forgotten: the conversation would renew it"


def test_a_request_sent_during_a_save_is_counted(monkeypatch, tmp_path):
    ledger = _save_while(monkeypatch, tmp_path, lambda l: l.sent(E, "fp1", "conv2", HOST, role="lead"))
    row = ledger.to_json()["sends"]
    assert sum(n for key, _bucket, sends in row if key == "fp1" for _at, n in sends) == 2
