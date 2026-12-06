"""1.9.0.7 S4: the shared word fixtures, byte-identical in both ports.

* ``fixtures/blocking_words_1907.json`` (H11 / A6): what holds a reply and whether Clear pool can help, one text per
  kind the decision core's ``blocking()`` names. Each row's template filled with its fields gives its text, and its
  ``clear_pool_helps`` is the core's own answer for that kind.
* ``fixtures/live_words_1831.json`` gains ``live_1907`` (H13): the live line names the model answering and why it
  moved. The rows of ``live`` and ``replies`` are untouched (their own tests pin them); the new states ride beside.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from decide_under_test import D, GOOGLE, H, KEYS, M36, ledger, owner

HERE = Path(__file__).resolve().parent
A0_FIXTURES = HERE.parents[1] / "agent-zero" / "current" / "tests" / "fixtures"
BLOCKING = HERE / "fixtures" / "blocking_words_1907.json"
LIVE = HERE / "fixtures" / "live_words_1831.json"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_blocking_words_cover_every_kind_the_core_names():
    rows = _load(BLOCKING)["blocking"]
    assert tuple(r["kind"] for r in rows) == D.BLOCKING_KINDS
    for r in rows:
        assert r["template"].format(**r["fields"]) == r["text"]


def test_the_blocking_words_say_what_the_plan_says():
    text = {r["kind"]: r["template"] for r in _load(BLOCKING)["blocking"]}
    assert text["lock"] == ("Google is refusing repeated copies of this conversation for a moment - KAME asks "
                            "again in {s}. Clear pool cannot help.")
    assert text["busy"] == ("Every model of your list is overloaded right now ({n} of {m}) - KAME asks again in "
                            "{s}. Clear pool cannot help.")
    assert text["day"] == ("Today's free quota is used on {n} of {m} keys for {model} (back at {time}). Clear pool "
                           "cannot help.")
    assert text["rests"] == ("{n} keys are resting on the provider's own time (back in {s}). Clear pool lets KAME "
                             "try them now; the provider may refuse again.")


def _situation(kind):
    ldg, clk = ledger()
    cands = owner()
    if kind == "lock":
        ldg.refused(D.Refusal(D.IDENTICAL_LOCK, H, "k00", clk()), "c", GOOGLE)
    elif kind == "busy":
        for c in cands:
            ldg.refused(D.Refusal(D.MODEL_BUSY, c.entry, "k00", clk()), "c", GOOGLE)
    elif kind == "day":
        for c in cands:
            for k in KEYS:
                ldg.refused(D.Refusal(D.DAY_SPENT, c.entry, k, clk()), "c", GOOGLE)
    else:
        cands = [D.Candidate(M36, GOOGLE, keys=("k00", "k01"), main=True)]
        for k in ("k00", "k01"):
            ldg.refused(D.Refusal(D.MINUTE_SPENT, M36, k, clk(), retry_after_s=20.0), "c", GOOGLE)
    return D.blocking(cands, ldg, "c", clk())


@pytest.mark.parametrize("kind", ["lock", "busy", "day", "rests"])
def test_clear_pool_helps_exactly_where_the_core_says(kind):
    row = next(r for r in _load(BLOCKING)["blocking"] if r["kind"] == kind)
    b = _situation(kind)
    assert b.kind == kind and b.clear_pool_helps == row["clear_pool_helps"]


def test_the_new_live_states_ride_beside_the_old_ones():
    table = _load(LIVE)
    assert {r["kind"] for r in table["live"]} == {
        "calling", "retrying", "racing", "standin", "waiting", "stitching", "recovered", "ended"}
    rows = table["live_1907"]
    assert [r["kind"] for r in rows] == ["overloaded", "locked", "out_of_day", "beside", "slower"]
    templates = [r["template"] for r in rows]
    assert templates == ["{main} is overloaded - {model} is answering",
                         "waiting: Google is refusing repeated copies of this conversation - asking again in {s}",
                         "{model} is out of today's quota - {next} is answering",
                         "asking {model} beside {main}",
                         "{main} is slower than {model} right now - {model} is answering"]
    # B0.4 C8: the line shown while the lead's reason is the core's R_FASTER (R1a)
    slower = rows[-1]
    assert slower["activity"] == {"kind": "slower", "main": "gemini-4-hydrogen", "model": "gemini-3.6-flash"}
    assert D.R_FASTER == "faster" and D.R_FASTER in D.USABLE
    for r in rows:
        assert r["template"].format(**r["fields"]) == r["line"]
        assert r["activity"]["kind"] == r["kind"]
    assert not any("did not answer in time" in r["line"] for r in rows)


@pytest.mark.parametrize("name", ["blocking_words_1907.json", "live_words_1831.json"])
def test_the_fixture_is_byte_identical_in_both_ports(name):
    mine, theirs = HERE / "fixtures" / name, A0_FIXTURES / name
    if not theirs.is_file():
        pytest.skip("the other port's fixtures are not beside this one")
    assert mine.read_bytes() == theirs.read_bytes()
