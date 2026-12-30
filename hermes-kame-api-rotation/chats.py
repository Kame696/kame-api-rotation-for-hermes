"""1.9.1.8: which model each chat runs on, and the requests Hermes sends without KAME (an account, a model with no key here).

Until 1.9.1.7 the menu, its buttons, the quota advice, the voice list and the background jobs named the settings' main model,
never the one picked in the chat; and a chat on an account left no trace at all (the owner, 2026-12-27). Hermes tells its
plugins both: ``pre_api_request`` names the model of each request of a conversation, ``post_api_request`` its answer and
``api_request_error`` its refusal. The first request of a turn is on the chat's own model; a later one may be on a model
Hermes switched to. A request KAME carried is known by its model (``carried``) and never written twice.

Memory only, one row per conversation; never a text, never a key. Nothing here may touch a turn: every door swallows.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from .core import fallback_chain

logger = logging.getLogger(__name__)

MAX_CHATS = 64
#: A chat asked within this time counts as in use, for what the background jobs keep off (``recent``).
IN_USE_S = 3600.0
#: Work that is not a chat of the user's: its model is nobody's pick.
_NOT_A_CHAT = frozenset({"subagent", "cron", "curator", "background"})
#: 1.9.1.9: where Hermes writes that it passed a model by before a turn (its gateway, desktop and one-shot; its terminal app).
PASSED_BY_LOGS = ("hermes_cli.runtime_provider", "tui_gateway.server")
#: The turn follows that line within a second; past this it belongs to no turn.
PASSED_BY_S = 30.0
_RESETS_AT = re.compile(r"resets at (\d{4}-\d\d-\d\d \d\d:\d\d)")

#: Why an account's request failed, by Hermes' own reason word, in the reply row's words.
_WHY = {"rate_limit": "its limit was reached", "billing": "its limit was reached", "upstream_rate_limit": "its limit was reached",
        "overloaded": "it was overloaded", "server_error": "it was overloaded", "timeout": "it did not answer",
        "auth": "its login was refused", "auth_permanent": "its login was refused", "model_entitlement": "its plan does not have this model",
        "model_not_found": "it does not have this model"}
_BY_STATUS = {401: "auth", 402: "billing", 403: "auth", 404: "model_not_found", 408: "timeout", 429: "rate_limit",
              500: "server_error", 502: "server_error", 503: "overloaded", 504: "timeout", 529: "overloaded"}


def why_of(reason: Any, status: Any) -> str:
    """One of a few fixed sentences, never the provider's own text."""
    word = str(getattr(reason, "value", reason) or "").strip().lower()
    code = status if isinstance(status, int) and not isinstance(status, bool) else 0
    return _WHY.get(word) or _WHY.get(_BY_STATUS.get(code, "")) or "it failed"


