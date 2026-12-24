"""1.9.1.6 (seen in the owner's Hermes, 2026-12-23 09:39): after a restart the page counts the keys as the rotation does.

The marks of `pool-health.json` outlive the process and `select`/`healthy_count` obey them, but the page, `/kame-quota`
and the line the agent reads counted the new process's memory alone: 14 of 14 keys ready with one out for the day.
"""
from __future__ import annotations

import importlib

import pytest

from tests.test_v1_8_0_0_shared_health import PACKAGE, Carousel, HOUR, IDENTITY, NOW, _store, carousel_mod, fingerprint

KEYS = ["sk-one", "sk-two", "sk-three"]


@pytest.fixture()
def restarted(tmp_path):
    """The process that learned, and a new one that has only picked a key since."""
    path = tmp_path / "pool-health.json"
    old, new = (Carousel(shared_health_store=_store(path)) for _ in range(2))
    old.select(IDENTITY, KEYS, now=NOW)
    return old, new


def said(engine, now):
    row = engine.snapshot(now)[IDENTITY]
    return row["healthy"], row["resting"], {s[0]: (s[1], s[2]) for s in row["key_states"] if s[1] != "r"}, row


def test_a_key_out_for_the_day_is_still_out_on_the_page(restarted):
    old, new = restarted
    old.mark(IDENTITY, "sk-one", ok=False, delay=HOUR, kind="daily", now=NOW, stated=True)
    new.select(IDENTITY, KEYS, now=NOW + 60)
    healthy, resting, out, row = said(new, NOW + 60)
    assert (healthy, resting) == (new.healthy_count(IDENTITY, KEYS, now=NOW + 60), 1) == (2, 1)
    assert out == {fingerprint("sk-one"): ("d", NOW + HOUR)}
    assert row["kinds"] == ["daily"]


def test_all_of_them_out_says_when_the_first_is_back(restarted):
    old, new = restarted
    for key in KEYS:
        old.mark(IDENTITY, key, ok=False, delay=HOUR, kind="daily", now=NOW, stated=True)
    new.select(IDENTITY, KEYS, now=NOW + 60)
    healthy, resting, _out, row = said(new, NOW + 60)
    assert (healthy, resting) == (0, 3)
    assert row["soonest"] == pytest.approx(new.next_recovery_seconds(IDENTITY, KEYS, now=NOW + 60))


def test_a_newer_answer_elsewhere_ends_this_process_own_mark(restarted):
    old, new = restarted
    old.mark(IDENTITY, "sk-one", ok=False, delay=HOUR, kind="daily", now=NOW, stated=True)
    new.mark(IDENTITY, "sk-one", ok=True, now=NOW + 30)
    healthy, _resting, out, _row = said(old, NOW + 60)
    assert healthy == old.healthy_count(IDENTITY, list(old._pools[IDENTITY]), now=NOW + 60) and not out


def test_without_the_shared_file_the_page_reads_this_process_alone(tmp_path):
    alone = Carousel(shared_health_store=_store(tmp_path / "none.json", active=False))
    alone.select(IDENTITY, KEYS, now=NOW)
    alone.mark(IDENTITY, "sk-one", ok=False, delay=HOUR, kind="daily", now=NOW, stated=True)
    healthy, _resting, out, _row = said(alone, NOW + 60)
    assert healthy == 2 and out[fingerprint("sk-one")][0] == "d"


def test_before_the_first_message_too(tmp_path):
    """His Hermes, 2026-12-24 12:58: opened after an update, nothing asked yet, the page said 14 keys ready on every model with
    seven of them out for the day. The marks are read as soon as Hermes hands KAME the provider's keys."""
    path = tmp_path / "pool-health.json"
    old, new = (Carousel(shared_health_store=_store(path)) for _ in range(2))
    old.select(IDENTITY, KEYS, now=NOW)
    old.mark(IDENTITY, "sk-one", ok=False, delay=HOUR, kind="daily", now=NOW, stated=True)
    assert new.snapshot(NOW + 60) == {}
    new.recall(IDENTITY.split(":")[0], KEYS, now=NOW + 60)
    healthy, resting, out, _row = said(new, NOW + 60)
    assert (healthy, resting, out) == (2, 1, {fingerprint("sk-one"): ("d", NOW + HOUR)})


def test_the_keys_hermes_hands_over_are_what_starts_it(monkeypatch):
    facade = importlib.import_module(f"{PACKAGE}.facade")
    asked = []
    monkeypatch.setattr(carousel_mod.ENGINE, "recall", lambda provider, keys: asked.append((provider, list(keys))))
    facade._note_shape("a-provider", [], KEYS)
    assert asked == [("a-provider", KEYS)]
    facade.SEEN_POOLS.pop("a-provider", None)


def test_only_what_is_held_now_and_only_its_provider(restarted):
    old, new = restarted
    fresh = Carousel(shared_health_store=new._shared)
    old.mark(IDENTITY, "sk-one", ok=False, delay=30.0, kind="server", now=NOW)
    fresh.recall("another-provider", KEYS, now=NOW + 1)
    fresh.recall(IDENTITY.split(":")[0], KEYS, now=NOW + 60)
    assert fresh.snapshot(NOW + 60) == {}, "a rest that is over, or of another provider, shows nothing"
