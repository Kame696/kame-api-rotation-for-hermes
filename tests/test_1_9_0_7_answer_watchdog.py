"""1.9.0.7 - the answer watchdog of 1.9.0.1 (H4, R4) on the decision core's copy gap.

``test_1_9_0_1_answer_watchdog.py`` bounded a cut-and-continue by the quiet bound alone (0.5 s there). 1.9.0.7 spaces
two copies of one call's request on one model by ``MIN_COPY_GAP_S`` (L5, decisions/0003), so a continuation on the
same model leaves at the earliest that long after the copy before it; a tool call asked again whole goes to the
list's next model at once (never idle) when the same model must wait. In real use the bound is 45 s, so the cut
comes long after the gap has passed: the gap shows only under this test's 0.5 s bound. The promises are unchanged:
nothing repeated, nothing lost, only a whole tool call reaches Hermes, and the reply never waits for the stream's own
end (30 s here). Retired rows: tests/RETIRED_1_9_0_7.md (COPIES_WATCHDOG).
"""
from __future__ import annotations

import importlib

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.h1901 import (  # noqa: F401
    G, G2, KEYS, SAME_ONLY, SeqCall, chunk, guard, run, settings, setup, transport, visible_then_silent)

D = importlib.import_module(f"{R.PACKAGE}.core.decide")
# The first reply of a test process imports what the plugin imports on first use (voice, state, classify...): ~1.1 s
# on this OneDrive tree with no bytecode cache, before its first request (cProfile, 2026-12-04; a later reply ~0.05 s).
# Run alone, the first test here was timed with it. Imported here, so each test times only what it promises.
for _name in ("voice", "state", "timings", "host_text", "core.classify", "core.walk", "core.kinds"):
    importlib.import_module(f"{R.PACKAGE}.{_name}")
QUIET = 0.5
SLACK = 1.0          # thread start, the fake stream's own steps, a loaded PC


@pytest.fixture(autouse=True)
def _answer_bound(guard, monkeypatch):   # after ``guard``, which clears every KAME_ variable
    monkeypatch.setenv("KAME_ANSWER_QUIET_S", str(QUIET))
    settings.forget()
    yield
    settings.forget()


def resume():
    return [0.05, chunk("resumed "), chunk("done", finish="stop")]


def test_text_then_silence_is_continued_on_another_key_after_the_copy_gap(guard, tmp_path):
    setup(tmp_path, SAME_ONLY)
    call = SeqCall(by_model={G: [visible_then_silent("visible "), resume()]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.err is None, res.err
    assert res.shown == "visible resumed done", res.shown                  # nothing repeated, nothing lost
    assert res.took < max(QUIET, D.MIN_COPY_GAP_S) + SLACK, res.took         # never the stream's own end (30 s)
    assert [m for m, _, _ in call.opened] == [G, G], "a text continuation stays on its model"
    assert len({k for _, k, _ in call.opened}) == 2, "another key continued it"
    assert call.opened[0][2].response.closed.is_set(), "the silent stream was cut"


def test_under_never_text_then_silence_is_continued_on_the_same_model(guard, tmp_path, monkeypatch):
    """The matrix's N6 (retired 2026-12-04, COPIES_WATCHDOG): with "never switch" the cut answer is continued too,
    on its own model, after the copy gap, nothing repeated or lost."""
    setup(tmp_path, SAME_ONLY)
    monkeypatch.setattr(settings, "model_switch_mode", lambda: "never")
    call = SeqCall(by_model={G: [visible_then_silent("visible "), resume()]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.err is None and not res.cut, (res.err, res.cut)
    assert res.shown == "visible resumed done", res.shown
    assert res.took < max(QUIET, D.MIN_COPY_GAP_S) + SLACK, res.took
    assert [m for m, _, _ in call.opened] == [G, G], "never: the continuation stays on its model"


def test_a_tool_call_that_stalls_is_asked_again_whole_on_the_next_model(guard, tmp_path):
    setup(tmp_path, SAME_ONLY)
    half = [0.05, chunk(tools=R.tool_call("search", '{"q": "par')), 30.0, chunk(tools=R.tool_call("", 'is"}'))]
    whole = [0.05, chunk(tools=R.tool_call("search", '{"q": "paris"}'), finish="tool_calls")]
    call = SeqCall(by_model={G: [half, whole], G2: [whole]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.err is None, res.err
    tools = [c for c in res.out if getattr(c, "choices", None) and c.choices[0].delta.tool_calls]
    assert len(tools) == 1, "only the whole call reached Hermes, never the half one"
    assert tools[0].choices[0].delta.tool_calls[0].function.arguments == '{"q": "paris"}'
    assert [m for m, _, _ in call.opened] == [G, G2], "the same model waits for its copy gap; the next one is free"
    assert res.took < QUIET + SLACK, res.took


def test_the_continuation_that_goes_silent_is_cut_too(guard, tmp_path):
    """The continuation is itself a stream that shows text; if it stalls it is continued again (resume limit)."""
    setup(tmp_path, SAME_ONLY)
    call = SeqCall(by_model={G: [visible_then_silent("one "), visible_then_silent("two "), resume()]}, keys=KEYS)
    res = run(guard, call, cap=10.0)
    assert res.err is None, res.err
    assert res.shown == "one two resumed done", res.shown
    assert res.took < 2 * max(QUIET, D.MIN_COPY_GAP_S) + SLACK, res.took     # two cuts, each after its copy gap
    assert len(call.opened) == 3
