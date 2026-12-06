"""1.9.0.7 H4: a client for any servable entry (``facade.entry_client``, ``facade.servable``).

A Gemini home and an OpenAI-compatible entry of another provider give two inner clients, neither a KAME client (no
recursion into the transport); an OAuth or external-process entry is not servable; a local model is not; closing the
home closes the others."""
from __future__ import annotations

import importlib
import os

import pytest

from tests import test_1_8_2_5_stream_race as R

facade = importlib.import_module(f"{R.PACKAGE}.facade")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
settings = R.settings

CONFIG = """\
model:
  provider: gemini
  default: gemini-4-hydrogen
fallback_providers:
  - provider: gemini
    model: gemini-3.6-flash
  - provider: nvidia
    model: z-ai/glm-5.3
    base_url: https://integrate.api.nvidia.com/v1
  - provider: codex-oauth
    model: gpt-9
  - provider: helper-cli
    model: thinker
  - provider: ollama
    model: llama3
    base_url: http://localhost:11434/v1
"""


def _profile(name, *, kame=True, auth="api_key", api_mode="chat_completions", base_url=""):
    base = type(f"{name.title()}Profile", (), {
        "create_client": lambda self, **kw: None,
    })
    cls = type(("Kame" if kame else "") + base.__name__, (base,), {})
    p = cls()
    p.name, p.auth_type, p.api_mode, p.base_url, p.env_vars = name, auth, api_mode, base_url, ()
    return p


PROFILES = {
    "gemini": _profile("gemini", base_url="https://generativelanguage.googleapis.com/v1beta/openai"),
    "nvidia": _profile("nvidia", base_url="https://integrate.api.nvidia.com/v1"),
    "codex-oauth": _profile("codex-oauth", auth="oauth"),
    "helper-cli": _profile("helper-cli", auth="external_process"),
    "ollama": _profile("ollama", base_url="http://localhost:11434/v1"),
}


@pytest.fixture()
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    settings.forget()
    chain_mod.forget()
    monkeypatch.setattr(facade, "_profile_of", lambda name: PROFILES.get(name))
    pools = {"nvidia": ["nvapi-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "nvapi-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"],
             "codex-oauth": ["tok"], "helper-cli": ["tok"], "ollama": ["none"]}
    monkeypatch.setattr(facade, "_pool_keys", lambda provider, base_url="": (list(pools.get(provider, [])), {}))
    client = facade.make_client("gemini", {"api_key": "AIzaSyHOME000000000000000000000000000000",
                                           "base_url": "https://generativelanguage.googleapis.com/v1beta/openai"})
    assert client is not None
    yield client
    settings.forget()
    chain_mod.forget()


def _call(client):
    return facade._FacadeCall(client, {"model": "gemini-4-hydrogen", "messages": [], "stream": True})


def test_a_gemini_home_and_an_openai_compatible_entry_give_two_inner_clients_and_no_kame_client(home):
    call = _call(home)
    assert call.entry_servable("gemini:gemini-3.6-flash"), "the same provider and endpoint: always"
    assert call.entry_servable("nvidia:z-ai/glm-5.3")
    keys = call.entry_keys("nvidia:z-ai/glm-5.3")
    assert len(keys) == 2
    a = call.entry_client("nvidia:z-ai/glm-5.3", keys[0], 1)
    b = call.entry_client("nvidia:z-ai/glm-5.3", keys[1], 1)
    assert a is not b and call.entry_client("nvidia:z-ai/glm-5.3", keys[0], 2) is a, "cached per key"
    home_inner = call.client_for("", 1)
    for inner in (a, b, home_inner):
        assert not isinstance(inner, facade._KameMixin), "an inner client is never KAME's own (no recursion)"
        assert type(inner).__name__ == "OpenAI" or type(inner).__name__ == "_WithTimeout"
    assert str(a.base_url).startswith("https://integrate.api.nvidia.com/v1")
    assert a.api_key == keys[0]


def test_oauth_external_process_and_local_entries_are_not_servable(home):
    call = _call(home)
    assert not call.entry_servable("codex-oauth:gpt-9")
    assert not call.entry_servable("helper-cli:thinker")
    assert not call.entry_servable("ollama:llama3"), "a local model: 1.9.0.6's rule"
    assert not call.entry_servable("nobody:listed"), "not in the config"


def test_a_profile_that_is_not_kames_or_speaks_another_wire_is_not_servable(home, monkeypatch):
    call = _call(home)
    monkeypatch.setitem(PROFILES, "nvidia", _profile("nvidia", kame=False,
                                                     base_url="https://integrate.api.nvidia.com/v1"))
    assert not call.entry_servable("nvidia:z-ai/glm-5.3")
    monkeypatch.setitem(PROFILES, "nvidia", _profile("nvidia", api_mode="codex_responses",
                                                     base_url="https://integrate.api.nvidia.com/v1"))
    assert not call.entry_servable("nvidia:z-ai/glm-5.3")


def test_a_closed_home_closes_the_others(home):
    call = _call(home)
    keys = call.entry_keys("nvidia:z-ai/glm-5.3")
    inner = call.entry_client("nvidia:z-ai/glm-5.3", keys[0], 1)
    closed = []
    real = inner.close
    inner.close = lambda: (closed.append(True), real())
    home.close()
    assert closed == [True]
    assert call.entry_client("nvidia:z-ai/glm-5.3", keys[0], 1) is not inner, "a closed home starts afresh"
