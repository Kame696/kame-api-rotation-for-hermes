"""1.9.1.6: the model wrote something the provider could not read, and the provider said so with a 400.

Google: "Model generated a malformed response that could not be parsed. Please retry the request." (two of the owner's
own refusals, 2026-12-14 and 12-16). Groq: a 400 with ``failed_generation`` when a model writes a broken tool call or
broken JSON (console.groq.com/docs/tool-use/local-tool-calling, read 2026-12-22), an everyday event with an agent. KAME
read both as "the request is at fault": with a list the next model answered, with ONE model the reply ended in an
error although asking again is the cure the provider itself names. Now it is as an empty answer: the next model at once,
and with no other left the same one is asked once more. Never a third time: a request that always breaks must end.
"""
from __future__ import annotations

import importlib
import time
import types

import pytest

from decide_under_test import D, H, M38, FakeStats, call, ledger, owner, refuse, send
from tests import test_1_9_0_7_walk_one_key as ONE
from tests import test_1_8_2_5_stream_race as R

kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")
fresh = ONE.fresh

GOOGLE = "Gemini HTTP 400 (malformed_response): Model generated a malformed response that could not be parsed. Please retry the request."
GROQ_TOOL = {"error": {"message": "Failed to call a function. Please adjust your prompt. See 'failed_generation' for more details.",
                       "type": "invalid_request_error", "code": "tool_use_failed", "failed_generation": "<function=x>{context length"}}
GROQ_DOCS = {"error": {"message": "Invalid tool call generated", "type": "invalid_request_error",
                       "failed_generation": {"reason": "Tool call arguments are not valid JSON", "tool_call_id": "call_abc123"}}}
GROQ_JSON = {"error": {"message": "Failed to generate JSON. Please adjust your prompt. See 'failed_generation' for more details.",
                       "type": "invalid_request_error", "code": "json_validate_failed", "failed_generation": ""}}


class Asker(ONE.OneKey):
    """One key; a script item ``("raise", error)`` is a provider that refuses that request."""

    def _create(self, key):
        inner = super()._create(key)

        def create(**request):
            with self.lock:
                queue = self.turns.get(request.get("model"))
                error = queue.pop(0)[1] if queue and queue[0][0] == "raise" else None
                if error is not None:
                    self.asked.append((time.monotonic(), request.get("model"), key))
            if error is not None:
                raise error
            return inner.chat.completions.create(**request)
        return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))


def refusal(message, body=None, status=400):
    exc = type("BadRequestError", (Exception,), {})(message)
    exc.status_code, exc.body = status, body
    exc.response = types.SimpleNamespace(status_code=status, headers={}, text=str(body or ""))
    return exc


@pytest.mark.parametrize("message, body", [(GOOGLE, None), ("Error code: 400", GROQ_TOOL), ("Error code: 400", GROQ_DOCS),
                                           ("Error code: 400", GROQ_JSON)])
def test_the_providers_words_for_a_broken_answer(message, body):
    assert kinds.to_kind(refusal(message, body), "other", status=400, terminal=True).kind == D.BROKEN_ANSWER
    assert kinds.to_kind(refusal(message, body, None), "other", status=None).kind == D.BROKEN_ANSWER      # in the stream


@pytest.mark.parametrize("message", ["Invalid JSON payload received. Unknown name \"x\": Cannot find field.",
                                     "Requests ending with a model turn are not supported.",
                                     "messages.3: malformed content block", "Failed to parse the request body as JSON"])
def test_a_broken_request_is_still_the_requests_fault(message):
    assert kinds.to_kind(refusal(message), "other", status=400, terminal=True).kind == D.REQUEST_FAULT


def test_a_limit_is_never_read_as_a_broken_answer():
    exc = refusal("Rate limit reached for model `m` ... failed_generation", None, 429)
    assert kinds.to_kind(exc, "per_minute", status=429).kind == D.MINUTE_SPENT


def _breaks(cs, ldg, clk, cands, stats):
    act = D.next_action(cs, cands, ldg, stats, clk())
    if act.do == "wait":                                 # a copy to the same provider keeps its distance
        clk.advance(act.until - clk())
        act = D.next_action(cs, cands, ldg, stats, clk())
    if act.do == "send":
        leg = send(cs, ldg, act)
        clk.advance(1.0)
        refuse(cs, ldg, leg, D.BROKEN_ANSWER)
    return act


def test_with_a_list_the_next_model_is_asked_at_once():
    ldg, clk = ledger()
    cs, stats = call(at=clk()), FakeStats()
    assert _breaks(cs, ldg, clk, owner(), stats).entry == H
    act = D.next_action(cs, owner(), ldg, stats, clk())
    assert (act.do, act.entry) == ("send", M38)
    # nothing is remembered against the model or its keys: the next reply starts with it
    assert D.next_action(call(at=clk()), owner(), ldg, stats, clk()).entry == H


def test_when_every_model_broke_each_is_asked_once_more_and_the_first_refusal_is_told():
    ldg, clk = ledger()
    cs, stats, cands = call(at=clk()), FakeStats(), owner()
    asked = [_breaks(cs, ldg, clk, cands, stats).entry for _turn in range(2 * len(cands))]
    assert set(asked[:len(cands)]) == {c.entry for c in cands}, asked        # each once, before any is asked again
    assert all(asked.count(c.entry) == 2 for c in cands), asked
    end = _breaks(cs, ldg, clk, cands, stats)
    assert (end.do, end.entry) == ("raise", H)


def test_one_model_and_one_key_answers_at_the_second_request(fresh):
    ONE._alone()
    asker = Asker({ONE.H: [("raise", refusal(GOOGLE)), ("fast", 0.1)]})
    out, err, stuck, _started, th = ONE._run(fresh, asker, limit=10.0)
    try:
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-4-hydrogen here"
        assert len(asker.asked) == 2
    finally:
        asker.closed = True
        th.join(5.0)


def test_one_model_that_always_breaks_ends_after_two_requests(fresh):
    ONE._alone()
    asker = Asker({ONE.H: [("raise", refusal(GOOGLE)) for _ in range(6)]})
    _out, err, stuck, _started, th = ONE._run(fresh, asker, limit=10.0)
    try:
        assert not stuck and err and "malformed response" in str(err[0]), (stuck, err)
        assert len(asker.asked) == 2, asker.asked
    finally:
        asker.closed = True
        th.join(5.0)
