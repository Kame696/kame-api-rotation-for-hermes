"""Gemini from a plugin of the Hermes home (Hermes 1.0 ships it as ``$HERMES_HOME/plugins/google``).

1.9.0.9 (owner, 2026-12-11) found that a home plugin's profile lives in the home's own layer, which
``get_provider_profile`` reads before the process-wide registry, so a process-wide copy is never asked for it.
1.9.0.9-1.9.1.3 wrote into that layer through two Hermes internals (``_home_layer``, ``_REGISTRATION_TARGET``).
1.9.1.4: the catalog review (PR 168809) asked for public names only. Hermes' documented way to replace a home
plugin's profile is another provider plugin of the same home registering the same name after it; the companion
``hermes-kame-provider`` is that plugin. The stand-in below has only Hermes' public names: a registration made
while Hermes scans the home lands in the home's layer, any other one in the process-wide registry.
"""
from __future__ import annotations

import ast
import importlib.util
import sys
import types
from pathlib import Path

import pytest

from tests import h1905
from tests.h1905 import FProfile

ROOT = Path(__file__).resolve().parent.parent
COMPANION = ROOT / "hermes-kame-provider" / "__init__.py"
MAIN = ROOT / "hermes-kame-api-rotation" / "provider_profiles.py"
PRIVATE = ("_home_layer", "_REGISTRATION_TARGET")


class GeminiProfile(FProfile):
    """The google plugin's profile: it supplies its own (native) client."""

    def create_client(self, **kw):
        return types.SimpleNamespace(own=True, kw=kw)


class PublicProviders(types.ModuleType):
    """Hermes 1.0's registry seen through its public names only."""

    def __init__(self, bundled, companion=True):
        super().__init__("providers")
        self.shared = {p.name: p for p in bundled}
        self.home = {}
        self.scanning = False
        self.companion = companion
        self.refreshes = 0

    def scan(self):
        """What Hermes does for the bound home: import google, then the other provider plugins, by name."""
        self.scanning = True
        try:
            self.home["gemini"] = GeminiProfile("gemini")
            if self.companion:
                spec = importlib.util.spec_from_file_location(f"_kame_companion_{id(self)}_{self.refreshes}",
                                                              COMPANION)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self.taken = module.TAKEN
        finally:
            self.scanning = False

    def list_providers(self):
        merged = dict(self.shared)
        merged.update(self.home)
        return list(merged.values())

    def bound_profile_resolver(self):
        return lambda name: (self.home.get(name), self.shared.get(name))

    def get_provider_profile(self, name):
        return self.home.get(name) or self.shared.get(name)

    def provider_source(self, name):
        if name in self.home:
            return "user"
        return "bundled" if name in self.shared else None

    def register_provider(self, profile):
        (self.home if self.scanning else self.shared)[profile.name] = profile

    def refresh_bound_home(self):
        self.refreshes += 1
        self.home = {}
        self.scan()

    def update_google(self):
        """An update of the google plugin while Hermes runs: its own profile is back in the home layer."""
        self.home["gemini"] = GeminiProfile("gemini")


@pytest.fixture()
def pp():
    mod = h1905.sub("provider_profiles")
    mod.reset_status()
    yield mod
    mod.reset_status()


def _hermes(monkeypatch, companion=True):
    prov = PublicProviders(bundled=[FProfile("groq"), FProfile("openrouter")], companion=companion)
    monkeypatch.setitem(sys.modules, "providers", prov)
    prov.scan()
    return prov


@pytest.fixture()
def hermes1(monkeypatch, tmp_path):
    # The companion is installed in this home, as `hermes plugins install` leaves it.
    folder = tmp_path / "plugins" / "hermes-kame-provider"
    folder.mkdir(parents=True)
    folder.joinpath("plugin.yaml").write_text((COMPANION.parent / "plugin.yaml").read_text(encoding="utf-8"))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    return _hermes(monkeypatch)


@pytest.fixture()
def bare(monkeypatch):
    return _hermes(monkeypatch, companion=False)


def test_neither_package_names_a_hermes_internal():
    for path in (COMPANION, MAIN):
        names = {n.attr for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)}
        names |= {n.id for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Name)}
        assert not names & set(PRIVATE), path
        assert not any(word in path.read_text(encoding="utf-8") for word in ("providers._", "from providers import _"))


def test_the_client_code_is_the_same_in_both_packages():
    def functions(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        return {n.name: ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef)}
    main, companion = functions(MAIN), functions(COMPANION)
    for name in ("_home", "_rotation_plugin", "_facade", "_kame_profile_class", "_copy_as"):
        assert companion[name] == main[name], name


