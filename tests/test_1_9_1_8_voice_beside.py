"""1.9.1.8 (the owner, 2026-12-29 12:11): his recording waited 28 s on one silent request and was lost, thirteen keys free.

The harness is the listening suite's own (``test_1_8_4_2_listen``); the silent request is a handler that sleeps."""
from __future__ import annotations

import threading
import time

import httpx
import pytest

from test_1_8_4_2_listen import K1, K2, Gemini, clip, host, listen_mod, make, model, overloaded  # noqa: F401
import test_1_8_4_0_voice as speech
from test_1_8_4_0_voice import host as speech_host  # noqa: F401

beside = listen_mod.beside
A, B = "gemini-a", "gemini-b"


class Slow(Gemini):
    """Answers as scripted, but the models named in ``silent`` say nothing for ``for_s``."""

    def __init__(self, silent=(), for_s=2.0, refuse=()):
        super().__init__()
        self.silent, self.for_s, self.refuse, self.models = silent, for_s, refuse, []

    def __call__(self, request):
        name = str(request.url).split("/models/")[1].split(":")[0]
        self.models.append(name)
        if name in self.silent:
            time.sleep(self.for_s)
        if name in self.refuse:
            self.asked.append(request.headers["x-goog-api-key"])
            made = overloaded()
            return made(request) if callable(made) else made
        return super().__call__(request)


def two(monkeypatch):
    monkeypatch.setattr(listen_mod, "_candidates", lambda m, base: [(m, listen_mod._identity(m, base)), (B, listen_mod._identity(B, base))])
    monkeypatch.setattr(listen_mod, "BESIDE_S", 0.2)


def test_a_silent_model_does_not_cost_the_recording(host, monkeypatch, tmp_path):
    two(monkeypatch)
    gemini, began = Slow(silent=(A,)), time.monotonic()
    out = make(monkeypatch, gemini).transcribe(clip(tmp_path), model=A)
    assert out["success"] and gemini.models[:2] == [A, B]
    assert time.monotonic() - began < 1.5, "it waited for the silent one"


def test_with_one_model_the_other_key_is_asked_beside_it(host, monkeypatch, tmp_path):
    monkeypatch.setattr(listen_mod, "BESIDE_S", 0.2)
    gemini = Slow(silent=(A,), for_s=0.6)
    out = make(monkeypatch, gemini).transcribe(clip(tmp_path), model=A)
    assert out["success"]
    time.sleep(0.8)
    assert sorted(gemini.asked) == sorted([K1, K2])


def test_an_overloaded_model_lets_the_next_of_the_list_go_first(host, monkeypatch, tmp_path):
    two(monkeypatch)
    gemini = Slow(refuse=(A,))
    out = make(monkeypatch, gemini).transcribe(clip(tmp_path), model=A)
    assert out["success"] and gemini.models == [A, B], "not a second key of the overloaded model"


def test_a_model_that_does_not_exist_does_not_cost_the_recording(host, monkeypatch, tmp_path):
    two(monkeypatch)

    class Gone(Gemini):
        def __call__(self, request):
            if f"/models/{A}:" in str(request.url):
                return httpx.Response(404, json={"error": {"code": 404, "status": "NOT_FOUND", "message": "no such model"}})
            return super().__call__(request)

    assert make(monkeypatch, Gone()).transcribe(clip(tmp_path), model=A)["success"]


def test_the_defaults_are_the_quick_ones():
    assert listen_mod.FALLBACK_MODEL == "gemini-3.5-flash-lite"
    assert listen_mod.voice.DEFAULT_MODEL == "gemini-3.8-flash-lite-tts"


# -- speaking ----------------------------------------------------------------------------------------------------------------

def test_a_silent_key_does_not_hold_the_sentence(speech_host, monkeypatch):
    voice, asked = speech.voice_mod, []
    monkeypatch.setattr(voice, "BESIDE_S", 0.2)

    def ask(base, model_, key, body, left, whole):
        asked.append(key)
        if len(asked) == 1:
            time.sleep(1.5)
        yield b"ab" * 100

    monkeypatch.setattr(voice, "_ask", ask)
    began = time.monotonic()
    assert b"".join(voice._speak("Oi", "Kore", speech.model())) == b"ab" * 100
    assert time.monotonic() - began < 1.2 and len(set(asked)) == 2, asked


def test_the_silent_key_that_ends_refused_rests_and_the_other_one_speaks(speech_host, monkeypatch):
    voice, asked, rested = speech.voice_mod, [], []
    monkeypatch.setattr(voice, "BESIDE_S", 0.1)
    monkeypatch.setattr(voice._facade().TRANSPORT, "_on_failure", lambda i, k, *a, **kw: (rested.append(k), ("rotate",))[1])

    def ask(base, model_, key, body, left, whole):
        asked.append(key)
        if len(asked) == 1:
            time.sleep(0.3)
            raise httpx.ReadTimeout("silent")
        time.sleep(0.5)
        yield b"ok"

    monkeypatch.setattr(voice, "_ask", ask)
    assert b"".join(voice._speak("Oi", "Kore", speech.model())) == b"ok"
    assert rested == asked[:1] and len(asked) == 2


# -- the race itself --------------------------------------------------------------------------------------------------------

def test_the_first_value_wins_and_the_late_one_is_handed_back():
    late, gate = [], threading.Event()

    def ask(one):
        if one == 1:
            gate.wait(2)
        return one

    tries = iter([1, 2])
    assert beside.first_answer(lambda out: next(tries, None), ask, 5, 0.1, unused=late.append) == 2
    gate.set()
    time.sleep(0.2)
    assert late == [1]


def test_nothing_left_and_late_are_told_apart():
    def refuse(_one):
        raise beside.Refused("no")

    tries = iter([1, 2])
    with pytest.raises(beside.NothingLeft) as none:
        beside.first_answer(lambda out: next(tries, None), refuse, 5, 1)
    assert str(none.value.last) == "no"
    with pytest.raises(beside.Late):
        beside.first_answer(lambda out: 1, lambda one: time.sleep(1), 0.2, 5)


def test_never_more_than_three_at_once():
    out, peak, lock = [0], [0], threading.Lock()

    def ask(_one):
        with lock:
            out[0] += 1
            peak[0] = max(peak[0], out[0])
        time.sleep(2.0)         # far past the 0.4 s: a machine that stops for 0.1 s changes nothing

    with pytest.raises(beside.Late):
        beside.first_answer(lambda _o: 1, ask, 0.4, 0.02)
    assert peak[0] == 3
