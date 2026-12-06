"""1.9.0.7: a leg's or probe's refusal belongs to that leg - its own entry and its own key, never the call's lead.

The owner's data (orchestrator, 2026-11-30): Google's daily quota is per model. The 116 daily 429s that 1.9.0.6
recorded under gemini-3.5-flash naming gemini-3.6-flash (38 under 3.7 naming 3.8) were a probe or race leg on the
previous model of the list, refused, and recorded - with a one-hour rest - under the call's own model and the
primary's key. In the walk every refusal is read with the leg's entry and key (``Walk._refused``): the core's ledger,
the carousel's rest and the ``calls.jsonl`` row all name the leg."""
from __future__ import annotations

import importlib

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_calls_every_leg import home, rows  # noqa: F401
from tests.test_1_9_0_7_walk_stream import GOOGLE, KEYS, Owner, run

decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
fingerprint = R.carousel_mod.fingerprint

LIST = """\
model:
  provider: gemini
  default: gemini-3.6-flash
fallback_providers:
  - provider: gemini
    model: gemini-3.5-flash
"""
P36, P35 = "gemini:gemini-3.6-flash", "gemini:gemini-3.5-flash"


def test_a_probe_refused_for_the_day_is_recorded_on_its_own_model_and_key(home, monkeypatch):
    t, tmp = home
    (tmp / "config.yaml").write_text(LIST, encoding="utf-8")
    chain_mod.forget()
    R.settings.forget()
    for name, value in (("PROBE_S", (0.05, 60.0, 120.0, 240.0, 480.0)), ("MIN_COPY_GAP_S", 0.1)):
        monkeypatch.setattr(decide, name, value)
    ldg = t.ledger_store.ledger()
    ldg.refused(decide.Refusal(decide.MODEL_BUSY, P36, "x"), "c", GOOGLE)     # 3.6 busy: the reply leads on 3.5
    call = Owner({"gemini-3.6-flash": ("daily", "gemini-3.6-flash"), "gemini-3.5-flash": ("fast", 1.0)},
                 main="gemini-3.6-flash")
    out, err, stuck, _s, _ = run(t, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.5-flash here"
    asked = [(m, k) for _t, m, k in call.asked]
    lead_key = next(k for m, k in asked if m == "gemini-3.5-flash")
    probe_key = next(k for m, k in asked if m == "gemini-3.6-flash")
    assert asked[0][0] == "gemini-3.5-flash" and probe_key != lead_key, asked

    mine = [r for r in rows() if r.get("call_id") == call._kame_call_id]
    refused = [r for r in mine if r.get("leg_outcome") == decide.DAY_SPENT]
    assert len(refused) == 1, mine
    row = refused[0]
    assert row["entry"] == P36 and row["identity"] == P36 and row["key"] == fingerprint(probe_key), row
    assert row["role"] == decide.PROBE, row
    assert not [r for r in mine if r.get("identity") == P35 and r.get("outcome") == "rotate"], mine

    # the core: the day is the probe key's, on 3.6's bucket; the lead's key keeps every day it had
    assert ldg.spent(fingerprint(probe_key), ldg.bucket_of(P36))
    assert not ldg.spent(fingerprint(lead_key), ldg.bucket_of(P36))
    assert not ldg.spent(fingerprint(lead_key), ldg.bucket_of(P35))
    # the carousel: only the probe's key rests, and only on 3.6
    assert t.engine.next_recovery_seconds(P36, [probe_key]) > 0
    assert not t.engine.next_recovery_seconds(P35, [lead_key])
    assert not t.engine.next_recovery_seconds(P36, [lead_key])
