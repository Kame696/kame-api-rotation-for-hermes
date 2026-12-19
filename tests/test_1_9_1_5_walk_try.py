"""1.9.1.5 in Hermes: a model of the list nobody has timed, through the real walk and transport (the core's own rules:
test_1_9_1_5_quick_models.py).

A model is timed only when it is asked, and one nobody has timed was asked last: a quick model added to the end of the
list was never found. Now it is asked beside a silent reply on free keys; when it loses, it is heard to its first word
as a probe is, so five replies time it, and it costs the reply nothing: no place, no rotation, no busy sign."""
from __future__ import annotations

import time

import pytest

from tests.test_1_9_1_5_walk_fan import (ENTRY, KEYS, MAIN, SILENT, Fan, R, decide, free, fresh, rows_of, run, said,
                                         transport)

_ = fresh                           # the fixture
NEW = "gemini-3.8-flash"            # the first model of his list after the main
NEW_ENTRY = "gemini:" + NEW


@pytest.fixture(autouse=True)
def soon(monkeypatch):
    monkeypatch.setattr(decide, "CROSS_FAST_MIN_S", 0.1)
    yield


def learned(monkeypatch):
    """What the model record is told: ``words`` (entry, seconds), ``judged`` (entry, answered)."""
    words, judged, real = [], [], transport.HEALTH.note
    monkeypatch.setattr(transport.HEALTH, "note_first_word", lambda ident, r, s, now=None: words.append((ident, s)))

    def note(ident, ok, **kw):
        judged.append((ident, ok))
        return real(ident, ok, **kw)
    monkeypatch.setattr(transport.HEALTH, "note", note)
    return words, judged


def until(found, within=3.0):
    end = time.monotonic() + within
    while time.monotonic() < end:
        if found():
            return True
        time.sleep(0.02)
    return False


def test_it_is_timed_though_the_reply_came_first(fresh, monkeypatch):
    rows = said(monkeypatch)
    words, judged = learned(monkeypatch)
    free(fresh)
    call = Fan({(MAIN, 0): ("fast", 0.5), MAIN: SILENT, NEW: ("fast", 1.5)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here" and times[-1] - started < 1.4, "the reply waits for nothing"
    assert until(lambda: any(e == NEW_ENTRY for e, _s in words)), (words, judged)
    assert 1.45 <= next(s for e, s in words if e == NEW_ENTRY) <= 2.0, "its own first word, from its own send"
    assert until(lambda: (NEW_ENTRY, True) in judged)
    assert until(lambda: any(r.get("role") == "try" for r in rows_of(call)))
    row = next(r for r in rows_of(call) if r.get("role") == "try")
    assert row["leg_outcome"] == "lost" and row["entry"] == NEW_ENTRY
    assert len([1 for _k, r in rows if "speed is not known" in r]) == 4, "each model of the list nobody has timed"
    assert len([1 for _k, r in rows if "other free keys" in r]) == 1, rows
    assert call._kame_facts["attempts"] == 1 and fresh.rotations == 0


def test_it_answers_the_reply_when_it_speaks_first(fresh, monkeypatch):
    words, _judged = learned(monkeypatch)
    free(fresh)
    before = fresh.speed_view()["hour"]
    call = Fan({MAIN: SILENT, NEW: ("fast", 0.2)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and times[-1] - started < 1.6
    assert [e for e, _s in words] == [NEW_ENTRY] and 0.15 <= words[0][1] <= 1.2
    assert call._kame_facts["attempts"] == 2, "another model answered: the reply's second request"
    hour = fresh.speed_view()["hour"]
    assert hour["race"] - before["race"] == 4 and hour["backup"] - before["backup"] == 3
    assert next(r for r in rows_of(call) if r.get("leg_outcome") == "won")["role"] == "try"


def test_its_silence_ends_the_tries_and_is_no_busy_sign(fresh, monkeypatch):
    _words, judged = learned(monkeypatch)
    monkeypatch.setattr(decide, "PROBE_HEAR_S", 0.6)
    ldg = free(fresh)
    call = Fan({(MAIN, 0): ("fast", 0.4), MAIN: SILENT})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert call.models().count(NEW) == 1
    assert until(lambda: (NEW_ENTRY, False) in judged), judged
    assert ldg.model_state(NEW_ENTRY)["state"] == "ok"
    again = Fan({(MAIN, 0): ("fast", 0.4), MAIN: SILENT}, text="and now?")
    run(fresh, again)
    assert NEW not in again.models(), "silent a moment ago, it is left alone for a while"


def test_its_refusal_costs_the_reply_nothing(fresh, monkeypatch):
    rows = said(monkeypatch)
    ldg = free(fresh)
    call = Fan({(MAIN, 0): ("fast", 0.5), MAIN: SILENT, NEW: ("503",)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here"
    assert ldg.model_state(NEW_ENTRY)["state"] == "busy" and ldg.model_state(ENTRY)["state"] == "ok"
    assert fresh.rotations == 0 and not [r for k, r in rows if k == "switch"], rows


def test_a_refusal_heard_after_the_reply_is_its_models_alone(fresh, monkeypatch):
    _words, judged = learned(monkeypatch)
    ldg = free(fresh)
    late = [0.8, ConnectionError("reset by peer")]
    call = Fan({(MAIN, 0): ("fast", 0.4), MAIN: SILENT, NEW: late})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here"
    assert until(lambda: (NEW_ENTRY, False) in judged), judged
    assert fresh.rotations == 0, "no key of the reply was left"
    assert ldg.model_state(ENTRY)["state"] == "ok"


def test_not_without_free_keys(fresh):
    call = Fan({MAIN: ("fast", 0.6)})
    run(fresh, call)
    assert call.models() == [MAIN]


def test_a_small_pool_keeps_its_keys(fresh):
    free(fresh, KEYS[:2])
    call = Fan({MAIN: ("fast", 0.6)}, keys=KEYS[:2])
    run(fresh, call)
    assert call.models() == [MAIN]
