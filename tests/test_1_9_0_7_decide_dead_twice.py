"""1.9.0.7 STATE 73: a model whose requests die silent twice is left for the list.

Live 2026-12-01: Google left requests silent for 90 s on every model. Agent Zero's never_stop A3 case showed the
reply asking the silent main model again after every key rest for an hour while the list model was back.
The first dead request still moves the key (decide table); a second one on the same model within DEAD_TWICE_S
counts as the model's busy sign, so the walk moves to the next model and the main one is asked again on PROBE_S.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "kame_decide_dead_twice", HERE.parent / "hermes-kame-api-rotation" / "core" / "decide.py")
D = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = D
_spec.loader.exec_module(D)

GOOGLE = "generativelanguage.googleapis.com"
H, M38 = "gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_one_dead_request_rests_the_key_only():
    clk = Clock()
    ldg = D.Ledger(clk, lambda: clk())
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k00", clk()), "c", GOOGLE, pool_size=15)
    assert ldg.model_state(H)["probe_due"] is None


def test_a_second_dead_request_on_the_model_makes_it_busy_and_a_reset_forgets_it():
    clk = Clock()
    ldg = D.Ledger(clk, lambda: clk())
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k00", clk()), "c", GOOGLE, pool_size=15)
    clk.t += 120.0
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k01", clk()), "c", GOOGLE, pool_size=15)
    assert ldg.model_state(H)["probe_due"] == clk() + D.PROBE_S[0]
    assert ldg.model_state(M38)["probe_due"] is None          # another model is untouched
    ldg.clear_pool()
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k02", clk()), "c", GOOGLE, pool_size=15)
    assert ldg.model_state(H)["probe_due"] is None


def test_two_dead_requests_far_apart_are_not_a_busy_sign():
    clk = Clock()
    ldg = D.Ledger(clk, lambda: clk())
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k00", clk()), "c", GOOGLE, pool_size=15)
    clk.t += D.DEAD_TWICE_S + 1.0
    ldg.refused(D.Refusal(D.DEAD_CONNECTION, H, "k01", clk()), "c", GOOGLE, pool_size=15)
    assert ldg.model_state(H)["probe_due"] is None