class Chats:
    def __init__(self, clock=time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._rows: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._carried: Dict[str, float] = {}
        self._outside: Set[str] = set()
        self._passed: Dict[str, Dict[str, Any]] = {}

    # -- what KAME carries itself --------------------------------------------------------------------------------------
    def carried(self, identity: Any) -> None:
        """KAME's transport takes a request of the conversation for this model."""
        with self._lock:
            self._carried[str(identity or "").lower()] = self._clock()
            while len(self._carried) > MAX_CHATS:
                self._carried.pop(next(iter(self._carried)))

    def is_carried(self, entry: str, since: float) -> bool:
        with self._lock:
            return any(at >= since - 1.0 and fallback_chain._same(ident, entry) for ident, at in self._carried.items())

    def outside(self, entry: str) -> None:
        """Hermes asked this model without KAME: an account, or a model with no key here."""
        with self._lock:
            self._outside.add(entry)

    def is_outside(self, entry: Any) -> bool:
        with self._lock:
            return str(entry or "") in self._outside

    # -- what Hermes says ---------------------------------------------------------------------------------------------
    def asked(self, session: Any, provider: Any, model: Any, turn: Any = "", platform: Any = "") -> None:
        entry = fallback_chain._identity(provider, model)
        chat = str(session or "")
        if not entry or str(platform or "").lower() in _NOT_A_CHAT:
            return
        with self._lock:
            row = self._rows.pop(chat, None)
            if row is None or not turn or row["turn"] != turn:
                row = {"turn": turn, "model": entry, "left": "", "why": ""}
            row.update(on=entry, at=self._clock())
            self._rows[chat] = row
            while len(self._rows) > MAX_CHATS:
                self._rows.popitem(last=False)

    def refused(self, session: Any, entry: str, why: str, again: bool = False) -> None:
        with self._lock:
            row = self._rows.get(str(session or ""))
            if row is not None and row["model"] == entry:
                row.update(left=entry, why=why, again=again)

    def again(self, session: Any) -> bool:
        """1.9.1.9: the reply before this one was handed over from the same account: Hermes' button shows its fallback by now."""
        with self._lock:
            return bool((self._rows.get(str(session or "")) or {}).get("again"))

    def handed_from(self, session: Any) -> Tuple[str, str]:
        """``(model, why)`` when this turn began on a model KAME does not carry and Hermes went on to another; else empty."""
        with self._lock:
            row = self._rows.get(str(session or "")) or {}
            return (row["left"], row["why"]) if row.get("left") and row.get("on") != row["left"] else ("", "")

    def began_on(self, session: Any) -> str:
        """1.9.1.9: the model the chat's present turn began on, ``""`` when Hermes named no turn."""
        with self._lock:
            row = self._rows.get(str(session or "")) or {}
            return row["model"] if row.get("turn") else ""

    # -- a model Hermes passed by before the turn began (1.9.1.9) ---------------------------------------------------------
    def passed_by(self, session: Any, note: Dict[str, Any]) -> None:
        if session:
            with self._lock:
                self._passed.pop(str(session), None)
                self._passed[str(session)] = dict(note, at=self._clock())
                while len(self._passed) > MAX_CHATS:
                    self._passed.pop(next(iter(self._passed)))

    def take_passed_by(self, session: Any, entry: Any, platform: Any = "") -> Optional[Dict[str, Any]]:
        """What Hermes passed by a moment ago to begin this chat's turn on ``entry``; once."""
        with self._lock:
            note = self._passed.get(str(session or ""))
            if not note or note["to"] != entry or str(platform or "").lower() in _NOT_A_CHAT:
                return None
            self._passed.pop(str(session))
            return note if self._clock() - note["at"] < PASSED_BY_S else None

    # -- what the screens and the jobs read -----------------------------------------------------------------------------
    def model(self, session: Any) -> str:
        with self._lock:
            return (self._rows.get(str(session or "")) or {}).get("model", "")

    def newest(self) -> str:
        """The model of the chat asked last, ``""`` before the first."""
        with self._lock:
            return next(reversed(self._rows.values()))["model"] if self._rows else ""

    def recent(self) -> Set[str]:
        """The models of the chats in use now."""
        now = self._clock()
        with self._lock:
            return {row["model"] for row in self._rows.values() if now - row["at"] < IN_USE_S}

    def view(self) -> Dict[str, str]:
        with self._lock:
            return {chat: row["model"] for chat, row in list(self._rows.items())[-20:] if chat}

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()
            self._carried.clear()
            self._outside.clear()
            self._passed.clear()


CHATS = Chats()


def heads(primary: Optional[str]) -> List[str]:
    """The model of the chat in use, then the settings' main: what "the main model" means to a job that follows the chat."""
    chat = CHATS.newest()
    return list(dict.fromkeys(m for m in (chat, primary) if m))


def _show() -> None:
    """The screens read it now: with an account alone KAME has no request of its own that would write the panel's file."""
    from . import state

    state.request_publish(None, activity=state.current_activity())


def _read_passed_by(record: logging.LogRecord) -> Optional[Dict[str, Any]]:
    """Hermes' line "Primary ... (refusal), falling back to provider/model": which model it passed by, for which, and why.
    The model is what Hermes had asked its own resolver for, in the refusal's frames: only those two names are read there."""
    args = record.args
    if not (isinstance(args, tuple) and len(args) == 4 and isinstance(args[1], Exception)):
        return None
    word, refusal, provider, model = args
    step, wanted, requested = refusal.__traceback__, "", ""
    while step is not None and not wanted:
        names = step.tb_frame.f_locals
        wanted, requested = str(names.get("target_model") or ""), str(names.get("requested") or "")
        step = step.tb_next
    entry = fallback_chain._identity(requested or getattr(refusal, "provider", ""), wanted)
    to = fallback_chain._identity(provider, model)
    if not entry or not to or entry == to:
        return None
    limit = str(word).startswith("rate-limited")
    back = _RESETS_AT.search(str(refusal)) if limit else None
    return {"entry": entry, "to": to, "why": _WHY["rate_limit"] if limit else "it has no login or key that works",
            "until": datetime.strptime(back.group(1), "%Y-%m-%d %H:%M").timestamp() if back else None}


class _PassedBy(logging.Handler):
    """1.9.1.9: Hermes tells its plugins nothing of an account it does not ask at all (already at its limit in Hermes' own
    store, or signed out); it writes one line, in the turn's own context, and starts the turn on its fallback list."""

    kame_passed_by = True

    def __init__(self, disabled: Any) -> None:
        super().__init__(logging.WARNING)
        self._disabled = disabled

    def emit(self, record: logging.LogRecord) -> None:
        try:
            note = None if self._disabled() else _read_passed_by(record)
            if note:
                from . import state

                CHATS.passed_by(state.session_id(), note)
        except Exception:  # pragma: no cover - a readout must never touch a turn (and never log from inside a log handler)
            pass


def _tell_passed_by(note: Dict[str, Any], session: Any, turn: Any, platform: Any) -> None:
    """The turn began on the model Hermes passed by: the same memory as an account that refused, and its Event."""
    from . import facade
    from .core.events import EVENTS, HANDOVER

    entry, until, now = note["entry"], note["until"], time.time()
    provider, model = entry.split(":", 1)
    again = CHATS.handed_from(session)[0] == entry
    CHATS.asked(session, provider, model, turn, platform)
    CHATS.refused(session, entry, note["why"], again)
    if not any(facade.servable(entry, wire) for wire in ("chat_completions", "anthropic_messages")):
        CHATS.outside(entry)
    EVENTS.add(HANDOVER, identity=entry, seconds=until - now if until and until > now else None,
               reason=f"{note['why']}, so Hermes did not ask it")


def on_pre_api_request(*, session_id: Any = "", provider: Any = "", model: Any = "", turn_id: Any = "", platform: Any = "",
                       **_ignored: Any) -> None:
    try:
        before = CHATS.model(session_id)
        note = CHATS.take_passed_by(session_id, fallback_chain._identity(provider, model), platform)
        if note:
            _tell_passed_by(note, session_id, turn_id, platform)
        CHATS.asked(session_id, provider, model, turn_id, platform)
        if note or CHATS.model(session_id) != before:
            _show()
    except Exception:  # pragma: no cover - a readout must never touch a turn
        logger.debug("kame: could not note the chat's model", exc_info=True)


def register(ctx: Any, disabled: Any) -> None:
    """Listen to Hermes' two hooks; one without them goes on with the settings' main as every chat's model."""
    for name, hook in (("pre_api_request", on_pre_api_request), ("api_request_error", on_error)):
        def heard(_hook: Any = hook, **kwargs: Any) -> None:
            if not disabled():
                _hook(**kwargs)
        try:
            ctx.register_hook(name, heard)
        except Exception:
            logger.debug("kame: Hermes' %s is unavailable", name, exc_info=True)
    for name in PASSED_BY_LOGS:                                 # loaded again: the older listener goes
        log = logging.getLogger(name)
        for old in [h for h in log.handlers if getattr(h, "kame_passed_by", False)]:
            log.removeHandler(old)
        log.addHandler(_PassedBy(disabled))


def _seconds(later: Any, earlier: Any) -> Optional[float]:
    ok = all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in (later, earlier))
    return round(float(later) - float(earlier), 3) if ok and later >= earlier else None


