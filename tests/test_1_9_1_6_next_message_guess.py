"""1.9.1.6: Hermes' guess of the next message is a background job, not the chat.

Hermes (1.0.8 and 1.1.0, ``agent/prompt_suggestion.py``) sends one extra request after a finished reply, on the
chat's own model, to show a suggestion as ghost text, and drops it after 15 s. It goes through a copy of the
chat's agent, without the marker of an auxiliary call, so KAME gave it the chat's walk. The owner's real Hermes,
2026-12-21 12:53:53: 8 requests in 15 s on his best model, 7 keys put to rest, no suggestion; 13:06:02: 12
requests. Both just before his next message. Nobody waits for a guess: 3 requests at most and no waiting.
"""
import sys
import types
from types import SimpleNamespace

import pytest

import test_1_8_2_6_events_split as split
import test_1_8_2_9_aux_budget as budget_tests

facade, transport, events = split.facade, split.transport, split.events

PROMPT = ("Predict the next message the user will type in this chat, in their own voice. "
          "Reply with only that message: one line of 2 to 12 words, no quotes, no tools. "
          "Reply NONE only if there is no plausible follow-up.")
MODEL = "gemini-helium"


@pytest.fixture()
def host(monkeypatch):
    """``agent.prompt_suggestion`` as a running Hermes has it once a reply of a chat with a composer ended."""
    module = types.ModuleType("agent.prompt_suggestion")
    module.PROMPT, module.TASK = PROMPT, "prompt_suggestion"
    if "agent" not in sys.modules:
        monkeypatch.setitem(sys.modules, "agent", types.ModuleType("agent"))
    monkeypatch.setitem(sys.modules, "agent.prompt_suggestion", module)
    return module


def _call(**request):
    client = SimpleNamespace(_kame_provider="gemini", _kame_keys=split._FakeKeys(), _kame_main_model=MODEL,
                             _kame_is_aux_client=False, _kame_aux_task="")
    return facade._FacadeCall(client, {"model": MODEL, **request})


HISTORY = [{"role": "system", "content": "s"}, {"role": "user", "content": "oi"},
           {"role": "assistant", "content": "Oi!"}]


@pytest.mark.parametrize("request_", [
    {"messages": HISTORY + [{"role": "user", "content": PROMPT}]},
    {"messages": HISTORY + [{"role": "user", "content": [{"type": "text", "text": PROMPT}]}]},
    {"messages": HISTORY + [{"role": "user", "content": "[Thu 09:20] " + PROMPT}]},
    {"input": [{"role": "user", "content": [{"type": "input_text", "text": PROMPT}]}]},
    {"input": [{"role": "user", "content": PROMPT}, {"type": "configuration_update", "reasoning": {"effort": "low"}}]},
], ids=["text", "parts", "with a time in front", "responses", "responses with an effort item"])
def test_the_guess_is_a_background_job(host, request_):
    call = _call(**request_)
    assert (call.channel, call.task, call.task_known) == ("secondary", "prompt_suggestion", True)


@pytest.mark.parametrize("request_", [
    {"messages": HISTORY + [{"role": "user", "content": "e agora?"}]},
    {"messages": HISTORY + [{"role": "user", "content": PROMPT}, {"role": "assistant", "content": "x"},
                            {"role": "user", "content": "e agora?"}]},
    {"messages": HISTORY + [{"role": "assistant", "content": None, "tool_calls": []},
                            {"role": "tool", "content": PROMPT}]},
    {"messages": []}, {}, {"messages": None}, {"messages": ["x", 3, None]}, {"input": PROMPT},
], ids=["a question", "the guess is in the past", "a tool read this text", "empty", "none given", "None",
        "not messages", "a bare text"])
def test_everything_else_stays_the_chat(host, request_):
    assert (_call(**request_).channel, _call(**request_).task) == ("main", "chat")


def test_a_hermes_without_the_feature_or_with_another_shape_changes_nothing(monkeypatch):
    monkeypatch.delitem(sys.modules, "agent.prompt_suggestion", raising=False)
    messages = HISTORY + [{"role": "user", "content": PROMPT}]
    assert _call(messages=messages).channel == "main"
    for odd in (None, "", "   ", 7, ["x"]):
        monkeypatch.setitem(sys.modules, "agent.prompt_suggestion", SimpleNamespace(PROMPT=odd))
        assert _call(messages=messages).channel == "main", odd
        assert _call(messages=HISTORY + [{"role": "user", "content": ""}]).channel == "main", odd


def test_the_marker_of_an_auxiliary_call_wins(host):
    with split._HermesAuxModule() as hermes:
        token = hermes.scope("compression")
        try:
            call = _call(messages=HISTORY + [{"role": "user", "content": PROMPT}])
        finally:
            hermes.var.reset(token)
    assert call.task == "compression"


def test_it_may_spend_three_requests_and_never_wait():
    limits = split.importlib.import_module("hermes_kame_api_rotation.core.aux_budget")
    b = limits.budget_for("prompt_suggestion", True, 600, 0.0)
    assert (b.klass, b.max_requests, b.may_wait) == ("cosmetic", 3, False)
    assert limits.budget_for("prompt_suggestion", False, 600, 0.0).klass == "important"      # a guessed name never is


from test_1_8_2_9_aux_budget import fresh  # noqa: E402,F401 - the fixture of the same walk


def test_the_owner_s_minute_of_12_21_costs_three_requests_not_twelve(fresh):  # noqa: F811
    """Every key of the best model answers 503, as at 12:53:55-12:54:04 and 13:06:04-13:06:08."""
    plan = budget_tests.Plan([budget_tests.busy() for _ in range(12)], fresh.clock, spend=1.2)
    guess = budget_tests.FakeCall(plan, channel="secondary", task="prompt_suggestion", task_known=True)
    began = fresh.clock.now
    with pytest.raises(Exception):
        fresh.complete(guess)
    assert len(plan.asked) <= 3
    assert fresh.clock.now - began < 15.0, "it ends before Hermes' own 15 s, and never waits for a key"


def test_the_panel_says_what_it_is():
    source = open(split.PLUGIN_JS, encoding="utf-8").read()
    assert "prompt_suggestion: 'Guessing your next message'" in source
