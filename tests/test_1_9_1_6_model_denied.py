"""1.9.1.6: "this key may not use THIS model" closes one model, not the key.

One key and two models of one provider, the everyday set-up of somebody starting: the first model is not in the plan, the
second is free. A denial carried the call's "*" mark (1.9.0.7, for a bare 403 "Forbidden"), so the second model was never
asked and the reply ended with "Retrying will not help". When the provider's words name the model, only that model is
closed for the key; a bare "Forbidden" stays what it was (test_1_9_0_7_denied_keys).
"""
from __future__ import annotations

import pytest

from tests import test_1_9_0_7_denied_keys as DEN

fresh = DEN.fresh
KEY = DEN.KEYS[0]
PLAN_WORDS = [
    (403, "Your plan does not include access to the model gemini-3.8-flash. Upgrade to use this model."),
    (404, "The requested model is not included in your subscription plan."),
    (404, "Function 'a1b2': Not found for account 'c3d4'"),
    # OpenAI's own words; it files both under the code of a mistyped model (community.openai.com/t/1255093, /t/1366731)
    (403, "Project `proj_a1` does not have access to model `gpt-5`"),
    (403, "Your organization must be verified to use the model `gpt-5`. Please go to: https://platform.openai.com"),
]


def refusal(status, words):
    exc = DEN.Refusal(status, words)
    if "`" in words:
        exc.body["error"].update(type="invalid_request_error", param=None, code="model_not_found")
    return exc


class ByModel(DEN.Plan):
    """What each MODEL says, whatever the key."""

    def run(self, key, model):
        self.asked.append((key, model))
        outcome = self.plan[str(model).split(":")[-1]]
        if isinstance(outcome[0], BaseException):
            raise outcome[0]
        return DEN.answer(outcome[0])


def _alone(monkeypatch):
    monkeypatch.setattr(DEN, "KEYS", [KEY])


@pytest.mark.parametrize("status, words", PLAN_WORDS)
def test_one_key_whose_plan_lacks_the_first_model_answers_with_the_second(fresh, monkeypatch, status, words):
    _alone(monkeypatch)
    plan = ByModel({"gemini-3.8-flash": [refusal(status, words)], "gemini-3.7-flash": ["hello"]})
    out, took = DEN._run(fresh, plan)
    assert "error" not in out, out
    assert [m.split(":")[-1] for _k, m in plan.asked] == ["gemini-3.8-flash", "gemini-3.7-flash"]
    assert took < 5.0, took


@pytest.mark.parametrize("status, words", PLAN_WORDS)
def test_when_every_model_is_denied_to_every_key_the_reply_ends(fresh, status, words):
    plan = ByModel({"gemini-3.8-flash": [refusal(status, words)], "gemini-3.7-flash": [refusal(status, words)]})
    out, took = DEN._run(fresh, plan)
    assert isinstance(out.get("error"), DEN.Refusal), out
    assert len(plan.asked) == len(set(plan.asked)) == 2 * len(DEN.KEYS), plan.asked       # each key once on each model
    assert took < 8.0, took
