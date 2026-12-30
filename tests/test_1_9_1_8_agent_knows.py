"""1.9.1.8 block D (owner point 400): the agent may ask about any part of KAME, one subject at a time, and changes nothing.
The answers come from the record that survives a restart; the rules quote the decision core's own numbers."""
from __future__ import annotations

import importlib
import json
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

G.load_plugin(ROOT / "hermes-kame-api-rotation")
mod = lambda name: importlib.import_module(f"{G.PACKAGE}.{name}")  # noqa: E731
A, D, VIEW, STATE, T = mod("core.awareness"), mod("core.decide"), mod("self_view"), mod("state"), mod("timings")
NOW = time.time()
MAIN, FLASH, LITE = "gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash", "gemini:gemini-3.5-flash-lite"


def row(call, entry, outcome, role="lead", at=0, conv="aaaaaaaa", **more):
    return {"at": NOW - 600 + at, "identity": entry + ":global", "entry": entry, "call_id": call, "outcome": outcome,
            "role": role, "conv": conv, "ms_total": 4000, "key": "key:1", **more}


ROWS = [
    row("0", MAIN, "answered", ms_to_first_sign=2000, at=-90000),                                  # more than a day ago
    row("1", MAIN, "rotate", kind="daily", at=1), row("1", MAIN, "rotate", kind="daily", at=2, key="key:2"),
    row("1", FLASH, "answered", role="leg", ms_to_first_sign=3000, at=3),
    row("2", FLASH, "answered", ms_to_first_sign=5000, at=9, passed=f"{MAIN}: overloaded"),
    row("3", LITE, "answered", at=11, conv="bbbbbbbb", ms_to_first_sign=1000),
    row("4", LITE, "answered", role="aux", channel="secondary", at=12),
]
KNOWN = {"now": NOW, "version": "1.9.1.8", "core": D, "rows": ROWS, "conv": "aaaaaaaa" * 5, "host": "Hermes", "next": MAIN,
         "listed": [{"identity": MAIN, "name": "gemini-4-hydrogen", "free": 3, "keys": 14, "busy": True, "before": False}],
         "changes": [{"at": NOW, "detail": "preset Gemini in use", "ok": True}],
         "lists": [("Main list, in order", "a, b"), ("Reserve", "b")], "settings": [("Fallback", "On")]}


def test_every_subject_answers_short_and_an_unknown_one_is_the_summary():
    for subject in A.SUBJECTS:
        text = A.about(subject.upper(), KNOWN)
        assert 40 < len(text) <= 3200 and "key:" not in text, subject
        assert A.about(subject, {"now": NOW, "core": D})                    # a KAME that has nothing yet still answers
    assert A.about("", KNOWN) is None and A.about("weather", KNOWN) is None


def test_why_tells_who_was_asked_who_refused_and_why_the_first_was_not():
    text = A.about("why", KNOWN)
    assert "of this chat" in text and "flash-lite" not in text
    newest, older = text.splitlines()[1:3]
    assert "gemini-3.8-flash, first choice, first word in 5 s. Not asked first: gemini-4-hydrogen: overloaded." in newest
    assert "Also asked: gemini-4-hydrogen the day's quota of that key x2." in older
    assert "of any chat" in A.about("why", {**KNOWN, "conv": "cccccccc"})


def test_the_days_numbers():
    today = A.about("today", KNOWN)
    assert "- gemini-4-hydrogen: 2 asked, 0 answered, refused: 2 the day's quota of that key" in today
    assert "- gemini-3.8-flash: 2 asked, 2 answered, first word 5 s" in today
    assert "gemini-4-hydrogen: 2 requests in 24 h, 2 key(s) said their day is over, 3 of 14 keys free now" in A.about("capacity", KNOWN)


def test_who_wrote_the_steps_survives_a_restart():
    assert "the last 3 steps of this chat were written by: gemini-3.8-flash (2), gemini-4-hydrogen (1)" in A.about("me", KNOWN)


def test_the_rules_say_when_a_key_refused_for_its_day_is_asked_again():
    """1.9.1.9: they said "rests until the provider's day turns". KAME keeps no provider's clock (RULES P5): the key is asked
    again after the time in force, and that is how it learns that its day is back."""
    said = A.about("rules", KNOWN)
    assert "day turns" not in said
    assert f"rests {min(D.DAILY_COOLDOWN_S, D.MAX_HOLD_S) / 60:.0f} min" in said and "asked again" in said
    assert "when most of them failed" in said


