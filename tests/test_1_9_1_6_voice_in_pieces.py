"""1.9.1.6 (owner point 264, "has the voice a bottleneck?"): a sentence is heard as Google makes it, not when it is whole.

Measured live on 2026-12-23 (``research/1.9.1.6/voice_live.py``): the first sound after 0.7 s streamed against 2.8 s whole (3.5 s
for a long sentence). Google sends 126 to 265 pieces a sentence and Hermes' player holds 64 per sentence, so they are gathered."""
from __future__ import annotations

import base64
import json

import httpx
import pytest

from tests import test_1_8_4_0_voice as V
from tests.test_1_8_4_0_voice import host, make, model, ok, per_minute, refusal, K1, K2  # noqa: F401  (fixture by name)

HALF = 24_000                       # half a second of sound
SOUND = bytes(range(256)) * 375     # 96,000 bytes: two seconds


def event(pcm=b"", **more):
    parts = [{"inlineData": {"mimeType": "audio/l16; rate=24000; channels=1", "data": base64.b64encode(pcm).decode()}}] if pcm else []
    return b"data: " + json.dumps({"candidates": [{"content": {"parts": parts}}], **more}).encode() + b"\r\n\r\n"


class Wire(httpx.SyncByteStream):
    """The events of one answer, one by one; ``sent`` says how many left, an exception among them is raised."""

    def __init__(self, *events):
        self.events, self.sent, self.closed = events, 0, False

    def __iter__(self):
        for e in self.events:
            if isinstance(e, Exception):
                raise e
            self.sent += 1
            yield e

    def close(self):
        self.closed = True


def streamed(*events):
    wire = Wire(*events)
    answer = httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=wire)
    answer.wire = wire
    return answer


def pieces(sound, size=1920):
    return [event(sound[i:i + size]) for i in range(0, len(sound), size)]


def hear(provider, m, text="Hello."):
    return list(provider.stream(text, model=m, format="pcm"))


def test_the_first_sound_does_not_wait_for_the_whole_sentence(host, monkeypatch):
    answer = streamed(*pieces(SOUND), event())
    endpoint = V.Gemini({K1: [answer], K2: [answer]})
    sound = make(monkeypatch, endpoint).stream("Hello.", model=model(), format="pcm")
    first = next(sound)
    assert answer.wire.sent < len(answer.wire.events) / 2, "heard while the rest is still being made"
    assert first + b"".join(sound) == SOUND
    assert endpoint.requests[0].url.path.endswith(":streamGenerateContent") and "key=" not in str(endpoint.requests[0].url)


def test_the_pieces_fit_the_players_queue(host, monkeypatch):
    answer = streamed(*pieces(SOUND * 5))
    heard = hear(make(monkeypatch, V.Gemini({K1: [answer], K2: [answer]})), model())
    assert b"".join(heard) == SOUND * 5 and len(heard) <= 20
    assert all(len(p) >= HALF for p in heard[:-1]) and all(len(p) % 2 == 0 for p in heard)


def test_a_sentence_cut_halfway_goes_on_with_the_next_key(host, monkeypatch):
    cut = [*pieces(SOUND[:50_000 - 80]), httpx.ReadError("connection lost")]
    endpoint = V.Gemini({K1: [streamed(*cut)], K2: [streamed(*pieces(SOUND))]})
    endpoint.script[K2], endpoint.script[K1] = [streamed(*pieces(SOUND))], [streamed(*cut)]
    heard = hear(make(monkeypatch, endpoint), model())
    if endpoint.asked[0] == K2:
        pytest.skip("the whole answer was served first")
    assert endpoint.asked == [K1, K2] and b"".join(heard) == SOUND, "what was heard is not said again, nothing is missing"


@pytest.mark.parametrize("late", [False, True], ids=["as a status", "inside the stream"])
def test_a_refusal_before_the_first_sound_goes_to_the_next_key(host, monkeypatch, late):
    no = refusal(503, "The model is overloaded.", code="UNAVAILABLE")
    if late:
        no = streamed(b"data: " + no.content + b"\r\n\r\n")
    endpoint = V.Gemini({K1: [no], K2: [streamed(*pieces(SOUND))]})
    assert b"".join(hear(make(monkeypatch, endpoint), model())) == SOUND


def test_an_answer_with_no_sound_is_asked_in_another_frame(host, monkeypatch):
    silent, spoken = streamed(event(), event()), streamed(*pieces(SOUND))
    steps = [silent, spoken]
    endpoint = lambda request: steps.pop(0)  # noqa: E731
    assert b"".join(hear(make(monkeypatch, endpoint), model())) == SOUND and not steps


def test_a_gateway_that_does_not_stream_is_asked_whole(host, monkeypatch):
    asked = []

    def endpoint(request):
        asked.append(request.url.path.rsplit(":", 1)[-1])
        return refusal(404, "Not found", code="NOT_FOUND") if asked[-1].startswith("stream") else ok(SOUND)

    assert b"".join(hear(make(monkeypatch, endpoint), model())) == SOUND
    assert asked == ["streamGenerateContent", "generateContent"]


def test_stopping_in_the_middle_closes_the_request_and_blames_no_key(host, monkeypatch):
    m, answer = model(), streamed(*pieces(SOUND * 5))
    provider = make(monkeypatch, V.Gemini({K1: [answer], K2: [answer]}))
    sound = provider.stream("Hello.", model=m, format="pcm")
    next(sound)
    sound.close()
    assert answer.wire.closed and answer.wire.sent < len(answer.wire.events)
    keys, base = V.voice_mod._keys(), V.voice_mod._base_url()
    assert V.engine().select(V.voice_mod._identity(m, base), keys)[1] != "EXHAUSTED"
    assert V.engine().healthy_count(V.voice_mod._identity(m, base), keys) == len(keys)


def test_a_file_is_still_asked_whole(host, monkeypatch, tmp_path):
    endpoint = V.Gemini({K1: [ok(SOUND)], K2: [ok(SOUND)]})
    make(monkeypatch, endpoint).synthesize("Hello.", str(tmp_path / "a.wav"), model=model())
    assert [r.url.path.rsplit(":", 1)[-1] for r in endpoint.requests] == ["generateContent"]
