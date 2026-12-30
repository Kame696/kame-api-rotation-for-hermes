"""1.9.1.9: an answer that began and went silent does not wait for its own model alone.

The owner's Hermes, 2026-12-30 09:20:20, "oi": Hydrogen wrote "Oi!" and said nothing more. Cut at 45 s, its continuation was
asked of Hydrogen only, overloaded, for 154 s with six other models and every key free; the reply took 204 s. In five weeks of
his use 7 replies of 2,405 were cut after text, and 3 of them took more than 200 s. The rule was ours (1.9.0.7), never his:
with text on the screen the model did not change. Now its own model has ``CUT_OWN_S`` to go on, then the whole list is asked
to continue the text, as for any silent reply."""
from __future__ import annotations

import importlib
import types

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.h1901 import (  # noqa: F401
    G, G2, KEYS, SAME_ONLY, SeqCall, answer, busy, chunk, guard, run, settings, setup, silent, transport, visible_then_silent)

D = importlib.import_module(f"{R.PACKAGE}.core.decide")
stitch = importlib.import_module(f"{R.PACKAGE}.core.stitch")
for _name in ("voice", "state", "timings", "host_text", "core.classify", "core.kinds"):
    importlib.import_module(f"{R.PACKAGE}.{_name}")
SHIPPED = getattr(D, "CUT_OWN_S", None)
OWN = 2.6           # past the 2 s between two copies of one request on one model, so its own model is asked first


@pytest.fixture(autouse=True)
def _bounds(guard, monkeypatch):
    monkeypatch.setenv("KAME_ANSWER_QUIET_S", "0.5")
    monkeypatch.setattr(D, "CUT_OWN_S", OWN, raising=False)
    settings.forget()
    yield
    settings.forget()


class Asked(SeqCall):
    """Keeps the messages each request left with."""

    def client_for(self, key, attempt):
        made, asked = super().client_for(key, attempt), self.__dict__.setdefault("asked", [])
        create = made.chat.completions.create

        def seen(**request):
            asked.append((request.get("model"), list(request.get("messages") or [])))
            return create(**request)
        made.chat.completions.create = seen
        return made


def resumed():
    return [0.05, chunk("resumed "), chunk("done", finish="stop")]


@pytest.mark.parametrize("own", [silent, busy])
def test_another_model_continues_when_its_own_does_not(guard, tmp_path, own):
    setup(tmp_path, SAME_ONLY)
    call = Asked(by_model={G: [visible_then_silent("visible ")] + [own() for _ in range(9)], G2: [resumed()]}, keys=KEYS)
    res = run(guard, call, cap=14.0)
    assert res.err is None and not res.cut, (res.err, res.cut)
    assert res.shown == "visible resumed done", "nothing repeated, nothing lost"
    models = [m for m, _k, _s in call.opened]
    assert models[:2] == [G, G] and G2 in models, "its own model first"
    assert res.took < 0.5 + OWN + 2.5, res.took         # at once, not after the times of a silent first word
    asked = [messages for model, messages in call.asked if model == G2][0]
    assert asked[-2] == {"role": "assistant", "content": "visible"}
    assert asked[-1] == {"role": "user", "content": stitch.CONTINUE_INSTRUCTION}, "a shape every provider takes"


def test_its_own_model_keeps_the_answer_when_it_goes_on(guard, tmp_path):
    setup(tmp_path, SAME_ONLY)
    call = Asked(by_model={G: [visible_then_silent("visible "), resumed()], G2: [answer("other")]}, keys=KEYS)
    res = run(guard, call, cap=8.0)
    assert res.shown == "visible resumed done" and [m for m, _k, _s in call.opened] == [G, G]
    assert call.asked[-1][1][-1] == {"role": "assistant", "content": "visible"}, "asked as before"


