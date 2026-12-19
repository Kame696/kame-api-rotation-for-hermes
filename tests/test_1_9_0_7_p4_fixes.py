"""1.9.0.7 P4 review (audit/2026-11-30-p4-review.md), findings 1-4: rules the Agent Zero port kept and the Hermes walk
had lost. Each test is the promise of an old test whose mechanism 1.9.0.7 deleted, written against the walk.

1. "Never switch" / "ignore my fallback list": the reply stays on its own model (1.8.3.1).
2. Speed "Saver" (hedge_mode off, hedging_disabled) opens nothing beside a reply; hedge_max_legs caps the open ones.
3. A key or account refusal never leaves a reply waiting with nothing to ask (one key, a 401: asked again after its
   rest; a key the provider says is not a key: its error goes back at once).
4. Text on the screen and its model answers 503: asked again on the one-model clock (15 s), not the list's (60 s).
"""
from __future__ import annotations

import time

import pytest

from tests import test_1_9_0_7_walk_stream as W
from tests.test_1_9_0_7_walk_stream import fresh  # noqa: F401  (the fixture, used by name)

R, decide, walk_mod, chain_mod, settings = W.R, W.decide, W.walk_mod, W.chain_mod, W.settings
MAIN = "gemini:gemini-4-hydrogen"


class Keyed(W.Owner):
    """``W.Owner`` plus ("401",) a bare 401, ("401once", delay) a 401 on the first ask then an answer, ("notakey",)
    Google's "API key not valid" 400."""

    def _create(self, key):
        inner = super()._create(key)
        real = inner.chat.completions.create

        def create(**request):
            model = request.get("model")
            how = self.script.get((model, key)) or self.script.get(model) or ()
            if how and how[0] in ("401", "401once", "notakey"):
                with self.lock:
                    n = 1 + sum(1 for _t, m, _k in self.asked if m == model)
                if how[0] == "401once" and n > 1:
                    self.script[model] = ("fast", how[1])
                    return real(**request)
                with self.lock:
                    self.asked.append((time.monotonic(), model, key))
                if how[0] == "notakey":
                    exc = R.Refusal(400, "API key not valid. Please pass a valid API key.")
                    exc.body = {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                          "message": "API key not valid. Please pass a valid API key."}}
                    raise exc
                raise R.Refusal(401, "Unauthorized")
            return real(**request)
        inner.chat.completions.create = create
        return inner


def _only_main(tmp_path):
    (tmp_path / "config.yaml").write_text("model:\n  provider: gemini\n  default: gemini-4-hydrogen\n",
                                          encoding="utf-8")
    chain_mod.forget()


def _stop(call, th_alive):
    call.closed = True
    time.sleep(0.6)


# --- 1. never switch ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("env", [("KAME_MODEL_SWITCH", "never"), ("KAME_NO_MODEL_FALLBACK", "1")],
                         ids=["model_switch never", "ignore my fallback list"])
def test_never_switch_keeps_a_busy_reply_on_its_own_model(fresh, monkeypatch, env):
    monkeypatch.setenv(*env)
    settings.forget()
    call = W.Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _ = W.run(fresh, call, limit=3.0)
    _stop(call, stuck)
    assert call.models() and set(call.models()) == {"gemini-4-hydrogen"}, call.models()


def test_never_switch_builds_one_candidate(fresh, monkeypatch):
    monkeypatch.setenv("KAME_MODEL_SWITCH", "never")
    settings.forget()
    w = walk_mod.Walk(fresh, W.Owner({}), stream=True, identity=MAIN, keys=W.KEYS[:2])
    assert w.order == [MAIN], w.order
    monkeypatch.delenv("KAME_MODEL_SWITCH")
    settings.forget()
    assert len(walk_mod.Walk(fresh, W.Owner({}), stream=True, identity=MAIN, keys=W.KEYS[:2]).order) == 5


