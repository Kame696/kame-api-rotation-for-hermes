"""1.9.1.6 in Hermes: what the review of 2026-12-23 found in Agent Zero's walk (A1, A2, A5) and is the same rule here
(``research/1.9.1.6/REVIEW.md``; the twin is Agent Zero's test_v1_9_1_6_review_of_the_walk).

A reply that waits for ever with nothing asked is the worst thing KAME can do: the user stops it by hand.
"""
from __future__ import annotations

import pytest

from tests import test_1_9_0_7_denied_keys as DEN

fresh = DEN.fresh
MAIN, NEXT = "gemini-3.8-flash", "gemini-3.7-flash"


def said(http, words, **more):
    def make():
        exc = DEN.Refusal(http, words)
        exc.body = {"error": {"code": http, "message": words, **more}}
        return exc
    return make


FAULT = said(400, "invalid argument", status="INVALID_ARGUMENT")
TOO_LONG = said(400, "This model's maximum context length is 8192 tokens", type="context_length_exceeded")
BAD_KEY = said(401, "Incorrect API key provided")
DENIED, NAMED = said(403, "Forbidden"), said(403, "This key may not use model gemini-3.8-flash")


class Steps(DEN.Plan):
    """What each model says, one step a request, its last one again and again."""

    def run(self, key, model):
        name = str(model).split(":")[-1]
        self.asked.append((key, name))
        assert len(self.asked) < 60, "asked without a pause"
        steps = self.plan[name]
        step = steps.pop(0) if len(steps) > 1 else steps[0]
        if callable(step):
            raise step()
        return DEN.answer(step)


def ends(fresh, monkeypatch, main, after, keys=1, budget_s=8.0):
    monkeypatch.setattr(DEN, "KEYS", DEN.KEYS[:keys])
    plan = Steps({MAIN: main, NEXT: after})
    out, took = DEN._run(fresh, plan, budget_s=budget_s)
    return out, [m for _k, m in plan.asked], took


@pytest.mark.parametrize("main, after", [([FAULT], ["", "hi"]), ([TOO_LONG], ["", "hi"]), (["", "hi"], [FAULT])],
                         ids=["refused then empty", "too long then empty", "empty then refused"])
def test_an_empty_answer_beside_a_refused_request_is_asked_again(fresh, monkeypatch, main, after):
    out, asked, _took = ends(fresh, monkeypatch, main, after)
    assert "error" not in out and out["result"].choices[0].message.content == "hi", (out, asked)


@pytest.mark.parametrize("main, after, keys", [
    ([BAD_KEY, DENIED], [DENIED], 3), ([DENIED, DENIED, NAMED], [DENIED], 3), ([BAD_KEY], [FAULT], 1), ([FAULT], [BAD_KEY], 1),
], ids=["a bad key and denied ones", "bare and by name", "bad then refused", "refused then bad"])
def test_keys_closed_in_different_ways_end_the_reply(fresh, monkeypatch, main, after, keys):
    out, asked, _took = ends(fresh, monkeypatch, main, after, keys=keys)
    assert isinstance(out.get("error"), DEN.Refusal) and len(asked) <= 3 * keys + 2, (out, asked)


def test_a_denial_with_no_status_ends_the_reply(fresh, monkeypatch):
    words = ("An error occurred (AccessDeniedException) when calling the InvokeModel operation: User is not authorized to "
             "perform: bedrock:InvokeModel")
    out, asked, _took = ends(fresh, monkeypatch, [said(None, words)], [said(None, words)], keys=3)
    assert isinstance(out.get("error"), DEN.Refusal) and len(asked) <= 6, (out, asked)
