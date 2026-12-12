"""1.9.0.9 (owner, 2026-12-11): Hermes 1.0.0 ships Gemini as a catalog plugin in ``$HERMES_HOME/plugins/google``.

Read in Hermes 2e0157dd (``providers/__init__.py``): a ``$HERMES_HOME`` provider plugin registers into the bound
home's own layer, ``get_provider_profile`` reads that layer before the process-wide registry, and
``provider_source`` answers "user" for it. KAME 1.9.0.8 registered only over "bundled" names, process-wide, so on
his Hermes (from 2026-12-09) Gemini kept its single-key client even with KAME loaded. Probe against the real source
and his google plugin: ``gemini_source == "user"``, KAME installed 40 profiles, gemini not among them.

The stand-in below models that layer exactly: ``_home_layer()``, ``_REGISTRATION_TARGET`` and the lookup order.
"""
from __future__ import annotations

import contextvars
import sys
import types

import pytest

from tests import h1905
from tests.h1905 import FProfile


class GeminiProfile(FProfile):
    """The google plugin's profile: it supplies its own (native) client."""

    def create_client(self, **kw):
        return types.SimpleNamespace(own=True, kw=kw)


class Layer:
    def __init__(self):
        self.registry = {}
        self.aliases = {}


class HermesOneProviders(types.ModuleType):
    """Hermes 1.0.0's registry: a process-wide layer plus the bound home's layer, read first."""

    def __init__(self, bundled, home):
        super().__init__("providers")
        self._REGISTRY = {p.name: p for p in bundled}
        self._SOURCES = {p.name: "bundled" for p in bundled}
        self.layer = Layer()
        for p in home:
            self.layer.registry[p.name] = p
        self._REGISTRATION_TARGET = contextvars.ContextVar("_provider_registration_target", default=None)

    def _home_layer(self, *, force_stamp_check=False):
        return self.layer

    def list_providers(self):
        merged = dict(self._REGISTRY)
        merged.update(self.layer.registry)
        return list(merged.values())

    def get_provider_profile(self, name):
        return self.layer.registry.get(name) or self._REGISTRY.get(name)

    def provider_source(self, name):
        if name in self.layer.registry:
            return "user"
        return self._SOURCES.get(name)

    def register_provider(self, profile):
        layer = self._REGISTRATION_TARGET.get()
        if layer is not None:
            layer.registry[profile.name] = profile
        else:
            self._REGISTRY[profile.name] = profile
            self._SOURCES[profile.name] = "runtime"

    def rescan_google(self):
        """What an update of the google plugin does: the home layer imports it again."""
        self.layer.registry["gemini"] = GeminiProfile("gemini")


@pytest.fixture()
def pp():
    mod = h1905.sub("provider_profiles")
    mod.reset_status()
    yield mod
    mod.reset_status()


@pytest.fixture()
def hermes1(monkeypatch):
    prov = HermesOneProviders(bundled=[FProfile("groq"), FProfile("openrouter")], home=[GeminiProfile("gemini")])
    monkeypatch.setitem(sys.modules, "providers", prov)
    return prov


def test_gemini_from_the_home_plugin_gets_kames_client(pp, hermes1):
    names = pp.install()
    assert "gemini" in names
    assert type(hermes1.get_provider_profile("gemini")).__name__ == "KameGeminiProfile"
    # it went where Hermes looks first: the home layer, not the process-wide registry Hermes never reads for it
    assert type(hermes1.layer.registry["gemini"]).__name__ == "KameGeminiProfile"
    assert "gemini" not in hermes1._REGISTRY


def test_the_bundled_ones_are_still_taken_process_wide(pp, hermes1):
    pp.install()
    assert type(hermes1._REGISTRY["groq"]).__name__ == "KameFProfile"
    assert "groq" not in hermes1.layer.registry


def test_the_registration_target_is_put_back(pp, hermes1):
    pp.install()
    assert hermes1._REGISTRATION_TARGET.get() is None


def test_a_reimported_google_plugin_is_taken_again_on_the_next_turn(pp, hermes1):
    pp.install()
    hermes1.rescan_google()
    assert type(hermes1.get_provider_profile("gemini")) is GeminiProfile
    assert pp.ensure() == ["gemini"]
    assert type(hermes1.get_provider_profile("gemini")).__name__ == "KameGeminiProfile"


def test_ensure_does_nothing_while_the_copy_holds(pp, hermes1):
    pp.install()
    assert pp.ensure() == []


def test_without_the_home_layer_kame_says_gemini_is_not_rotated(pp, hermes1):
    hermes1._home_layer = None    # a Hermes whose registry has no home layer (or renamed it)
    names = pp.install()
    assert "gemini" not in names
    assert type(hermes1.get_provider_profile("gemini")) is GeminiProfile
    assert any("gemini" in text for text in pp.problems())


def test_the_old_provider_package_is_still_left_alone(pp, hermes1):
    foreign = type("KameGeminiProfile", (GeminiProfile,), {"__module__": "hermes_kame_provider"})
    hermes1.layer.registry["gemini"] = foreign("gemini")
    assert "gemini" not in pp.install()


def test_not_rotated_notice_names_the_provider(pp, hermes1):
    hermes1._home_layer = None
    pp.install()
    assert "gemini" in pp.not_rotated_notice() and "NOT rotated" in pp.not_rotated_notice()
    assert pp.status()["not_rotated"] == ["gemini"]


def test_the_status_has_the_home_and_not_rotated_lists_and_a_reset_empties_them(pp, hermes1):
    """``_STATUS`` carries which providers KAME took in the home layer and which it could not take."""
    pp._STATUS["home"].append("gemini")
    pp._STATUS["not_rotated"].append("x")
    assert pp.status()["home"] == ["gemini"] and pp.status()["not_rotated"] == ["x"]
    pp.reset_status()
    assert pp.status() == {"installed": [], "host_isolation": False, "home": [], "not_rotated": []}


def test_register_in_home_says_false_without_a_target(pp, hermes1):
    hermes1._REGISTRATION_TARGET = None
    assert pp._register_in_home(hermes1, GeminiProfile("gemini")) is False


def test_host_guidance_is_read_from_the_home_plugin_module(monkeypatch):
    """Hermes 1.0.0 imports the google plugin as ``_hermes_user_provider_<digest>_google``; its adapter carries the
    paragraph KAME takes off a 429 (host_text). Read in the installed plugin: native_adapter.py:55."""
    host_text = h1905.sub("host_text")
    adapter = types.ModuleType("_hermes_user_provider_4b93687672_google_0dbe57d5842c.native_adapter")
    adapter._FREE_TIER_GUIDANCE = "Your Google API key is on the free tier: a paragraph only this test writes."
    adapter._STANDARD_KEY_GUIDANCE = ""
    monkeypatch.setitem(sys.modules, adapter.__name__, adapter)
    names = [m for m, _ in host_text._home_plugin_sources()]
    assert adapter.__name__ in names
    monkeypatch.setattr(host_text, "_resolved", False)
    monkeypatch.setattr(host_text, "_cache", [])
    assert adapter._FREE_TIER_GUIDANCE in host_text.guidance_blocks()
    assert host_text.guidance_source().startswith("host:")
    monkeypatch.setattr(host_text, "_resolved", False)