# --- 2. Saver and the cap ----------------------------------------------------------------------------------------
@pytest.fixture()
def quick_legs(monkeypatch):
    monkeypatch.setattr(decide, "COLD_LEG_S", 0.3)
    monkeypatch.setattr(decide, "COLD_LEG_REASONING_S", 0.3)
    monkeypatch.setattr(decide, "COLD_LATE_S", 0.3)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.1)


@pytest.mark.parametrize("env,beside", [(None, True), (("KAME_HEDGE_MODE", "off"), False),
                                        (("KAME_HEDGING_DISABLED", "1"), False), (("KAME_HEDGE_MAX_LEGS", "1"), False)],
                         ids=["stock races", "Saver", "hedging disabled", "one request at a time"])
def test_saver_opens_nothing_beside_a_silent_reply(fresh, monkeypatch, quick_legs, env, beside):
    if env:
        monkeypatch.setenv(*env)
    settings.forget()
    call = W.Owner({"gemini-4-hydrogen": ("silent", 1.5), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _ = W.run(fresh, call, limit=10.0)
    assert not stuck and not err, err
    if beside:
        assert "gemini-3.8-flash" in call.models(), "the stock setting races a silent reply (the test's control)"
    else:
        assert call.models() == ["gemini-4-hydrogen"], call.models()
        assert R.shown(out) == "late"


# --- 3. a refused key never leaves the reply with nothing to ask -------------------------------------------------
def test_one_key_refused_once_is_asked_again_after_its_rest(fresh, tmp_path):
    _only_main(tmp_path)
    call = Keyed({"gemini-4-hydrogen": ("401once", 0.05)})
    call._keys = W.KEYS[:1]
    out, err, stuck, _s, _ = W.run(fresh, call, limit=120.0)
    if stuck:
        _stop(call, stuck)
    assert not stuck, "a one-key user's 401 must not leave the reply waiting with nothing to ask"
    assert not err, err
    assert R.shown(out) == "gemini-4-hydrogen here" and len(call.asked) == 2, call.asked


def test_one_key_the_provider_says_is_not_a_key_ends_with_its_error(fresh, tmp_path):
    _only_main(tmp_path)
    call = Keyed({"gemini-4-hydrogen": ("notakey",)})
    call._keys = W.KEYS[:1]
    out, err, stuck, started, _ = W.run(fresh, call, limit=20.0)
    if stuck:
        _stop(call, stuck)
    assert not stuck, "a key retired on the provider's own words: nothing can answer, the error goes back"
    assert err and "API key not valid" in str(err[0]), err
    assert len(call.asked) == 1, call.asked


# --- 4. a 503 after text: the one-model clock --------------------------------------------------------------------
def test_a_503_after_text_waits_the_one_model_clock(fresh):
    w = walk_mod.Walk(fresh, W.Owner({}), stream=True, identity=MAIN, keys=W.KEYS[:2])
    assert len(w.order) == 5
    now = w.clock()
    e = w.entries[MAIN]
    w.cs.seen, w.cs.seen_entry = True, MAIN
    r = decide.Refusal(decide.MODEL_BUSY, MAIN, e.fps[0], now)
    w.ledger.refused(r, w.cs.conv, e.domain, pool_size=2)
    w.cs.refused(r)
    w._refresh_bad(now)
    # 1.9.1.5 (decisions/0011, rule 7): it was serving when this first 503 came, so it is asked again at once; with half
    # an answer on the screen the one-model clock bought nothing. The clock is the second refusal's.
    act = decide.next_action(w.cs, w._core_cands(), w.ledger, w.stats, now)
    assert (act.do, act.entry) == ("send", MAIN), act
    r = decide.Refusal(decide.MODEL_BUSY, MAIN, e.fps[1], now)
    w.ledger.refused(r, w.cs.conv, e.domain, pool_size=2)
    w.cs.refused(r)
    act = decide.next_action(w.cs, w._core_cands(), w.ledger, w.stats, now)
    assert act.do == "wait" and act.until is not None, act
    assert act.until - now <= decide.ONLY_RETRY_S[0] + 0.5, f"waits {act.until - now:.1f}s, not the one-model 15 s"
