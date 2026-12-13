"""1.9.1.0 defect D (owner point 112): a model counts its provider's keys, not only the ones it has used."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_every_model_counts_the_providers_keys():
    script = Path(__file__).with_name("ui_key_count_1910.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


# -- the snapshot itself (owner, 2026-12-13: "some screens did not say 14"): every screen reads the pools, so a pool
# holds every key of its provider, the ones it has not used yet as ready, each physical key counted once ------------
import importlib  # noqa: E402
import importlib.util  # noqa: E402
import sys  # noqa: E402

_PLUGIN = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
_PKG = "kame_key_count_under_test"


def _pkg(name):
    if _PKG not in sys.modules:
        spec = importlib.util.spec_from_file_location(_PKG, _PLUGIN / "__init__.py",
                                                      submodule_search_locations=[str(_PLUGIN)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[_PKG] = module
        spec.loader.exec_module(module)
    return importlib.import_module(f"{_PKG}.{name}")


def _row(identity, fps, code="r"):
    states = [[fp, code, None, ""] for fp in fps]
    healthy = sum(1 for s in states if s[1] == "r")
    return {"identity": identity, "key_states": states, "in_flight": 0, "keys": len(states), "healthy": healthy,
            "resting": len(states) - healthy, "soonest_s": None, "invalid": 0, "retired": 0}


def test_every_pool_holds_every_key_of_its_provider(monkeypatch):
    S, F, C = _pkg("state"), _pkg("facade"), _pkg("core.carousel")
    keys = [f"secret-{i}" for i in range(14)]
    fps = [C.fingerprint(k) for k in keys]
    monkeypatch.setattr(F, "SEEN_POOLS", {})
    F._note_shape("gemini", [object()], keys)
    assert F.SEEN_POOLS["gemini"]["fps"] == sorted(fps)               # fingerprints only, never a key
    assert not any(k in repr(F.SEEN_POOLS) for k in keys)
    rows = [_row("gemini:gemini-4-hydrogen:global", fps[:11]), _row("gemini:gemini-3.6-flash:global", fps[:3], "s"),
            _row("other:model", ["key:aaaaaa"])]
    out = S._with_unused_keys(rows)
    hyd, m36, other = out
    assert (hyd["keys"], hyd["healthy"]) == (14, 14)
    assert (m36["keys"], m36["healthy"], m36["resting"]) == (14, 11, 3)    # its three resting keys stay resting
    assert sorted(s[0] for s in hyd["key_states"]) == sorted(fps)
    assert (other["keys"], other["healthy"]) == (1, 1)                     # a provider never seen: as it was
    totals = S._totals(out)
    assert (totals["physical_keys"], totals["physical_ready"]) == (15, 15)


def test_quota_is_per_model_but_a_refused_credential_is_the_whole_key(monkeypatch):
    """RULES F1/F2/F6: a key's day spent on one model leaves it ready on a model it has not used; a key refused as a
    credential (x) or out of rotation (o) is so on every model."""
    S, F, C = _pkg("state"), _pkg("facade"), _pkg("core.carousel")
    fps = [C.fingerprint(f"secret-{i}") for i in range(4)]
    monkeypatch.setattr(F, "SEEN_POOLS", {})
    F._note_shape("gemini", [object()], [f"secret-{i}" for i in range(4)])
    used = _row("gemini:gemini-3.6-flash:global", fps[:3])
    used["key_states"][0][1] = "d"                     # its day on 3.6 is spent
    used["key_states"][1][1] = "x"                     # refused as a credential
    used["key_states"][2][1] = "o"                     # out of rotation
    other = _row("gemini:gemini-4-hydrogen:global", [fps[3]])
    _m36, hyd = S._with_unused_keys([used, other])
    codes = {s[0]: s[1] for s in hyd["key_states"]}
    assert codes == {fps[0]: "r", fps[1]: "x", fps[2]: "o", fps[3]: "r"}
    assert (hyd["keys"], hyd["healthy"], hyd["resting"]) == (4, 2, 2)
