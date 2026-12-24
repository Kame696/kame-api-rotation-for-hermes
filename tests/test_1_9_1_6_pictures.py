"""1.9.1.6 (owner point 264, 2026-12-23: "computer use is very important"): a step of computer use carries pictures.

KAME measured a prompt by its characters, a picture by its encoded size: one screenshot of 250 kB counted as 85,000 tokens,
where a provider counts about 1,000 to 1,600. The number is compared with the size a model once refused as too long, so
after one such refusal every step with pictures was "too big" for that model, for good; and when that was so for every
model of the list the reply ended with KAME's own error, no request sent, and nothing told the host to compress.
Agent Zero's twin: test_v1_9_1_6_pictures.
"""
from __future__ import annotations

import base64

import pytest

from tests import test_1_9_0_7_denied_keys as DEN
from tests.test_1_9_1_6_review_of_the_walk import MAIN, NEXT, TOO_LONG, Steps, said

fresh = DEN.fresh
SHOT = "data:image/jpeg;base64," + base64.b64encode(bytes(250_000)).decode()
LONG = [{"role": "user", "content": "word " * 32_000}]                  # 40,000 tokens
SHORT = [{"role": "user", "content": "word " * 8_000}]                  # 10,000, after the host compressed


def shots(n):
    return [{"role": "tool", "content": [{"type": "text", "text": "the screen"},
                                         {"type": "image_url", "image_url": {"url": SHOT}}]} for _ in range(n)]


def reply(fresh, monkeypatch, plan, messages):
    monkeypatch.setattr(DEN, "KEYS", DEN.KEYS[:1])
    steps = Steps(plan)
    real = DEN.FakeCall.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        self.kwargs = {**self.kwargs, "messages": messages}
    monkeypatch.setattr(DEN.FakeCall, "__init__", init)
    out, _took = DEN._run(fresh, steps, budget_s=8.0)
    monkeypatch.setattr(DEN.FakeCall, "__init__", real)
    return out, [m for _k, m in steps.asked]


def test_after_one_too_long_refusal_a_step_with_pictures_still_asks_the_model(fresh, monkeypatch):
    out, asked = reply(fresh, monkeypatch, {MAIN: [TOO_LONG], NEXT: [TOO_LONG]}, LONG)
    assert "error" in out and sorted(set(asked)) == sorted({MAIN, NEXT})
    out, asked = reply(fresh, monkeypatch, {MAIN: ["hi"], NEXT: ["no"]}, SHORT + shots(5))
    assert "error" not in out and out["result"].choices[0].message.content == "hi", (out, asked)
    assert asked == [MAIN], "about 18,000 tokens with its five pictures, far under the 40,000 refused"


def test_a_size_never_ends_a_reply_nobody_was_asked_for(fresh, monkeypatch):
    reply(fresh, monkeypatch, {MAIN: [TOO_LONG], NEXT: [TOO_LONG]}, SHORT)
    out, asked = reply(fresh, monkeypatch, {MAIN: [TOO_LONG], NEXT: [TOO_LONG]}, LONG)
    assert asked, "the size is an estimate: with no model left it is the provider that says no"
    assert "maximum context length" in str(out["error"]), "its words are what makes Hermes compress"


def test_with_another_model_left_the_one_known_too_small_is_not_asked(fresh, monkeypatch):
    reply(fresh, monkeypatch, {MAIN: [TOO_LONG], NEXT: ["hi"]}, SHORT)
    out, asked = reply(fresh, monkeypatch, {MAIN: [TOO_LONG], NEXT: ["hi"]}, LONG)
    assert "error" not in out and asked == [NEXT]


@pytest.mark.parametrize("part", [
    {"type": "image_url", "image_url": {"url": SHOT}}, {"type": "input_image", "image_url": SHOT},
    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": SHOT.split(",")[1]}},
    {"inline_data": {"mime_type": "image/jpeg", "data": SHOT.split(",")[1]}},
    {"inlineData": {"mimeType": "image/jpeg", "data": SHOT.split(",")[1]}},
], ids=["chat", "responses", "anthropic", "gemini", "gemini wire"])
def test_a_picture_counts_as_a_picture_in_every_wire(fresh, part):
    T = DEN.transport
    text = {"messages": [{"role": "user", "content": [{"type": "text", "text": "x" * 4_000}, part]}]}
    assert 1_900 <= T._estimate_prompt_tokens(text) <= 3_000
    assert T._prompt_size(text)[1] > 80_000, "what is uploaded beside a request is still its bytes"


#: A model that cannot see, said with a 500 by the local servers (OpenRouter: 404). llama.cpp: tools/server/server-common.cpp and its issue
#: 33823 ("returns 500 instead of 400 for unsupported media input"); Ollama: its issue 10218.
BLIND = [said(500, "image input is not supported - hint: if this is unexpected, you may need to provide the mmproj"),
         said(500, "Failed to create new sequence: failed to process inputs: this model is missing data required for image input"),
         said(404, "No endpoints found that support image input")]


@pytest.mark.parametrize("blind", BLIND, ids=["llama.cpp", "ollama", "openrouter"])
def test_a_model_that_cannot_see_is_not_an_overloaded_one(fresh, monkeypatch, blind):
    out, asked = reply(fresh, monkeypatch, {MAIN: [blind], NEXT: [blind]}, SHORT + shots(1))
    assert asked == [MAIN, NEXT], "each model once: asking again changes nothing, and it was asked for ever"
    assert str(blind()) in str(out["error"]), "the provider's own words go back"
    out, asked = reply(fresh, monkeypatch, {MAIN: [blind], NEXT: ["hi"]}, SHORT + shots(1))
    assert "error" not in out and asked == [MAIN, NEXT]
    out, asked = reply(fresh, monkeypatch, {MAIN: ["hi"], NEXT: ["no"]}, SHORT)
    assert "error" not in out and asked == [MAIN], "with no picture it is asked first, as before"