@pytest.mark.parametrize("own, others", [(silent, 0), (busy, 1)], ids=["silent", "busy"])
def test_one_request_at_a_time_stays_so(guard, tmp_path, monkeypatch, own, others):
    """"Save requests": nothing is asked beside a request that is open; another model goes on once its own refused."""
    monkeypatch.setenv("KAME_HEDGE_MODE", "off")
    settings.forget()
    setup(tmp_path, SAME_ONLY)
    call = Asked(by_model={G: [visible_then_silent("visible ")] + [own() for _ in range(9)], G2: [resumed()]}, keys=KEYS)
    res = run(guard, call, cap=0.5 + OWN + 4.0)
    assert len([m for m, _k, _s in call.opened if m == G2]) == others
    if others:
        assert res.shown == "visible resumed done"


def test_never_switch_stays_on_its_model(guard, tmp_path, monkeypatch):
    monkeypatch.setenv("KAME_MODEL_SWITCH", "never")
    settings.forget()
    setup(tmp_path, SAME_ONLY)
    call = Asked(by_model={G: [visible_then_silent("visible ")] + [busy() for _ in range(9)], G2: [resumed()]}, keys=KEYS)
    run(guard, call, cap=0.5 + OWN + 4.0)
    assert {m for m, _k, _s in call.opened} == {G}


# --------------------------------------------------------------------------------------------- the rule itself (the core)
STATS = types.SimpleNamespace(first_word_q=lambda *a: None, warm=lambda *a: False)
A, B, C_ = "p:a", "p:b", "p:c"


def cut(turns=(0, 0, 0), patient=(), cross=True, leg=True, now=1000.0):
    """A reply cut after text ``A`` wrote, 60 s old, ``A`` asked again 6 s ago and silent."""
    clock = lambda: now  # noqa: E731
    ledger = D.Ledger(clock, clock)
    cands = [D.Candidate(entry=e, domain="d", keys=("k1", "k2", "k3"), main=(e == A), turn=t, patient=e in patient)
             for e, t in zip((A, B, C_), turns)]
    cs = D.CallState(conv="c", started_at=now - 60.0, seen=True, seen_entry=A, cross=cross)
    cs.turn_at = now - 60.0
    if leg:
        cs.legs = [D.Leg(A, "k1", D.LEAD, now - 6.0, domain="d")]
    return cs, cands, ledger, now


def ask(cs, cands, ledger, now, since=6.0):
    return D.others_go_on(cs, cands, ledger, STATS, now, now - since)


def test_after_its_time_the_next_of_the_list_is_asked_at_once():
    cs, *rest, now = cut()
    act = ask(cs, *rest, now)
    assert (act.do, act.entry) == ("send", B)
    assert not cs.seen and len(cs.legs) == 1, "its own request stays open; from here it is a silent reply as any other"
    assert ask(cs, *rest, now) is None, "once"


def test_a_reserve_is_not_the_first_to_be_asked():
    cs, *rest, now = cut(turns=(0, 1, 0))
    assert ask(cs, *rest, now).entry == C_
    assert (cs.turn, cs.turn_at) == (0, now), "the turns count from now, not from a reply a minute old"


@pytest.mark.parametrize("why, make, since", [
    ("its own time is not over", {}, OWN - 0.1),
    ("an account or a local model is never left for being slow", {"patient": (A,)}, 6.0),
    ("a route where no other model may be asked beside it", {"cross": False}, 6.0),
])
def test_it_stays_with_its_own_model(why, make, since):
    cs, *rest, now = cut(**make)
    assert ask(cs, *rest, now, since) is None and cs.seen, why


def test_it_stays_with_its_own_model_while_that_one_thinks():
    cs, *rest, now = cut()
    cs.legs[0].first_sign_at = now - 1.0
    assert ask(cs, *rest, now) is None and cs.seen


def test_a_list_of_one_model_keeps_its_own_clock():
    cs, cands, ledger, now = cut(leg=False)
    assert ask(cs, cands[:1], ledger, now) is None and cs.seen


def test_the_wait_for_its_own_model_is_the_one_before_a_reserve():
    assert SHIPPED == D.RESERVE_S == 5.0
