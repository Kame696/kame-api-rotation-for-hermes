"""1.9.0.7 (STATE 70): a 403 that denies a key ends the reply only when every key was denied, and never waits.

The hang of checkpoint 69: a bare 403 "Forbidden" is read as ``denied`` (core kind CREDENTIAL, the call's "*" mark on
that key for every model). With a two-model chain of one provider the walk asked the three keys on the main model, the
last key once more on the fallback model, then waited for ever: the other keys carried the "*" mark there and no rule
ended the reply. Now a denied key counts for every model of the call (as its mark already did), so the reply ends as
soon as every key was denied with one status, and a denied key never delays the next one.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = ROOT / "hermes-kame-api-rotation"
PACKAGE = "kame_denied_1907_under_test"


def _load_package():
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]
    spec = importlib.util.spec_from_file_location(
        PACKAGE, PLUGIN_DIR / "__init__.py", submodule_search_locations=[str(PLUGIN_DIR)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pkg = _load_package()
transport = importlib.import_module(f"{PACKAGE}.transport")
carousel_mod = importlib.import_module(f"{PACKAGE}.core.carousel")
chain_mod = importlib.import_module(f"{PACKAGE}.core.fallback_chain")
settings = importlib.import_module(f"{PACKAGE}.settings")

KEYS = [f"AIzaSyDEN{i}" + "0" * 29 for i in range(3)]
CHAIN_CONFIG = ("model:\n  provider: gemini\n  default: gemini-3.8-flash\n"
                "fallback_providers:\n  - provider: gemini\n    model: gemini-3.7-flash\n")


class Refusal(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status_code = status
        self.body = {"error": {"message": message}}


def answer(text):
    message = SimpleNamespace(role="assistant", content=text, tool_calls=None)
    return SimpleNamespace(id="c", model="m", usage=None,
                           choices=[SimpleNamespace(index=0, message=message, finish_reason="stop")])


class Plan:
    def __init__(self, plan):
        self.plan = {k: list(v) for k, v in plan.items()}
        self.asked = []

    def run(self, key, model):
        self.asked.append((key, model))
        outcome = self.plan[key].pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return answer(outcome)


class FakeCall(transport.Call):
    def __init__(self, plan, identity="gemini:gemini-3.8-flash"):
        self.plan, self._keys, self.identity, self.channel = plan, list(KEYS), identity, "main"
        self.kwargs = {"model": identity, "messages": [{"role": "user", "content": "hi"}]}
        self.provider = identity.split(":", 1)[0]

    def keys(self):
        return list(self._keys)

    def entry(self, key):
        return None

    def entry_id(self, key):
        return ""

    def client_for(self, key, attempt):
        def create(**kwargs):
            return self.plan.run(key, kwargs.get("model"))
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def cancelled(self):
        return False


@pytest.fixture()
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in list(__import__("os").environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(CHAIN_CONFIG, encoding="utf-8")
    settings.forget()
    chain_mod.forget()
    t = transport.KameTransport(engine=carousel_mod.Carousel())
    yield t
    settings.forget()
    chain_mod.forget()


def _run(t, plan, budget_s=20.0):
    """complete() on a thread with a bound: a hang fails the test instead of stopping the suite."""
    out = {}

    def go():
        try:
            out["result"] = t.complete(FakeCall(plan))
        except BaseException as exc:  # noqa: BLE001
            out["error"] = exc
    started = time.monotonic()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(budget_s)
    assert not th.is_alive(), f"the reply hung; asked {len(plan.asked)} times"
    return out, time.monotonic() - started


def test_every_key_denied_on_a_two_model_chain_ends_at_once_with_the_clear_error(fresh):
    plan = Plan({k: [Refusal(403, "Forbidden")] * 3 for k in KEYS})
    out, took = _run(fresh, plan)
    assert isinstance(out.get("error"), Refusal), out
    assert sorted(k for k, _m in plan.asked) == sorted(KEYS)       # each key once, on any model
    assert "Retrying will not help" in str(out["error"])
    assert took < 5.0, took                                          # no rest waited for


def test_a_denied_key_hands_the_reply_to_the_next_key_at_once(fresh):
    plan = Plan({KEYS[0]: [Refusal(403, "Forbidden")], KEYS[1]: ["hello"], KEYS[2]: ["hello"]})
    out, took = _run(fresh, plan)
    assert "error" not in out, out
    assert len(plan.asked) == 2 and plan.asked[0][0] == KEYS[0]
    assert took < 3.0, took
