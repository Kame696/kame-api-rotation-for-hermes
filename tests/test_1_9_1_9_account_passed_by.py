"""1.9.1.9 (owner, 2026-12-30: "vê se [...] tá aparecendo no event"): an account Hermes passes by is in the Events too.

His Hermes, 12:54: an Anthropic model picked by its account, already at its limit until 01-01 14:00. Hermes knows that from its own store,
asks the first model of the fallback list and tells its plugins only of that one: the Events named no account, and the reply's
row did not say for whom it stood in. Hermes writes one line when it does it, in the turn's own context, with the refusal in it.
"""
from __future__ import annotations

import importlib
import logging
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

G.load_plugin(ROOT / "hermes-kame-api-rotation")
mod = lambda name: importlib.import_module(f"{G.PACKAGE}.{name}")  # noqa: E731
C, S, E = mod("chats"), mod("state"), mod("core.events")
LOG = "hermes_cli.runtime_provider"
CLAUDE, FIRST = "anthropic:claude-sonnet-5-6", "gemini:gemini-4-hydrogen"
LIMIT = ("Provider 'anthropic' is set in config.yaml but its only credential is cooling down after a rate limit / quota error (429); "
         "the next one resets at {} Hora oficial do Brasil. Wait for the reset, add another credential with `hermes auth add anthropic`.")


class AuthError(RuntimeError):
    def __init__(self, text, provider=""):
        super().__init__(text)
        self.provider = provider


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    C.CHATS.clear()
    E.EVENTS.clear()
    chat = ["b"]
    monkeypatch.setattr(S, "session_id", lambda: chat[0])
    off = [False]
    C.register(types.SimpleNamespace(register_hook=lambda *a: None), lambda: off[0])
    yield types.SimpleNamespace(chat=chat, off=off)
    C.CHATS.clear()
    for name in C.PASSED_BY_LOGS:
        for handler in [h for h in logging.getLogger(name).handlers if getattr(h, "kame_passed_by", False)]:
            logging.getLogger(name).removeHandler(handler)


def resolve_runtime_provider(*, requested=None, target_model=None, text="", provider="anthropic"):
    raise AuthError(text, provider)


def hermes_passes_by(until="2099-01-01 14:00", model="claude-sonnet-5-6", requested="anthropic", word="rate-limited (429)", to=FIRST, text=None):
    """``resolve_runtime_with_fallback`` of the real Hermes: the primary raises, the first entry of the list resolves, one line is logged."""
    try:
        resolve_runtime_provider(requested=requested, target_model=model, text=LIMIT.format(until) if text is None else text)
    except AuthError as primary_exc:
        logging.getLogger(LOG).warning("Primary provider %s (%s). Falling back to %s/%s", word, primary_exc, *to.split(":", 1))


def ask(chat="b", entry=FIRST, turn="t1", **kw):
    provider, model = entry.split(":", 1)
    C.on_pre_api_request(session_id=chat, provider=provider, model=model, turn_id=turn, **kw)


def told():
    return [e for e in E.EVENTS.recent(50) if e["kind"] == E.HANDOVER]


def test_the_account_hermes_passed_by_is_in_the_events_with_when_it_is_back():
    hermes_passes_by()
    ask()
    event, = told()
    assert event["identity"] == CLAUDE and event["reason"] == "its limit was reached, so Hermes did not ask it"
    assert abs(event["seconds"] - (datetime(2099, 1, 1, 14).timestamp() - event["at"])) < 5


def test_the_chat_began_on_the_account_and_the_reply_stands_in_for_it():
    hermes_passes_by()
    ask()
    assert C.CHATS.model("b") == CLAUDE and C.CHATS.handed_from("b") == (CLAUDE, "its limit was reached")
    ask()                                                       # the second step of the same reply
    assert C.CHATS.handed_from("b")[0] == CLAUDE and len(told()) == 1


def test_every_message_says_it_again_and_a_model_picked_after_it_does_not():
    for turn in ("t1", "t2"):
        hermes_passes_by()
        ask(turn=turn)
    assert len(told()) == 2
    ask(turn="t3")                                              # now the user picked the Gemini by hand
    assert C.CHATS.handed_from("b") == ("", "") and C.CHATS.model("b") == FIRST and len(told()) == 2


def test_another_chat_another_model_and_a_check_without_a_reply_say_nothing(_setup):
    hermes_passes_by()
    ask("other")
    ask("b", "gemini:gemini-helium")
    assert not told() and C.CHATS.handed_from("other") == ("", "") and C.CHATS.handed_from("b") == ("", "")
    _setup.chat[0] = ""                                         # Hermes checking its providers, outside any chat
    hermes_passes_by()
    ask("", turn="t9")
    assert not told()


def test_a_job_is_nobodys_pick_and_an_old_line_is_forgotten(monkeypatch):
    hermes_passes_by()
    ask(platform="cron")
    assert not told()
    monkeypatch.setattr(C.CHATS, "_clock", lambda clock=C.CHATS._clock: clock() + 120)
    ask()
    assert not told()


def test_a_login_that_does_not_work_is_not_called_a_limit():
    hermes_passes_by(word="auth failed", text="No Anthropic credentials stored. secret-token-123")
    ask()
    event, = told()
    assert event["reason"] == "it has no login or key that works, so Hermes did not ask it" and event["seconds"] is None
    assert C.CHATS.handed_from("b") == (CLAUDE, "it has no login or key that works")
    assert "secret" not in repr(event), "never the provider's own text"


def test_the_refusal_names_the_provider_when_the_request_did_not():
    hermes_passes_by(requested=None)
    ask()
    assert told()[0]["identity"] == CLAUDE


def test_a_line_kame_cannot_read_costs_nothing(_setup):
    log = logging.getLogger(LOG)
    log.warning("Primary provider %s (%s). Falling back to %s/%s", "auth failed", ValueError("no frame"), "gemini", "gemini-4-hydrogen")
    log.warning("Something else %s", 1)
    log.warning("nothing")
    hermes_passes_by(model="")
    ask()
    assert not told()
    _setup.off[0] = True                                        # KAME switched off
    hermes_passes_by()
    _setup.off[0] = False
    ask(turn="t2")
    assert not told()


def test_loading_the_plugin_twice_listens_once():
    C.register(types.SimpleNamespace(register_hook=lambda *a: None), lambda: False)
    assert [sum(getattr(h, "kame_passed_by", False) for h in logging.getLogger(n).handlers) for n in C.PASSED_BY_LOGS] == [1] * len(C.PASSED_BY_LOGS)
    hermes_passes_by()
    ask()
    assert len(told()) == 1
