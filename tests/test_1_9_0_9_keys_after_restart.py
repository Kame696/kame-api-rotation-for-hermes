"""1.9.0.9: the page knows his keys right after a restart, before any call.

Found in his real Hermes 1.0.0 on 2026-12-11, 20:10: after Hermes restarted (its update restarts it), the page said
"0 of 0 keys ready" and opened on "Getting started - paste several keys", while the snapshot it read already said
`credentials.providers = [{provider: gemini, keys: 14, rows: 14, benched: 0}]`. Two readers ignored that card:
`first_run` was "no pool row yet" (since 1.1.1) and the header counted only pools a call had touched (1.8.4.0).
Pre-existing; the host update only made it visible. The owner's words: "deu até problema para detectar quantas keys".

The node half (the header's `oneCount`) is in tests/ui_1840.mjs; this file runs it too.
"""

from __future__ import annotations

import importlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = ROOT / "hermes-kame-api-rotation"
PACKAGE = "kame_1909_keys_restart_under_test"


def _load_package():
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]
    spec = importlib.util.spec_from_file_location(
        PACKAGE, PLUGIN_DIR / "__init__.py", submodule_search_locations=[str(PLUGIN_DIR)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_load_package()
carousel = importlib.import_module(f"{PACKAGE}.core.carousel")
state = importlib.import_module(f"{PACKAGE}.state")

# his pool as the binding saw it at 20:10 (numbers only, as the binding records them)
HIS_POOL = {"gemini": {"provider": "gemini", "rows": 14, "keys": 14, "benched": 0, "origin": "manual", "split": False}}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    carousel.ENGINE.forget()
    state.clear()
    monkeypatch.setattr(state, "_pool_binding", None, raising=False)
    yield
    carousel.ENGINE.forget()
    state.clear()


def _binding(seen):
    return SimpleNamespace(installed=True, seen_pools=seen, splitting_multikey=True, guarding_current=True)


def test_a_restart_with_his_14_keys_is_not_a_first_run(monkeypatch):
    monkeypatch.setattr(state, "_pool_binding", _binding(HIS_POOL), raising=False)
    snap = state.snapshot(binding=None)
    assert snap["pools"] == []
    assert snap["credentials"]["providers"][0]["keys"] == 14
    assert snap["first_run"] is False


def test_a_fresh_install_with_no_key_seen_is_still_a_first_run(monkeypatch):
    monkeypatch.setattr(state, "_pool_binding", _binding({}), raising=False)
    assert state.snapshot(binding=None)["first_run"] is True
    monkeypatch.setattr(state, "_pool_binding", None, raising=False)
    assert state.snapshot(binding=None)["first_run"] is True


def test_the_header_counts_his_keys_before_any_call():
    out = subprocess.run(["node", str(ROOT / "tests" / "ui_1840.mjs")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr[-2000:]