def test_the_rules_are_the_cores(monkeypatch):
    assert f"{D.QUICK_S:.0f} s or less" in A.about("rules", KNOWN) and f"after {D.RESERVE_S:.0f} s" in A.about("rules", KNOWN)
    other = types.SimpleNamespace(**{n: getattr(D, n) for n in dir(D) if n.isupper()})
    other.QUICK_S, other.RESERVE_S, other.PROBE_S, other.SICK_RATE, other.SLOW_S, other.FAN_COPIES = 77, 88, (99.0,), 0.11, (22, 33), 44
    said = A.about("rules", {**KNOWN, "core": other})
    assert all(part in said for part in ("77 s", "88 s", "after 99 s", "11%", "22 to 33 s", "44 more"))
    # 1.9.1.9: the two rules that changed; the agent said "the model does not change" for one version too long
    assert f"({D.RESERVE_AGAIN_S:.0f} s when most of them failed a reply of a moment ago)" in said and f"its own model has {D.CUT_OWN_S:.0f} s" in said


def test_no_promise_and_no_power():
    text = " ".join(A.about(s, KNOWN) for s in A.SUBJECTS)
    assert "changes nothing" in text and "never you" in text and "you cannot change it" in text


def test_the_line_names_the_account_and_who_wrote_the_last_step():
    listed = [{"identity": "openai-codex:gpt-5.5", "name": "gpt-5.5", "free": None, "keys": None, "busy": False, "before": False,
               "account": True}]
    turns = A.Turns()
    turns.answered("c", 5, 1, model="gemini-3.8-flash", conv="abc")
    line = A.line(listed, turns.last("c"), NOW)
    assert "this chat's model is gpt-5.5, the user's account; the last step was written " "by gemini-3.8-flash" in line
    turns.answered("c", 5, 1, model="gpt-5.5")
    assert "written by" not in A.line(listed, turns.last("c"), NOW) and turns.conv("c") == "abc" and turns.conv("x") == ""


# -- the record of who was passed over -------------------------------------------------------------------------------------
def first_send(cands, ledger, now=100.0):
    cs = D.CallState(conv="c", started_at=now, stream=True)
    act = D.next_action(cs, cands, ledger, {}, now)
    return cs, act


def cand(name, turn=0, main=False):
    return D.Candidate(name, name, keys=(name + "-k",), main=main, turn=turn)


def test_the_core_records_who_was_before_the_first_and_why():
    ledger = D.Ledger(lambda: 100.0, lambda: 100.0)
    cs, act = first_send([cand(MAIN, main=True), cand(FLASH)], ledger)
    assert (act.entry, cs.passed) == (MAIN, "")
    ledger.refused(D.Refusal(D.DAY_SPENT, MAIN, MAIN + "-k", at=100.0), "c", MAIN)
    cs, act = first_send([cand(MAIN, main=True), cand(FLASH, turn=1), cand(LITE)], ledger, 101.0)
    assert act.entry == LITE and cs.passed == f"{MAIN}: day's quota used; {FLASH}: reserve"


def test_the_row_keeps_it(monkeypatch, tmp_path):
    monkeypatch.setattr(STATE, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(T, "_destination", lambda: tmp_path / "calls.jsonl")
    monkeypatch.setattr(T, "_off", lambda: False)
    monkeypatch.setattr(T, "_silenced", False)
    kept = []
    monkeypatch.setattr(mod("recorder"), "append_line", lambda path, ceiling, line: kept.append(json.loads(line)))
    T.record(identity=MAIN, key_fingerprint="f", attempt=1, outcome="answered", started_at=1.0, ended_at=2.0, role="lead",
             entry=MAIN, passed="x: overloaded")
    T.record(identity=MAIN, key_fingerprint="f", attempt=1, outcome="answered", started_at=1.0, ended_at=2.0, role="lead", entry=MAIN)
    assert [r.get("passed") for r in kept] == ["x: overloaded", None]


@pytest.mark.parametrize("subject", list(A.SUBJECTS))
def test_the_tool_answers_each_subject(monkeypatch, tmp_path, subject):
    monkeypatch.setattr(STATE, "state_dir", lambda: tmp_path)
    (tmp_path / "calls.jsonl").write_text("\n".join(map(json.dumps, ROWS)) + "\nbroken\n", encoding="utf-8")
    (tmp_path / "settings-changes.jsonl").write_text(json.dumps(KNOWN["changes"][0]), encoding="utf-8")
    text = VIEW.state_text({"about": subject})
    assert text != VIEW.state_text({}) and len(text) < 3300
    want = {"why": "gemini-3.8-flash", "today": "2 asked", "changes": "preset Gemini in use", "setup": "Reserve: "}
    assert want.get(subject, "") in text
