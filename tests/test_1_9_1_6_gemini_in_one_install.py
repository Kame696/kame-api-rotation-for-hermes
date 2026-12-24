"""1.9.1.6 (owner, 2026-12-24: "a pessoa instalou e ja esta funcionando, ne? So ela colocar as APIs"): Gemini needs no second
install on Hermes 1.1.

Hermes 1.0 ships Gemini as a plugin of the home, and only another provider plugin of that home may take its profile, so KAME
needed the separate ``hermes-kame-provider``. Hermes 1.1.0 (``providers/__init__.py`` ``_companion_packages``) loads provider
packages a plugin carries inside itself and names in ``provides_model_providers``, while that plugin is on. API Rotation carries
the same code there; an older Hermes ignores the field and still needs the separate package. Run in a real Hermes 1.1.0 source.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from tests import h1905

INSIDE = h1905.PLUGIN_DIR / "kame_home_providers"
SEPARATE = h1905.ROOT / "hermes-kame-provider"
SRC_110 = Path(os.environ.get("KAME_HERMES_110_SRC", str(Path.home() / "kame-host-mirror" / "hermes-064c0c9d" / "hermes-agent")))
needs_110 = pytest.mark.skipif(not (h1905.HERMES_PY.exists() and (SRC_110 / "providers" / "__init__.py").exists()),
                               reason="Hermes 1.1.0 source not present")


def run(monkeypatch, root, arg, enabled=True, script="h1914_host_home_gemini.py", src=SRC_110):
    monkeypatch.setattr(h1905, "HERMES_SRC", src)
    return h1905.run_host(script, h1905.make_home(root, "home", plugin=True, enabled=enabled), arg)


@needs_110
def test_one_install_is_enough_for_gemini(monkeypatch, tmp_path):
    got = run(monkeypatch, tmp_path, "0")
    assert got["profile_class"] == "KameGeminiProfile", got
    assert got["status"]["home"] == ["gemini"] and got["status"]["not_rotated"] == [] and got["problems"] == [], got
    assert got["client_native_untouched"] is True, "with no keys to rotate, Hermes' own client answers"
    assert "openrouter" in got["status"]["installed"]


@needs_110
def test_the_separate_package_beside_it_changes_nothing(monkeypatch, tmp_path):
    """Whoever already installed it (the owner) is taken once, not twice."""
    got = run(monkeypatch, tmp_path, "1")
    assert got["profile_class"] == "KameGeminiProfile" and got["problems"] == [], got


@needs_110
def test_with_api_rotation_off_gemini_is_hermes_own(monkeypatch, tmp_path):
    assert run(monkeypatch, tmp_path, "0", enabled=False)["profile_class"] == "GeminiProfile"


def held(got):
    assert got["before"]["class"] == "KameGeminiProfile", got
    assert got["after"] == {**got["after"], "class": "KameGeminiProfile", "above": "GeminiProfile", "alias": "KameGeminiProfile", "newer": True}, got
    assert got["status"]["home"] == ["gemini"] and got["problems"] == [], got


@needs_110
def test_kame_updated_while_hermes_runs_keeps_gemini(monkeypatch, tmp_path):
    """Hermes updates plugins by itself once a day and loads the new code at once: until 1.9.1.6 Gemini fell back to Hermes' own
    client, one key and no rotation, until a restart."""
    held(run(monkeypatch, tmp_path, "plugin", script="h1916_update_while_running.py"))


@h1905.needs_host
def test_the_separate_package_updated_while_hermes_runs_keeps_gemini(monkeypatch, tmp_path):
    held(run(monkeypatch, tmp_path, "companion", script="h1916_update_while_running.py", src=h1905.HERMES_SRC))


def test_both_places_hold_the_same_code():
    assert (INSIDE / "__init__.py").read_bytes() == (SEPARATE / "__init__.py").read_bytes()


def test_the_manifests_say_what_hermes_needs():
    main = (h1905.PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
    inside = (INSIDE / "plugin.yaml").read_text(encoding="utf-8")
    assert re.search(r"^provides_model_providers:\s*\n  - kame_home_providers$", main, re.M)
    assert re.search(r"^kind: model-provider$", inside, re.M)
    version = re.search(r'^version: "(.+)"$', main, re.M).group(1)
    assert f'version: "{version}"' in inside