def _outside(provider: Any, model: Any, started_at: Any, platform: Any) -> str:
    """The entry of a chat's request KAME did not carry; ``""`` for any other."""
    entry = fallback_chain._identity(provider, model) or ""
    since = float(started_at) if isinstance(started_at, (int, float)) else time.time()
    if not entry or str(platform or "").lower() in _NOT_A_CHAT or CHATS.is_carried(entry, since):
        return ""
    CHATS.outside(entry)
    return entry


def on_answered(binding: Any, *, session_id: Any = "", provider: Any = "", model: Any = "", started_at: Any = None,
                ended_at: Any = None, first_chunk_at: Any = None, platform: Any = "", **_ignored: Any) -> None:
    """An account (or any model KAME does not carry) answered: its Event, its row in "Last replies", its line in the log."""
    try:
        entry = _outside(provider, model, started_at, platform)
        if not entry:
            return
        from . import self_view, timings
        from .core.events import ANSWERED, EVENTS
        from .transport import model_label

        total, first = _seconds(ended_at, started_at), _seconds(first_chunk_at, started_at)
        left, why = CHATS.handed_from(session_id)
        row = {"at": time.time(), "model": model_label(entry), "for": model_label(left) if left else "", "first_s": first,
               "total_s": total, "chat": str(session_id or ""), "account": True}
        if left:
            row["why"] = why
        if binding is not None:
            binding.replies.append(row)
        EVENTS.add(ANSWERED, identity=entry, seconds=total,
                   reason="Hermes asked this model itself (an account, or a model with no key here)"
                          + (f"; first word in {first:.1f}s" if first is not None else ""))
        self_view.outside(session_id, model_label(entry), total, first)
        timings.record(identity=entry, entry=entry, attempt=1, outcome="answered", role="account", channel="main",
                       started_at=started_at, ended_at=ended_at, first_sign_at=first_chunk_at)
        _show()
    except Exception:  # pragma: no cover - a readout must never cost a reply
        logger.debug("kame: could not note an account's answer", exc_info=True)


def on_error(*, session_id: Any = "", provider: Any = "", model: Any = "", started_at: Any = None, ended_at: Any = None,
             status_code: Any = None, reason: Any = None, platform: Any = "", **_ignored: Any) -> None:
    """An account refused: its Event, its line in the log, and why the reply goes on elsewhere (``handed_from``)."""
    try:
        entry = _outside(provider, model, started_at, platform)
        if not entry:
            return
        from . import timings
        from .core.events import EVENTS, SURFACED

        why = why_of(reason, status_code)
        CHATS.refused(session_id, entry, why)
        code = status_code if isinstance(status_code, int) else None
        EVENTS.add(SURFACED, identity=entry, code=code, seconds=_seconds(ended_at, started_at),
                   reason=f"Hermes asked this model itself: {why}. Hermes decides what comes next, your fallback list included.")
        timings.record(identity=entry, entry=entry, attempt=1, outcome="failed", role="account", channel="main",
                       status_code=code, kind=str(getattr(reason, "value", reason) or ""), started_at=started_at, ended_at=ended_at)
        _show()
    except Exception:  # pragma: no cover - a readout must never cost a reply
        logger.debug("kame: could not note an account's refusal", exc_info=True)