def test_gemini_from_the_home_plugin_gets_kames_client(pp, hermes1):
    assert hermes1.taken == ["gemini"]
    names = pp.install()
    assert "gemini" in names
    assert type(hermes1.get_provider_profile("gemini")).__name__ == "KameGeminiProfile"
    # it went where Hermes looks first: the home layer
    assert type(hermes1.home["gemini"]).__name__ == "KameGeminiProfile"
    assert "gemini" not in hermes1.shared
    assert pp.status()["home"] == ["gemini"] and pp.status()["not_rotated"] == []


def test_the_companion_keeps_every_field_of_the_plugins_profile(hermes1):
    copy = hermes1.home["gemini"]
    assert isinstance(copy, GeminiProfile)
    assert (copy.name, copy.auth_type, copy.api_mode, copy.base_url) == ("gemini", "api_key", "chat_completions",
                                                                          "https://example.invalid/v1")


def test_without_the_rotation_plugin_the_companion_answers_like_google(hermes1):
    client = hermes1.home["gemini"].create_client(api_key="k")
    assert getattr(client, "own", False) is True


def test_the_bundled_ones_are_still_taken_process_wide(pp, hermes1):
    pp.install()
    assert type(hermes1.shared["groq"]).__name__ == "KameFProfile"
    assert "groq" not in hermes1.home


def test_a_reimported_google_plugin_is_taken_again_on_the_next_turn(pp, hermes1):
    pp.install()
    hermes1.update_google()
    assert type(hermes1.get_provider_profile("gemini")) is GeminiProfile
    assert pp.ensure() == ["gemini"]
    assert hermes1.refreshes == 1
    assert type(hermes1.get_provider_profile("gemini")).__name__ == "KameGeminiProfile"


def test_ensure_does_nothing_while_the_copy_holds(pp, hermes1):
    pp.install()
    assert pp.ensure() == []
    assert hermes1.refreshes == 0


def test_without_the_companion_kame_says_gemini_is_not_rotated(pp, bare):
    names = pp.install()
    assert "gemini" not in names
    assert type(bare.get_provider_profile("gemini")) is GeminiProfile
    assert "gemini" not in bare.shared          # never a process-wide copy nobody asks
    assert pp.status()["not_rotated"] == ["gemini"]
    assert any("gemini" in text and "NOT rotated" in text for text in pp.problems())


def test_not_rotated_notice_gives_the_install_command(pp, bare):
    pp.install()
    notice = pp.not_rotated_notice()
    assert "gemini" in notice and "NOT rotated" in notice and pp.PROVIDER_INSTALL in notice


def test_the_chat_is_told_too_when_gemini_is_not_rotated(pp, bare):
    """1.9.1.5: who updated from 1.9.1.3 without the companion lost Gemini's rotation and only ``/kame`` said so."""
    pp.install()
    assert any(pp.PROVIDER_INSTALL in text for text in pp.notices())


def test_an_old_companion_is_told_to_update(pp, bare, tmp_path, monkeypatch):
    (tmp_path / "plugins" / "hermes-kame-provider").mkdir(parents=True)
    (tmp_path / "plugins" / "hermes-kame-provider" / "plugin.yaml").write_text('version: "1.9.0.4"\n')
    monkeypatch.setattr(pp, "_home", lambda: str(tmp_path))
    pp.install()
    assert pp.old_provider_present() and not pp.provider_installed()
    # One sentence, not two: the update notice names the command, the not-rotated one stays quiet.
    assert "update hermes-kame-provider" in pp.old_provider_notice() and pp.not_rotated_notice() == ""
    assert pp.status()["not_rotated"] == ["gemini"]


def test_a_current_companion_that_lost_gemini_says_restart(pp, bare, tmp_path, monkeypatch):
    (tmp_path / "plugins" / "hermes-kame-provider").mkdir(parents=True)
    (tmp_path / "plugins" / "hermes-kame-provider" / "plugin.yaml").write_text('version: "1.9.1.4"\n')
    monkeypatch.setattr(pp, "_home", lambda: str(tmp_path))
    pp.install()
    assert pp.provider_installed() and not pp.old_provider_notice()
    assert "until Hermes restarts" in pp.not_rotated_notice()


def test_the_status_has_the_home_and_not_rotated_lists_and_a_reset_empties_them(pp, hermes1):
    """``_STATUS`` carries which providers KAME took in the home layer and which it could not take."""
    pp._STATUS["home"].append("gemini")
    pp._STATUS["not_rotated"].append("x")
    assert pp.status()["home"] == ["gemini"] and pp.status()["not_rotated"] == ["x"]
    pp.reset_status()
    assert pp.status() == {"installed": [], "host_isolation": False, "home": [], "not_rotated": []}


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
