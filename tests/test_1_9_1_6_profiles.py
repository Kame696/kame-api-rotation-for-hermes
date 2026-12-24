"""1.9.1.6 - one Hermes that serves several profiles: each reply uses its own profile's keys and list.

Found by the Hermes catalog's review of 1.9.1.5 (2026-12-22): "a fallback provider or the voice feature may use a key
from the gateway's own environment instead of the active profile's". With ``gateway.multiplex_profiles`` one process
answers for every profile: ``os.environ`` (keys and ``HERMES_HOME``) is the launch profile's, and the reply's own profile is
what Hermes' public readers say (``agent.secret_scope.get_secret``, ``hermes_constants.get_hermes_home``).

The host here is those two readers in miniature, after Hermes a6a70598 (``agent/secret_scope.py``, ``get_secret``: a miss in
a bound scope is a miss under multiplexing; with no scope it raises)."""
from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

import pytest

from tests import test_1_8_2_5_stream_race as R

facade = importlib.import_module(f"{R.PACKAGE}.facade")
voice = importlib.import_module(f"{R.PACKAGE}.voice")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")

LAUNCH, WORK = "nvapi-LAUNCH" + "L" * 30, "nvapi-WORK" + "W" * 32


class _Gateway:
    """Which profile the current reply belongs to: ``None`` is a read nobody scoped."""

    def __init__(self, homes):
        self.homes, self.now, self.multiplexed = homes, "launch", True
        self.secrets = {"launch": {"NVIDIA_API_KEY": LAUNCH, "GEMINI_API_KEY": LAUNCH}, "work": {}}

    def get_secret(self, name, default=None):
        import os

        if not self.multiplexed:
            return os.environ.get(name, default)
        if self.now is None:
            raise RuntimeError("UnscopedSecretError")
        return self.secrets[self.now].get(name, default)

    def get_hermes_home(self):
        return self.homes[self.now or "launch"]


@pytest.fixture()
def gateway(monkeypatch, tmp_path):
    homes = {name: tmp_path / name for name in ("launch", "work")}
    for name, model in (("launch", "launch-second"), ("work", "work-second")):
        homes[name].mkdir()
        (homes[name] / "config.yaml").write_text(
            f"model:\n  provider: gemini\n  default: main\nfallback_providers:\n  - provider: nvidia\n    model: {model}\n",
            encoding="utf-8")
    gw = _Gateway(homes)
    agent, scope, constants = (types.ModuleType(n) for n in ("agent", "agent.secret_scope", "hermes_constants"))
    agent.__path__ = []
    agent.secret_scope, scope.get_secret, constants.get_hermes_home = scope, gw.get_secret, gw.get_hermes_home
    for module in (agent, scope, constants):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setitem(sys.modules, "tools.tool_backend_helpers", None)       # the voice's own reader is away
    monkeypatch.setenv("HERMES_HOME", str(homes["launch"]))
    monkeypatch.setenv("NVIDIA_API_KEY", LAUNCH)
    monkeypatch.setenv("GEMINI_API_KEY", LAUNCH)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    profile = types.SimpleNamespace(env_vars=("NVIDIA_API_KEY",), auth_type="api_key", base_url="", api_mode="")
    monkeypatch.setattr(facade, "_profile_of", lambda name: profile)
    monkeypatch.setattr(facade, "_pool_keys", lambda provider, base_url="": ([], {}))
    monkeypatch.setattr(voice, "_SOURCE", None)
    chain_mod.forget()
    yield gw
    chain_mod.forget()


def test_a_list_model_never_goes_out_on_another_profiles_key(gateway):
    assert facade.entry_keys("nvidia:launch-second") == [LAUNCH]
    gateway.now = "work"
    assert facade.entry_keys("nvidia:work-second") == [], "the work profile has no NVIDIA key: the launch one's was used"
    gateway.secrets["work"]["NVIDIA_API_KEY"] = WORK
    assert facade.entry_keys("nvidia:work-second") == [WORK]
    gateway.now = None
    assert facade.entry_keys("nvidia:work-second") == [], "a read nobody scoped belongs to no profile"


def test_a_reply_walks_its_own_profiles_list(gateway):
    assert chain_mod.read()[1] == ("nvidia:launch-second",)
    gateway.now = "work"
    assert chain_mod.read()[1] == ("nvidia:work-second",)


def test_the_voice_speaks_on_its_own_profiles_keys(gateway, monkeypatch):
    assert voice._keys() == [LAUNCH]
    gateway.now = "work"
    assert voice._keys() == []
    gateway.secrets["work"]["GEMINI_API_KEY"] = WORK
    assert voice._keys() == [WORK]
    # two profiles whose line reads the same (both empty, keys only in the pool) are still two profiles
    gateway.secrets = {"launch": {}, "work": {}}
    monkeypatch.setattr(facade, "_pool_keys", lambda provider, base_url="": ([f"pool-{gateway.now}"], {}))
    assert voice._keys() == ["pool-work"]
    gateway.now = "launch"
    assert voice._keys() == ["pool-launch"]


def test_one_profile_reads_as_before(gateway):
    """The usual Hermes: one profile, keys in the process' own environment."""
    gateway.multiplexed = False
    assert facade.entry_keys("nvidia:launch-second") == [LAUNCH]
    assert voice._keys() == [LAUNCH]
    assert Path(chain_mod._home()) == gateway.homes["launch"]
