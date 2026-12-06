"""1.9.0.7: /kame-quota shows what rotation acts on (the carousel), not a ledger nothing writes.

1.8.1.9 removed the pool binding, and with it every writer of the per-model ledger and every feed of the
dispersion that /kame-quota read. Since then "Benched right now" said "nothing is benched" and "How the requests
are spread" said "nothing has been handed out yet" while the panel showed keys resting and in use. Found while
making 1.9.0.7; the owner's rule is that a defect found while making a version is fixed in it (START_HERE 7).

The command now reads ``ENGINE.snapshot()`` and ``ENGINE.key_use()``, the source the panel draws. Shaped on the
real install: the binding is the JournalKeeper over an empty ledger, exactly what ``register()`` hands the command,
and a real Carousel holds the rests.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_binding import PACKAGE, FakeState  # noqa: E402

status = importlib.import_module(f"{PACKAGE}.status")
report = importlib.import_module(f"{PACKAGE}.core.report")
carousel_mod = importlib.import_module(f"{PACKAGE}.core.carousel")
keeper_mod = importlib.import_module(f"{PACKAGE}.journal_keeper")
store_mod = importlib.import_module(f"{PACKAGE}.store")

NOW = 1_000_000.0
IDENTITY = "gemini:gemini-3.6-flash"
K1, K2, K3 = "test-key-one-not-real", "test-key-two-not-real", "test-key-three-not-real"


@pytest.fixture()
def engine(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    return carousel_mod.Carousel()


def _keeper():
    """The binding ``register()`` hands the command: the journal writer over a ledger nothing writes."""
    state = FakeState()
    return keeper_mod.JournalKeeper(
        store_mod.LedgerStore(state, ttl_seconds=0.0), journal=store_mod.JournalStore(state, ttl_seconds=0.0)
    )


def _section(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def test_a_resting_key_is_listed_where_the_old_report_said_nothing(engine):
    engine.select(IDENTITY, [K1, K2], now=NOW)
    engine.mark(IDENTITY, K1, ok=False, delay=120.0, kind="rate_limit", now=NOW)

    old = status.QuotaCommand(_keeper(), clock=lambda: NOW + 1).handle("")
    assert "nothing is benched" in old  # the defect: the ledger is empty while the carousel rests K1

    text = status.QuotaCommand(_keeper(), clock=lambda: NOW + 1, engine=engine).handle("")
    bench = _section(text, "Benched right now", "How the requests are spread")
    assert "nothing is benched" not in bench
    assert "gemini · gemini-3.6-flash" in bench
    row = next(line for line in bench.splitlines() if carousel_mod.fingerprint(K1) in line)
    assert "resting" in row and "back in" in row and "(rate_limit)" in row
    assert carousel_mod.fingerprint(K2) not in bench  # a ready key is not benched
    assert K1 not in text and K2 not in text  # fingerprints only, never a key


def test_a_spent_daily_quota_says_when_it_is_tried_again(engine):
    engine.select(IDENTITY, [K1, K2], now=NOW)
    engine.mark(IDENTITY, K2, ok=False, delay=3600.0, kind="daily", now=NOW)
    text = status.QuotaCommand(_keeper(), clock=lambda: NOW + 1, engine=engine).handle("")
    bench = _section(text, "Benched right now", "How the requests are spread")
    row = next(line for line in bench.splitlines() if carousel_mod.fingerprint(K2) in line)
    assert "out for today" in row and "tried again in" in row


def test_the_spread_counts_what_each_key_answered_and_was_refused(engine):
    engine.select(IDENTITY, [K1, K2, K3], now=NOW)
    for _ in range(3):
        engine.mark(IDENTITY, K2, ok=True, now=NOW)
    engine.mark(IDENTITY, K1, ok=False, delay=30.0, kind="rate_limit", now=NOW)

    old = status.QuotaCommand(_keeper(), clock=lambda: NOW + 1).handle("")
    assert "nothing has been handed out yet" in old  # the defect: the dispersion is never fed

    text = status.QuotaCommand(_keeper(), clock=lambda: NOW + 1, engine=engine).handle("")
    spread = _section(text, "How the requests are spread", "What API Rotation was asked")
    fp1, fp2, fp3 = (carousel_mod.fingerprint(k) for k in (K1, K2, K3))
    assert f"{fp2:<20} 3 answered · 0 refused since Hermes started" in spread
    assert f"{fp1:<20} 0 answered · 1 refused since Hermes started" in spread
    assert f"{fp3:<20} 0 answered · 0 refused since Hermes started" in spread  # the idle key is shown too
    assert spread.index(fp2) < spread.index(fp1) < spread.index(fp3)  # busiest first
    assert "nothing has been handed out yet" not in spread


def test_a_fresh_process_still_says_nothing_is_benched_and_nothing_was_handed_out(engine):
    text = status.QuotaCommand(_keeper(), clock=lambda: NOW, engine=engine).handle("")
    assert "nothing is benched per-model right now" in text
    assert "nothing has been handed out yet" in text


def test_registration_hands_the_command_the_live_carousel():
    class Ctx:
        def register_command(self, name, handler, description="", args_hint=""):
            self.handler = handler

    command = status.register_command(Ctx())
    assert command._engine is carousel_mod.ENGINE


def test_a_carousel_that_throws_does_not_take_the_report_with_it():
    class Boom:
        def snapshot(self, now):
            raise RuntimeError("no")

        def key_use(self):
            raise RuntimeError("no")

    text = status.QuotaCommand(_keeper(), clock=lambda: NOW, engine=Boom()).handle("")
    assert "Benched right now" in text and "/kame-quota failed" not in text


def test_the_renderers_read_the_carousel_shapes_directly():
    pools = {"gemini:m": {"key_states": [["key:aaaaaa", "r", None, ""], ["key:bbbbbb", "s", NOW + 90, "rate_limit"],
                                         ["key:cccccc", "x", None, "auth"], ["key:dddddd", "o", None, ""]]}}
    rows = report.render_rests(pools, now=NOW)
    assert rows[0] == "  gemini · m"  # _heading: provider · model
    text = "\n".join(rows)
    assert "key:aaaaaa" not in text  # ready
    assert "key:bbbbbb" in text and "back in 1m 30s" in text
    assert report._REST_WORDS["x"] in text and report._REST_WORDS["o"] in text
    assert report.render_use({"gemini:m": [["key:aaaaaa", 0, 0]]}) == ["  nothing has been handed out yet"]
    assert status._carousel_engine() is carousel_mod.ENGINE
    assert "out for today" in " ".join(status._HELP.split())


def test_the_help_and_the_footer_promise_nothing_that_no_longer_runs():
    text = " ".join(status.QuotaCommand(None).handle("help").split())  # the help wraps its lines
    for gone in ('"tested N×"', '"tested and it worked"', '"held longer"', "least recently loaded",
                 "in the last minute, which is the window"):
        assert gone not in text
    assert "out for today" in text and "refused — still being tried" in text and "replace it" in text
    assert "widening" not in status._FOOTER and "never shorter" not in status._FOOTER
