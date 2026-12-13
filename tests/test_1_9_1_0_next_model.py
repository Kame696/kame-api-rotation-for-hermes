"""1.9.1.0 defect E (owner point 112): the menu said which model the next reply goes to by a guess of its own.

His window, 2026-12-13 07:48: "Ready, next reply: gemini-3.8-flash" while the reply went to gemini-3.6-flash, and at
07:47 "Ready - nothing has been asked yet" after about 100 replies. The menu took the first list model whose busy
window had passed; a busy model whose probe is due still reads busy to the core (it is only probed, R6), and the core
also skips models for other reasons (every key resting, a slow main, a sick rate).

Now the transport keeps the chat lane's last candidates and publishes the core's own first usable model
(``decide.next_lead``, over ``rank``) as ``next_model``; a busy model is published with ``marked`` while the core still holds it busy.
"""
from __future__ import annotations

from decide_under_test import D, GOOGLE, H, M36, M37, M38, FakeStats, ledger, owner


def _next():
    return D.next_lead


def test_a_busy_model_whose_probe_is_due_is_not_the_next_reply():
    """His 07:48: hydrogen and 3.8 marked busy, their probes due; 3.7's every key resting; the core leads on 3.6."""
    ldg, clk = ledger()
    for e in (H, M38):
        ldg.refused(D.Refusal(D.MODEL_BUSY, e, "k00", clk()), "night", GOOGLE)
    for k in [f"k{i:02d}" for i in range(15)]:
        ldg.refused(D.Refusal(D.MINUTE_SPENT, M37, k, clk(), retry_after_s=3600.0), "night", GOOGLE)
    clk.advance(600.0)
    assert ldg.model_state(H)["state"] == "busy"
    assert _next()(owner(), ldg, FakeStats(), clk()) == M36


def test_with_nothing_marked_the_main_is_next():
    ldg, clk = ledger()
    assert _next()(owner(), ldg, FakeStats(), clk()) == H


def test_no_candidates_known_yet_says_nothing():
    ldg, clk = ledger()
    assert _next()([], ldg, FakeStats(), clk()) is None


# -- the transport and the panel's state: what the core says reaches the menu -----------------------------------------
import importlib.util  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
from types import SimpleNamespace  # noqa: E402

_PLUGIN = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
_PKG = "kame_next_model_under_test"


def _pkg(name):
    if _PKG not in sys.modules:
        spec = importlib.util.spec_from_file_location(_PKG, _PLUGIN / "__init__.py",
                                                      submodule_search_locations=[str(_PLUGIN)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[_PKG] = module
        spec.loader.exec_module(module)
    return importlib.import_module(f"{_PKG}.{name}")


def test_the_transport_publishes_the_cores_next_model_and_the_state_carries_it():
    T, S = _pkg("transport"), _pkg("state")
    ldg, clk = ledger()
    ldg.refused(D.Refusal(D.MODEL_BUSY, H, "k00", clk()), "night", GOOGLE)
    clk.advance(600.0)
    binding = SimpleNamespace()
    assert T.KameTransport.next_model_view(binding) is None                     # before the first chat call
    T.KameTransport.note_chat_cands(binding, owner(), FakeStats(), ldg)
    binding.next_model_view = lambda: T.KameTransport.next_model_view(binding)
    assert S._next_model(binding) != H                                          # the busy main is only probed
    assert S._next_model(binding) is not None
    assert S._next_model(SimpleNamespace()) is None
