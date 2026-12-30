"""1.9.1.9: `/kame` says whether API Rotation rotates.

Seen in the owner's Hermes on 2026-12-30 08:16: "KAME API Rotation 1.9.1.9 - not installed" over a rotation that had
answered six calls. The mark was set by the wrap of Hermes' client, deleted in 1.9.0.7; since then nobody set it, so
every user who typed `/kame` read "not installed". It is set where the plugin starts, and says so only when the
provider profiles are in place.
"""

from __future__ import annotations

import types

import pytest

from tests import h1905


@pytest.fixture
def start(monkeypatch):
    """Starts the plugin as Hermes does, and gives the first line of `/kame` (``facade.note_rotating``)."""
    pkg = h1905.load()
    facade, pp = h1905.sub("facade"), h1905.sub("provider_profiles")
    monkeypatch.setattr(facade, "publish", lambda module: None)
    monkeypatch.setattr(pkg, "_REGISTERED_CTX", None)
    monkeypatch.setattr(pkg, "_start_state_heartbeat", lambda: None)
    monkeypatch.setattr(facade.TRANSPORT, "installed", False)
    monkeypatch.setattr(facade.TRANSPORT, "reason", "not installed")

    def go(profiles):
        monkeypatch.setattr(pp, "register_profiles", profiles)
        pkg.register(types.SimpleNamespace(register_hook=lambda *a, **k: None, register_command=lambda *a, **k: None,
                                           on_unload=lambda f: None))
        return h1905.sub("menu").MenuCommand(facade.TRANSPORT).show().splitlines()[0]
    yield go
    pkg._cleanup_runtime()
    pp.reset_status()


def test_a_rotation_in_place_is_active(start):
    line = start(lambda: ["gemini"])
    assert line.endswith("— active") and "not installed" not in line


def test_the_state_the_panel_and_the_agent_read_says_the_same(start):
    start(lambda: ["gemini"])
    transport = h1905.sub("facade").TRANSPORT
    assert (transport.installed, transport.reason) == (True, "active")


def test_plugins_kept_apart_from_hermes_do_not_rotate_and_say_so(start):
    pp = h1905.sub("provider_profiles")

    def apart():
        pp._STATUS["host_isolation"] = True
        return []
    assert start(apart).endswith("— not rotating")


def test_profiles_that_could_not_be_registered_are_not_called_active(start):
    def broken():
        raise RuntimeError("no providers module")
    assert start(broken).endswith("— not rotating")


def test_a_setting_that_is_a_choice_shows_its_choice(monkeypatch):
    """``menu._value_of``, `/kame get` in the owner's Hermes, the same morning: "hedge_mode: false (environment)" for `adaptive`."""
    settings = h1905.sub("settings")
    monkeypatch.setenv("KAME_HEDGE_MODE", "adaptive")
    monkeypatch.setenv("KAME_REPLY_NOTICE", "never")
    shown = h1905.sub("menu").MenuCommand(None).get()
    lines = {line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip() for line in shown.splitlines() if ": " in line}
    assert lines["hedge_mode"] == "adaptive  (environment)"
    assert lines["reply_notice"] == "never  (environment)"
    for key in settings._STRING_VALID.keys() & lines.keys():
        assert lines[key].split("  (")[0] in settings._STRING_VALID[key]
    assert lines["live_chat_line"].startswith("true")


def test_a_setting_that_is_free_text_is_never_said_back(monkeypatch):
    """A key pasted there by mistake would be on the screen, and in the chat's history."""
    settings = h1905.sub("settings")
    value = h1905.sub("menu").MenuCommand._value_of
    free = [key for key in settings.ALL_STRINGS if key not in settings._STRING_VALID]
    assert free
    for key in free:
        variable = settings._STRING_ENV_FOR[key]
        monkeypatch.delenv(variable, raising=False)
        assert value(key).startswith("not set  (")
        monkeypatch.setenv(variable, "PASTED-BY-MISTAKE-0123456789")
        assert value(key).split("  (")[0] in ("set", "not set")
