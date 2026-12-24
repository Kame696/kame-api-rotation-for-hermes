"""1.9.1.6: a key only goes to the address it belongs to.

Found by the key review of 2026-12-23 (``research/1.9.1.6/REVIEW.md`` K1-K3), there since 1.9.0.7: a list entry with no
address of its own went to the profile's address, and with none to the OpenAI client's default, ``api.openai.com``; the
user's ``<PROVIDER>_BASE_URL`` was never read; and one provider's keys of two addresses all went to the chat's.

Hermes here is what those rules read of it: its provider registry, its key pool and its public secret reader."""
from __future__ import annotations

import importlib
import sys
import types

import pytest

from tests import test_1_8_2_5_stream_race as R

facade = importlib.import_module(f"{R.PACKAGE}.facade")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")

VENDOR, GATEWAY = "https://api.deepseek.com/v1", "https://my-gateway.example/v1"
CONFIG = """\
model:
  provider: openrouter
  default: vendor/x
fallback_providers:
  - provider: deepseek
    model: deepseek-chat
  - provider: tencent-tokenhub
    model: hunyuan
  - provider: azure-foundry
    model: gpt-x
"""


def _row(key, base_url=None):
    return types.SimpleNamespace(runtime_api_key=key, access_token=key, base_url=base_url, source="manual")


def _profile(name, base_url, var):
    cls = type(f"Kame{name.title()}", (), {"create_client": lambda self, **kw: None})
    p = cls()
    p.name, p.auth_type, p.api_mode, p.base_url, p.env_vars = name, "api_key", "chat_completions", base_url, (var,)
    return p


@pytest.fixture()
def host(monkeypatch, tmp_path):
    h = types.SimpleNamespace(secrets={}, pools={})
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    names = ("agent", "agent.secret_scope", "agent.credential_pool", "hermes_cli", "hermes_cli.auth", "hermes_constants")
    mods = {n: types.ModuleType(n) for n in names}
    mods["agent"].__path__, mods["hermes_cli"].__path__ = [], []
    mods["agent.secret_scope"].get_secret = lambda name, default=None: h.secrets.get(name, default)
    mods["agent.credential_pool"].load_pool = lambda name: types.SimpleNamespace(
        entries=lambda: list(h.pools.get(name, [])))
    mods["hermes_constants"].get_hermes_home = lambda: tmp_path
    reg = lambda name, url, var: types.SimpleNamespace(id=name, inference_base_url=url, base_url_env_var=var)
    mods["hermes_cli.auth"].PROVIDER_REGISTRY = {
        "deepseek": reg("deepseek", VENDOR, "DEEPSEEK_BASE_URL"),
        "tencent-tokenhub": reg("tencent-tokenhub", "https://tokenhub.tencentmaas.com/v1", "TOKENHUB_BASE_URL"),
        "azure-foundry": reg("azure-foundry", "", "AZURE_FOUNDRY_BASE_URL")}
    for name, module in mods.items():
        monkeypatch.setitem(sys.modules, name, module)
    profiles = {"deepseek": _profile("deepseek", VENDOR, "DEEPSEEK_API_KEY"),
                "tencent-tokenhub": _profile("tokenhub", "", "TOKENHUB_API_KEY"),
                "azure-foundry": _profile("azure", "", "AZURE_FOUNDRY_API_KEY")}
    monkeypatch.setattr(facade, "_profile_of", profiles.get)
    chain_mod.forget()
    yield h
    chain_mod.forget()


def _servable(entry):
    return facade.servable(entry, "chat_completions", home_provider="openrouter",
                           home_base_url="https://openrouter.ai/api/v1")


def test_an_entry_takes_the_address_hermes_knows_when_the_profile_has_none(host):
    host.pools["tencent-tokenhub"] = [_row("K" * 20, "https://tokenhub.tencentmaas.com/v1")]
    assert facade.entry_spot("tencent-tokenhub:hunyuan")[2] == "https://tokenhub.tencentmaas.com/v1"
    assert _servable("tencent-tokenhub:hunyuan")


def test_an_entry_with_no_known_address_is_left_to_hermes(host):
    host.pools["azure-foundry"] = [_row("K" * 20)]
    assert not _servable("azure-foundry:gpt-x"), "its key would go to the client's default address"


def test_no_client_is_ever_built_without_an_address(host):
    with pytest.raises(ValueError):
        facade._entry_inner("azure-foundry", "", "K" * 20)


def test_the_users_own_address_comes_before_the_vendors(host):
    host.secrets["DEEPSEEK_BASE_URL"] = GATEWAY + "/"
    host.pools["deepseek"] = [_row("G" * 20, GATEWAY)]
    assert facade.entry_spot("deepseek:deepseek-chat")[2] == GATEWAY
    assert _servable("deepseek:deepseek-chat") and facade.entry_keys("deepseek:deepseek-chat") == ["G" * 20]


def test_a_list_entry_gets_only_the_keys_of_its_address(host):
    host.pools["deepseek"] = [_row("G" * 20, GATEWAY), _row("V" * 20, VENDOR), _row("M" * 20)]
    assert facade.entry_keys("deepseek:deepseek-chat") == ["V" * 20, "M" * 20]
    host.pools["deepseek"] = [_row("G" * 20, GATEWAY)]
    assert not _servable("deepseek:deepseek-chat"), "the only key belongs to another address"


def test_the_chats_own_address_gets_only_its_keys(host):
    host.pools["deepseek"] = [_row("V" * 20, VENDOR), _row("G" * 20, GATEWAY + "/"), _row("M" * 20)]
    assert facade._pool_keys("deepseek", GATEWAY)[0] == ["G" * 20, "M" * 20]
    assert facade._pool_keys("deepseek", VENDOR)[0] == ["V" * 20, "M" * 20]


def test_a_relay_the_user_set_for_the_chat_still_rotates_every_key(host):
    """``model.base_url`` is a relay and Hermes wrote the vendor's address on each row: none names the relay."""
    host.pools["deepseek"] = [_row("V" * 20, VENDOR), _row("W" * 20, VENDOR), _row("M" * 20)]
    assert facade._pool_keys("deepseek", "https://relay.example/v1")[0] == ["V" * 20, "W" * 20, "M" * 20]


def test_another_path_of_the_same_host_is_the_same_address(host):
    google = "https://generativelanguage.googleapis.com/v1beta"
    host.pools["gemini"] = [_row("A" * 20, google), _row("B" * 20, google + "/openai")]
    assert facade._pool_keys("gemini", google)[0] == ["A" * 20, "B" * 20]
