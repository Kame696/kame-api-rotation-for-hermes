"""1.9.1.7 in Hermes, through the real walk and transport (the core's own rules: test_1_9_1_7_never_silent.py).

His evening of 2026-12-24: every key's day over, then "overloaded" from every model of the list in the same reply. It sent
nothing for 19 minutes, and the first hour's end would have been its next request."""
from __future__ import annotations

from types import SimpleNamespace

from tests.test_1_9_1_5_walk_fan import (ENTRY, KEYS, MAIN, NEW, THE_RULE, Fan, GeminiSays, R, decide, fingerprint,  # noqa: F401
                                         free, fresh, run)
from tests.test_transport_1819 import IDENTITY, KEYS as THREE, _transport, clock  # noqa: F401

transport = R.transport
CHAIN = [ENTRY] + ["gemini:" + m for m in (NEW, "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash")]


def test_every_model_busy_after_every_day_over_the_reply_asks_on_and_is_answered(fresh, monkeypatch):
    monkeypatch.setattr(decide, "_race_leg", THE_RULE)
    monkeypatch.setattr(decide, "RETRY_CAP_S", 0.5)
    ldg = free(fresh)
    for entry in CHAIN:
        for k in KEYS:
            ldg.refused(decide.Refusal(decide.DAY_SPENT, entry, fingerprint(k), ldg.clock() - 60.0, free="*", limit=20,
                                       retry_after_s=36000.0), "old", "google")
            fresh.engine.mark(entry, k, False, 3600.0, "daily_quota", stated=True)
    call = Fan({m.split(":", 1)[1]: ("fast", 0.1) for m in CHAIN})
    real, busy = call._create, []

    def client_for(key, attempt):
        inner = real(key)

        def create(**request):
            if len(busy) < len(CHAIN):
                busy.append(request["model"])
                raise GeminiSays("The model is overloaded. Please try again later.", status=503)
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    call.client_for = client_for
    out, err, stuck, _started, _times = run(fresh, call, limit=15.0)
    assert not stuck and not err, (stuck, err, busy)
    assert sorted(busy) == sorted(m.split(":", 1)[1] for m in CHAIN), "each model said it once"
    assert R.shown(out).endswith(" here") and len(call.copies) == 1


def test_a_try_on_a_key_still_out_is_not_called_back_up(clock, monkeypatch):  # noqa: F811
    """After 90 s of a wait Hermes is told of it. The next request then said "back up after 3m", also when it only asked again
    a key whose day is over."""
    said = []
    monkeypatch.setattr(transport, "_NOTIFY", lambda message, *, kind="lifecycle": said.append(message) or True)
    t, call = _transport(clock), SimpleNamespace(status_owner=lambda: "x")
    for back in (False, True):
        for k in THREE:
            t.engine.mark(IDENTITY, k, back, 0.0 if back else 3600.0, "" if back else "daily_quota")
        call._kame_vigil = SimpleNamespace(done=lambda: said.append("back up after"))
        t._say_attempt(call, IDENTITY, THREE, 5)
        assert call._kame_vigil is None and ("back up after" in said) is back, (back, said)
