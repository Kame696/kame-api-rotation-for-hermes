"""1.9.1.9: a recording is not lost to the silence of the models behind the quick one (both ports; Agent Zero:
``test_v1_9_1_9_voice_quick_again.py``).

The owner's Agent Zero, 2026-12-30 08:53:47, a Google storm: the quick model refused once, in under a second; the next three
models said nothing, held the three places, and nothing more was asked for 15 s. The recording was lost at 30 s with 13 keys of
the quick model never asked; the same sentence took it 1.6 s a minute later."""
from __future__ import annotations

import itertools
import time

import pytest

from test_1_8_4_2_listen import clip, host, listen_mod, make  # noqa: F401
from test_1_9_1_8_voice_beside import Slow

QUICK, REST = "", []
_names = (f"gemini-voice-test-{n}" for n in itertools.count())


@pytest.fixture(autouse=True)
def names(monkeypatch):
    """Models of this test alone: a key that refused in one test (of any file) still rests in the next."""
    monkeypatch.setitem(globals(), "QUICK", next(_names))
    monkeypatch.setitem(globals(), "REST", [next(_names) for _ in range(3)])


class Storm(Slow):
    """``QUICK`` refuses its first ``busy`` requests and answers after them."""

    def __init__(self, busy, silent=(), for_s=2.0):
        super().__init__(silent=silent, for_s=for_s)
        self.left = busy

    def __call__(self, request):
        name = str(request.url).split("/models/")[1].split(":")[0]
        self.refuse = (QUICK,) if name == QUICK and self.left > 0 else ()
        self.left -= name == QUICK
        return super().__call__(request)


def heard(monkeypatch, tmp_path, gemini):
    monkeypatch.setattr(listen_mod, "_candidates", lambda m, base: [(name, listen_mod._identity(name, base)) for name in [m, *REST]])
    monkeypatch.setattr(listen_mod, "BESIDE_S", 0.2)
    began = time.monotonic()
    out = make(monkeypatch, gemini).transcribe(clip(tmp_path), model=QUICK)
    return out["success"], time.monotonic() - began


def test_the_quick_model_is_asked_again_beside_a_silent_one(host, monkeypatch, tmp_path):
    gemini = Storm(busy=1, silent=REST)
    success, took = heard(monkeypatch, tmp_path, gemini)
    assert success and gemini.models == [QUICK, REST[0], QUICK] and took < 1.5
    assert len(set(gemini.asked)) == 2, "on another key"


def test_an_overloaded_quick_model_does_not_take_every_turn(host, monkeypatch, tmp_path):
    gemini = Storm(busy=9, silent=REST[:2])
    success, _took = heard(monkeypatch, tmp_path, gemini)
    assert success and gemini.models == [QUICK, REST[0], QUICK, REST[1], REST[2]]


def test_three_silent_models_do_not_stop_the_asking(host, monkeypatch, tmp_path):
    gemini = Storm(busy=0, silent=[QUICK, *REST[:2]])
    success, took = heard(monkeypatch, tmp_path, gemini)
    assert success and gemini.models == [QUICK, *REST] and took < 1.8


def test_the_places_of_one_recording_are_the_same_in_both_ports():
    """Five at 4.9 s each fill its 30 s; more would only spend keys."""
    assert listen_mod.MOST_OUT == 5
