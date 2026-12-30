"""1.9.0.7 (H5, H6): the walk - one reply asked of the whole list inside KAME's own call, decided by ``core.decide``.

``Walk(transport, call, ...)`` holds what one API call needs from the decision core: its candidates (the reply's
ladder: the model it started on, then the user's list, each a ``decide.Candidate``), its ``decide.CallState``, the
process's ``Ledger`` (``ledger_store.STORE``) and the ``Stats`` over ``model_health``.

``race(...)`` (streams) is a generator, the replacement of 1.9.0.6's selection loop and ``_race_stream``. Each step:

1. the dead legs (silent past their ceiling, L7) end as ``dead_connection``;
2. ``decide.next_action`` says what to do: send (an entry, the keys it may use, a role), wait, or raise;
3. a send picks the key through the carousel among the keys the core allows (its own rests, retirement and spread
   stay the carousel's), builds the request for that entry (``core.reshape``), opens a ``_StreamLeg`` on the entry's
   client (``call.client_for`` for the same provider, ``call.entry_client`` for another) and notes the send in the
   ledger (quota and lock) and the call state;
4. it reads the race queue: a working chunk is a leg's first sign; reasoning makes the provisional winner (the silent
   legs close, its thoughts go to Hermes live); text or a whole tool call wins, a call being written holds the reply
   while it goes on (``_HeldCalls``); a failure is read by the
   transport's ``_on_failure`` (recorded, the key rested on the carousel), mapped by ``core.kinds`` and taught to the
   ledger and the call;
5. while it waits it yields a keep-alive at least every ``KEEPALIVE_S``;
6. at the win it calls ``decide.note_win`` (L10), closes the losers and returns the winner's stream.

``once(...)`` (H6) is the same for a non-streaming call: legs are threads, the first answer wins.

Hermes never sees a refusal while any entry KAME serves can still answer: no retryable error is handed back as a way to
wait (the lessons of 1.9.0.6). The core raises only when every candidate refused the request itself, on the
user's stop, or past the user's own ``max_total_wait_seconds``.
"""
from __future__ import annotations

import logging
import os
import queue
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

from . import decide, kinds, reshape
from .ledger_store import STORE, HealthStats

logger = logging.getLogger(__name__)

KEEPALIVE_S = 15.0
#: The longest single wait between two looks at the stop flag.
POLL_S = 1.0
#: A key the carousel would not give out (every allowed key resting there, or none may be raced) is left out of the
#: core's choice this long, so the walk never spins on a choice it cannot send.
PICK_HOLD_S = 1.0
#: R6 (MECHANISMS M4): how often a probe heard after it lost the race is looked at (1.8.4.2's judge step).
HEAR_STEP_S = 0.1
#: 1.9.1.6 (``_HeldCalls``; Agent Zero's ``_KAME_GIVE_WAY_S`` and ``_KAME_ASK_AGAIN_S``): a tool call being written gives way
#: to an answer at hand after this silence, and as long as it had been written; with none, the reply asks beside it.
GIVE_WAY_S = 3.0
ASK_AGAIN_S = 6.0
#: The kinds a refusal of the REQUEST is (the first of them is what Hermes gets when every model refused).
_REQUEST_KINDS = (*decide.REQUEST_KINDS, decide.CACHE_REFUSED)
#: 1.9.1.6: a key denied one model by name (its other models stay), in place of the status of a bare denial.
_ONE_MODEL = "model"
_INTERNAL_LOGGED = [0]
_MISMATCH_LOGGED = [False]       # B0.6: decide.BUCKET_MISMATCHES is logged once per process


def _t() -> Any:
    from .. import transport

    return transport


class WalkRaise(Exception):
    """The core decided the reply ends here: ``error`` is what Hermes gets (the first refusal of the request, the
    user's stop, or the user's own wait bound). ``why`` is the core's reason."""

    def __init__(self, error: BaseException, why: str, identity: str = "", kind: str = "", status: Any = None) -> None:
        super().__init__(str(error))
        self.error = error
        self.why = why
        self.identity = identity
        self.kind = kind
        self.status = status


class DeadLeg(ConnectionError):
    """A leg silent past its ceiling (L7): KAME ended it; its key rests as a dead connection."""


class _HeldCalls:
    """1.9.1.6: the tool calls being written in one race. Hermes gets a call only when it is whole, so its first piece shows
    the user nothing and wins nothing: in his Hermes of 2026-12-21 that piece closed every other request, and 10 of the 41
    requests that spoke froze right after it, 451 s until the 45 s cut. The first to begin a call holds the reply
    (``holder``); a request with text or a whole call waits its turn (``ready``). Silence counts only while the answer watch
    is on (``quiet_s``: 0 when the user turned it off, or for a model on this machine), and asks for nothing beside a call
    whose words cost money (``is_free``: its healthy pauses last up to 44 s; the cut at ``quiet_s`` is its only limit)."""

    def __init__(self, quiet_s: float, is_free: Callable[[Any], bool] = lambda _sl: True) -> None:
        self.quiet_s, self.is_free = quiet_s, is_free
        self.open: Dict[Any, List[float]] = {}      # leg -> when its call began, when it last said anything
        self.ready: List[Any] = []
        self.said: Dict[Any, float] = {}            # leg -> its first piece of an answer
        self._led: Any = None

    @property
    def holder(self) -> Any:
        return next(iter(self.open), None)

    def takes_the_lead(self, sl: Any) -> bool:
        """Whether this piece of ``sl`` is its first as the holder."""
        if sl is not self.holder or sl is self._led:
            return False
        self._led = sl
        return True
    def reads(self, sl: Any, payload: Any) -> bool:
        """Whether this chunk is part of an answer: something visible, or anything from a request that began one."""
        T = _t()
        return sl in self.said or (T._carries_answer(payload) and T._carries_visible(payload))

    def wins(self, sl: Any, payload: Any, now: float) -> bool:
        """Note a chunk of ``sl``'s answer; whether it wins now. A tool the provider runs itself is no call to wait for."""
        T = _t()
        self.said.setdefault(sl, now)
        if sl in self.ready:
            return False
        piece = T.wires._view_tools(payload) and T._server_tool_change(getattr(payload, T.wires.NATIVE, None)) <= 0
        if not T.wires._view_finish(payload) and (piece or (sl in self.open and not T._carries_visible(payload))):
            self.open.setdefault(sl, [now, now])[1] = now
            return False
        holder = self.holder
        self.open.pop(sl, None)
        if holder is None or holder is sl:
            return True
        self.ready.append(sl)
        return False

    def drop(self, sl: Any) -> bool:
        """``sl`` left the race; whether its call was still being written."""
        if sl in self.ready:
            self.ready.remove(sl)
        return self.open.pop(sl, None) is not None

    def gone_quiet(self, now: float, limit: float) -> List[Any]:
        """The calls that said nothing for ``limit``."""
        return [sl for sl, (_began, last) in self.open.items() if self.quiet_s > 0.0
                and now - last >= min(limit, self.quiet_s)]

    def stuck(self, now: float) -> List[Any]:
        """The calls silent for so long that the reply asks beside them."""
        return [sl for sl in self.gone_quiet(now, ASK_AGAIN_S) if self.is_free(sl)]

    def goes_on(self, now: float) -> bool:
        """A call is being written, or an answer waits its turn: there is nothing to ask."""
        return bool(self.ready) or len(self.stuck(now)) < len(self.open)

    def _gives_way_at(self) -> float:
        began, last = self.open[self.holder]
        return last + min(max(GIVE_WAY_S, last - began), self.quiet_s) if self.quiet_s > 0.0 else float("inf")

    def turn(self, now: float) -> Any:
        """The request whose turn came: the first that is ready, once no call holds the reply or its silence is too long."""
        return self.ready[0] if self.ready and (not self.open or now >= self._gives_way_at()) else None

    def next_look(self, now: float) -> float:
        """When a silence counts next."""
        ends = [last + s for _began, last in self.open.values() for s in (ASK_AGAIN_S, self.quiet_s)]
        ends += [self._gives_way_at()] if self.open else []
        return min([at for at in ends if at > now], default=float("inf"))


class _Entry:
    """One entry of the reply's ladder, as the walk serves it."""

    __slots__ = ("entry", "ident", "model", "provider", "base_url", "domain", "keys", "fps", "same", "servable",
                 "reasoning", "main", "wire", "turn")

    def __init__(self, entry: str, ident: str, model: str, provider: str, base_url: str, domain: str,
                 keys: List[str], same: bool, servable: bool, reasoning: bool, main: bool, wire: str) -> None:
        self.entry, self.ident, self.model, self.provider = entry, ident, model, provider
        self.base_url, self.domain, self.keys = base_url, domain, list(keys)
        self.fps: Tuple[str, ...] = ()
        self.same, self.servable, self.reasoning, self.main, self.wire = same, servable, reasoning, main, wire
        self.turn = 0                 # 1.9.1.8: 1 for a model the user marked "Reserve" (``_in_turns``)

    def spot(self) -> reshape.Spot:
        return reshape.Spot(self.entry, self.provider, self.model, self.base_url, self.wire)

    def candidate(self, window: Optional[int] = None) -> decide.Candidate:
        return decide.Candidate(self.entry, self.domain, keys=self.fps, main=self.main, window=window,
                                servable=self.servable, reasoning=self.reasoning, turn=self.turn)


def _strip_cache(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """The request without an explicit cache (``cache_refused``: once more on the same key without it)."""
    out = dict(kwargs)
    for name in ("cached_content", "cachedContent", "cache_control"):
        out.pop(name, None)
    body = out.get("extra_body")
    if isinstance(body, dict):
        body = {k: v for k, v in body.items() if k not in ("cached_content", "cachedContent", "cache_control")}
        if body:
            out["extra_body"] = body
        else:
            out.pop("extra_body", None)
    messages = out.get("messages")
    if isinstance(messages, list):
        clean = []
        for message in messages:
            if isinstance(message, dict):
                message = {k: v for k, v in message.items() if k != "cache_control"}
                content = message.get("content")
                if isinstance(content, list):
                    message["content"] = [{k: v for k, v in part.items() if k != "cache_control"}
                                          if isinstance(part, dict) else part for part in content]
            clean.append(message)
        out["messages"] = clean
    return out


def _never_switch() -> bool:
    """The user's "Never switch" (``model_switch: never``), "Set time" at 0 s, or "ignore my fallback list"
    (``KAME_NO_MODEL_FALLBACK``): the reply stays on its own model (1.8.3.1, as Agent Zero's ``_kame_switch_on``;
    ``settings.switching_off``). False when unreadable."""
    try:
        from .. import settings
        return bool(settings.switching_off())
    except Exception:  # noqa: BLE001
        return False


def _pinned(identity: str) -> bool:
    """1.9.0.9: the user marked this model "no fallback": its reply stays on it (its keys still rotate)."""
    try:
        from .. import lanes

        return bool(lanes.pinned(identity))
    except Exception:  # noqa: BLE001
        return False


def _in_turns(entries: List["_Entry"]) -> None:
    """1.9.1.8: the models the user marked "Reserve" are asked in the second turn (``decide._open_pool``). The model the
    reply started on is never one: whoever picked it wants it, unless Hermes came here from an account that refused."""
    try:
        from .. import chats, lanes, state

        moved = bool(chats.CHATS.handed_from(state.session_id())[0]) or any(e.main and not e.servable for e in entries)
        for e in entries:
            e.turn = int((moved or not e.main) and lanes.reserved(e.entry))
    except Exception:  # noqa: BLE001 - without its mark a model is one of the list, as before
        logger.debug("kame: could not read the reserve marks", exc_info=True)


def _stays(identity: str) -> bool:
    """"Never switch" for every model, or (1.9.0.9) the per-model "no fallback" for this one."""
    return _never_switch() or _pinned(identity)


def _lane_of(transport: Any, call: Any) -> str:
    """1.9.0.9 (RULES P17): the call's lane ("" = the chat's) as the transport reads it."""
    try:
        return str(transport._lane(call) or "") if hasattr(transport, "_lane") else ""
    except Exception:  # noqa: BLE001
        return ""


def _siblings_of(transport: Any, identity: str, origin: str, lane: str) -> Any:
    """The transport's siblings of ``identity`` on ``lane`` (a double from before 1.9.0.9 takes no lane)."""
    try:
        return transport._siblings(identity, include_self=True, origin=origin, lane=lane)
    except TypeError:
        try:
            return transport._siblings(identity, include_self=True, origin=origin)
        except Exception:  # noqa: BLE001
            return None
    except Exception:  # noqa: BLE001
        return None


def _moves_key(verdict: str, kind: str) -> int:
    """1 when a refusal moves the reply off its key (a rotation), else 0: a refusal read as the request's fault, or
    the user's stop, moves to no key (test_serial_release_1818: a cancel was counted as a rotation)."""
    return int(verdict != "raise" and kind != decide.USER_STOP)


def _unopened(act: decide.Action, fp: str, now: float) -> decide.Leg:
    """The core leg of a request refused before it left (no client): one the call does not hold, so its refusal closes
    none of the call's legs (S1 may send on a key and model an open leg already uses, decisions/0006)."""
    return decide.Leg(act.entry or "", fp, act.role or decide.LEAD, now)


def _role_of(leg: decide.Leg) -> str:
    """The role a request is written with: its own, or ``try`` for a model nobody has timed or marked busy (1.9.1.5): the
    log tells what is heard after the reply from what is cut with it (``fan``)."""
    return decide.WHY_TRY if leg.why == decide.WHY_TRY else (leg.role or "")


def _to_hear(leg: decide.Leg) -> bool:
    """Whether a request that lost the race is heard to its first word, not cut: a probe (R6), or a model nobody has
    timed or marked busy, asked beside the reply (``decide.WHY_TRY``)."""
    return leg.role == decide.PROBE or leg.why == decide.WHY_TRY


def _legs_cap() -> int:
    """How many requests of one call may be open at once under the user's speed settings (as Agent Zero's
    ``_kame_walk_filter``): 1 when racing is off (``hedge_mode: off``, ``hedging_disabled``), else ``hedge_max_legs``
    (stock 3, the core's own ``MAX_LEGS``). The core's MAX_LEGS when unreadable."""
    try:
        from .. import settings
        if settings.is_on(settings.HEDGING_DISABLED) or str(settings.text_value(settings.HEDGE_MODE) or "") == "off":
            return 1
        return max(1, int(settings.number(settings.HEDGE_MAX_LEGS, float(decide.MAX_LEGS))))
    except Exception:  # noqa: BLE001
        return decide.MAX_LEGS


def home_model_of(kwargs: Any, identity: str) -> str:
    """The model as the call wrote it (its request), else the identity's model part."""
    return str((kwargs or {}).get("model") or str(identity or "").split(":", 1)[-1])


def _around_unlisted(identity: str, origin: str, lane: str, written: str, provider: str, home_base: str,
                     job: bool) -> Tuple[Optional[List[Tuple[str, str, str]]], List[str]]:
    """``(siblings, ladder)`` of a call on a model of no list, or ``(None, [])``: its own name and address are the call's.

    H10: a background job on such a model (a pinned lite one) may still move down its lane's list; its filter decides which
    entries (off the chat's buckets, or with spare). 1.9.1.9 (owner point 420): a chat on a model picked there goes on to the
    main and the list too, as ``ladder`` always said. Until then it was asked alone, one key after the other."""
    from . import fallback_chain
    try:
        bare = f"{provider}:{written}".lower()
        if not job and fallback_chain._same(identity.lower(), bare):
            origin = bare if fallback_chain._same(origin, bare) else origin        # the pool's suffix is not of its name
        order = list(fallback_chain.ladder(origin, lane=lane))
        if len(order) < 2 or not fallback_chain._same(identity.lower(), order[0]):
            return None, []
        suffix, mine_url = identity[len(order[0]):], home_base.rstrip("/")
        siblings = [(order[0], written, suffix)]
        for entry in order[1:]:
            src = fallback_chain.entry_source(entry)
            if entry.split(":", 1)[0] == provider and src is not None and (not src[1] or src[1].rstrip("/") == mine_url):
                siblings.append((entry, src[0], suffix))
        return siblings, order
    except Exception:  # noqa: BLE001
        return None, []


class Walk:
    """One API call's walk of the list (see the module docstring)."""

    def __init__(self, transport: Any, call: Any, *, stream: bool, identity: str, keys: List[str],
                 clock: Optional[Callable[[], float]] = None, ledger: Optional[decide.Ledger] = None,
                 stats: Any = None, max_wait_s: Optional[float] = None, aux: Optional[str] = None,
                 aux_filter: Optional[Callable[[List["_Entry"]], List["_Entry"]]] = None) -> None:
        T = _t()
        self.t = transport
        self.call = call
        self.stream = stream
        # the transport's own clock and sleep (a test's fake time moves both; the shipped path is real time)
        self.clock = clock if clock is not None else (lambda: _t().time.monotonic())
        self._sleep = getattr(transport, "_sleep", None) or (lambda s: _t().time.sleep(s))  # the transport's seam
        self.home_ident = str(identity or "")
        self.store = getattr(transport, "ledger_store", None) or STORE
        self.ledger = ledger if ledger is not None else self.store.ledger()
        self.entries: Dict[str, _Entry] = {}
        self.order: List[str] = []
        self._raw: Dict[Tuple[str, str], str] = {}
        self._build(identity, keys, aux_filter)
        try:        # B0.6: the re-test interval of a daily refusal is the user's setting (stock 3600 s)
            from .. import settings as _settings
            decide.DAILY_COOLDOWN_S = float(_settings.number(_settings.DAILY_COOLDOWN, 3600.0))
            decide.MAX_HOLD_S = float(_settings.number(_settings.MAX_HOLD, 3600.0))      # 1.9.1.6: the longest any key rests
            kinds.UNSIZED_REST_S = float(_settings.number(_settings.UNSIZED_THROTTLE_REST, 30.0))  # 1.9.1.6: so is this
        except Exception:  # noqa: BLE001
            pass
        self.stats = stats if stats is not None else HealthStats(
            identity_of=lambda e: self.entries[e].ident if e in self.entries else e,
            reasoning_of=lambda e: self.entries[e].reasoning if e in self.entries else False)
        try:
            messages = (getattr(call, "kwargs", None) or {}).get("messages")
        except Exception:  # noqa: BLE001
            messages = None
        try:
            tokens, weight = T._prompt_size(getattr(call, "kwargs", None) or {})
        except Exception:  # noqa: BLE001
            tokens = weight = 0
        background = aux is not None or getattr(call, "channel", "main") != "main"
        self.cs = decide.CallState(conv=decide.conversation_fp(messages), started_at=self.clock(), stream=stream,
                                   aux=aux, max_wait_s=max_wait_s, tokens=tokens, weight=weight,
                                   fan=decide.fan_copies(stream, background, _legs_cap()))
        if aux is None:     # 1.9.1.0 defect E: the chat lane's candidates, for the panel's "next reply"
            note = getattr(transport, "note_chat_cands", None)
            if callable(note):
                try:
                    note(self.cands, self.stats, self.ledger)
                except Exception:  # noqa: BLE001
                    pass
        self.first_refusal: Optional[Tuple[BaseException, str, str, Any]] = None
        #: the first refusal of a key or an account in this call (what goes back when no wait can fix it)
        self.first_key_refusal: Optional[Tuple[BaseException, str, str, Any]] = None
        self.last_error: Optional[BaseException] = None
        self.last_kind = ""
        self.last_status: Any = None
        self.requests = 0           # the reply's own requests ("answered on request 2"); its copies are apart
        self.copies = 0             # 1.9.1.5: the fan's copies sent; each starts differently (``reshape.vary_copy``)
        self._copies_said: Set[str] = set()     # what beside the reply already has its one Events row
        self.won: Optional[_Entry] = None
        self.won_role = ""
        self.won_late = 0.0         # seconds between the request the winner is a copy of and the winner (0.0: no copy)
        self.current: _Entry = self.entries[self.order[0]] if self.order else None  # type: ignore[assignment]
        self._call_bad: Set[Tuple[str, str]] = set()
        self._marks: Set[Tuple[str, str]] = set()           # of those, the ones ``_unstick`` may take off
        self._transient: Set[Tuple[str, str]] = set()
        self._held: Dict[Tuple[str, str], float] = {}       # keys a pick could not use, held for a moment
        self._carousel_wake = 0.0
        self._last_entry: Optional[str] = None
        self._activity: Optional[Dict[str, Any]] = None     # 1.9.1.3: the last live line, re-sent at the win
        #: what the core said to wait for, noted just before ``hand_over`` is asked (H10 judges a job's wait)
        self.wait_until: Optional[float] = None
        self.wait_why = ""
        #: the longest a request of this call may set as its own ``timeout`` (a background job's time left), or None
        self.request_bound: Optional[Callable[[Any], Optional[float]]] = None   # entry -> its bound
        #: entry -> the core kind of its last refusal in this call (H13: why the reply moved)
        self._refused_kind: Dict[str, str] = {}
        self._denied: Dict[Tuple[str, str], Any] = {}     # (entry or "*", key) -> its denial's status, or _ONE_MODEL
        self._agreed: Dict[str, Dict[str, Tuple[str, Any]]] = {}   # entry -> key -> (kind, status) of this call

    def _wake_or(self, until: Optional[float]) -> Optional[float]:
        """The core's wait end, or sooner when the carousel's held keys come back first."""
        if self._carousel_wake and (until is None or self._carousel_wake < until):
            return self._carousel_wake
        return until

    # -- the candidates ------------------------------------------------------------------------------------------
    def _build(self, identity: str, keys: List[str], aux_filter: Optional[Callable]) -> None:
        from . import fallback_chain
        from .carousel import fingerprint
        try:
            from .hedging import reasoning_model
        except Exception:  # noqa: BLE001
            reasoning_model = None   # type: ignore[assignment]
        call = self.call
        kwargs = getattr(call, "kwargs", None) or {}
        provider = str(getattr(call, "provider", "") or identity.split(":", 1)[0])
        try:
            home_base = str(call.home_base_url()) if hasattr(call, "home_base_url") else ""
        except Exception:  # noqa: BLE001
            home_base = ""
        try:
            wire = str(call.wire_name()) if hasattr(call, "wire_name") else "chat_completions"
        except Exception:  # noqa: BLE001
            wire = "chat_completions"
        try:
            origin = self.t._origin_of(call, identity)
        except Exception:  # noqa: BLE001
            origin = identity.lower()

        def is_reasoning(model: str) -> bool:
            try:
                return bool(reasoning_model(model, dict(kwargs, model=model))) if reasoning_model else False
            except Exception:  # noqa: BLE001
                return False

        lane = _lane_of(self.t, call)       # 1.9.0.9 (RULES P17): a task with a model of its own walks its own lane
        siblings = _siblings_of(self.t, identity, origin, lane)
        try:
            ladder = list(fallback_chain.ladder(origin, lane=lane)) if siblings else []
        except Exception:  # noqa: BLE001
            ladder = []
        if not siblings:
            job = aux_filter is not None or bool(lane)
            siblings, ladder = _around_unlisted(identity, origin, lane, home_model_of(kwargs, identity), provider,
                                                home_base, job)
        home_model = str(kwargs.get("model") or identity.split(":", 1)[-1])
        home_domain = reshape.domain_of(home_base, provider)
        out: List[_Entry] = []
        if not siblings:
            out.append(_Entry(identity.lower(), identity, home_model, provider, home_base, home_domain, list(keys),
                              True, True, is_reasoning(home_model), True, wire))
        else:
            same = {e: (written, suffix) for e, written, suffix in siblings}
            for entry in ladder or [e for e, _w, _s in siblings]:
                if entry in same:
                    written, suffix = same[entry]
                    ident = entry + suffix
                    model = home_model if fallback_chain._same(identity.lower(), entry) else written
                    out.append(_Entry(entry, ident, model, provider, home_base, home_domain, list(keys), True, True,
                                      is_reasoning(model), fallback_chain._same(origin, entry), wire))
                    continue
                other = entry.split(":", 1)[0]
                source = fallback_chain.entry_source(entry)
                written = source[0] if source else entry.split(":", 1)[-1]
                base = source[1] if source else ""
                ok, other_keys = False, []
                try:
                    if hasattr(call, "entry_servable") and call.entry_servable(entry):
                        other_keys = list(call.entry_keys(entry))
                        ok = bool(other_keys)
                except Exception:  # noqa: BLE001
                    ok = False
                if ok and not base:
                    try:
                        from .. import facade as _facade
                        spot = _facade.entry_spot(entry)
                        base = spot[2] if spot else ""
                    except Exception:  # noqa: BLE001
                        base = ""
                out.append(_Entry(entry, entry, written, other, base, reshape.domain_of(base, other), other_keys,
                                  False, ok, is_reasoning(written), fallback_chain._same(origin, entry), wire))
            if not any(e.main and e.servable for e in out) and out:
                # 1.9.1.9: the reply began on an account (or on a wire this call does not speak): its first fallback leads
                next((e for e in out if e.servable), out[0]).main = True
        if len(out) > 1 and _stays(identity):
            # "Never switch": no other model is a candidate, a leg or a move - only the model the reply runs on
            mine = [e for e in out if fallback_chain._same(identity.lower(), e.entry)] or out[:1]
            out = mine[:1]
            out[0].main = True
        if aux_filter is not None:
            try:
                out = list(aux_filter(out)) or out[:1]
            except Exception:  # noqa: BLE001
                pass
        _in_turns(out)
        for e in out:
            fps = []
            for k in e.keys:
                if not k:
                    continue
                fp = fingerprint(k)
                self._raw[(e.entry, fp)] = k
                fps.append(fp)
            e.fps = tuple(fps)
            if e.entry not in self.entries:
                self.entries[e.entry] = e
                self.order.append(e.entry)

    @property
    def cands(self) -> List[decide.Candidate]:
        return [self.entries[e].candidate() for e in self.order]

    def _core_cands(self) -> List[decide.Candidate]:
        """The candidates the core decides on: with text on the screen only its model (as Agent Zero), so a 503 of
        that model is asked again on the one-model clock (``ONLY_RETRY_S``), not the list's probe clock."""
        cands = self.cands
        if self.cs.seen and self.cs.seen_entry:
            mine = [c for c in cands if c.entry == self.cs.seen_entry]
            if mine:
                return mine
        return cands

    def _settings_over(self, act: decide.Action, now: float) -> decide.Action:
        """The user's speed settings over the core's action (as Agent Zero's ``_kame_walk_filter``): racing off opens
        no request beside an open one, ``hedge_max_legs`` caps the open ones. At the stock cap (the core's own L8) a
        stalled call's leg passes, as it passes L8 (S1); a cap the user lowered holds it too. The fan's copies hold no
        place, and a lowered cap gets none (``decide.fan_copies``). Never raises."""
        try:
            own = len(self.cs.own_legs())
            if act.do != "send" or act.role == decide.FAN or not own:
                return act                      # the settings are read only when they can matter: not before the first send
            cap = _legs_cap()
            if own < cap:
                return act
            if act.why == decide.WHY_STALL and cap >= decide.MAX_LEGS:
                return act
            waits = [leg.started_at + decide.leg_ceiling_s(leg.entry, self.stats) for leg in self.cs.legs
                     if leg.first_sign_at is None]
            until = min([at for at in waits if at > now], default=now + decide.IDLE_CHECK_S)
            return decide.Action("wait", until=max(until, now + decide.MIN_WAIT_S), why="legs")
        except Exception:  # noqa: BLE001
            return act

    def _any_free(self) -> bool:
        """Is any key of this reply's candidates free of the call's own marks and of the carousel's holds? With text
        on the screen only its model counts; a model that refused the request is asked no more. True when unreadable."""
        try:
            bad, gone = self.cs.bad_keys, self.cs.refused_entries()
            for name in self.order:
                e = self.entries[name]
                if not e.servable or e.entry in gone \
                        or (self.cs.seen and self.cs.seen_entry and e.entry != self.cs.seen_entry):
                    continue
                if any(not decide.refused_key(bad, e.entry, fp) for fp in e.fps):
                    return True
            return False
        except Exception:  # noqa: BLE001
            return True

    def _unstick(self) -> None:
        """Plan 1.1, today's handling: a call's own marks never leave a reply with nothing to ask (a wait for ever; Agent
        Zero 958a15b). With no key free, those a bad credential, an empty balance or an empty answer put on one are taken
        off: it rests on the carousel's own time and is asked again. 1.9.1.6: also when it is the last free MODEL that
        goes, refusing the request; and every such mark, not the last one's alone."""
        if self._marks and not self._any_free():
            self.cs.bad_keys -= self._marks
            self._call_bad -= self._marks
            self._marks.clear()

    def _closed(self, e: _Entry, fp: str) -> bool:
        """Whether this key can answer nothing on this model until a person changes something: denied (1.8.2.7 H1: a bare
        denial carries the call's "*" mark, so it counts for every model of the call), not in its plan or country, or
        retired (refused at the door)."""
        raw = self._raw.get((e.entry, fp))
        return ((e.entry, fp) in self._denied or ("*", fp) in self._denied
                or bool((getattr(self.t, "_no_clock_fix", None) or {}).get((e.ident, raw)))
                or bool(self.t.engine.is_retired(e.ident, raw)))

    def _hopeless(self, now: float) -> Optional[WalkRaise]:
        """What no wait can fix (1.8.1.2 and 1.8.x, as Agent Zero's ``_kame_walk_hopeless``): every key of every
        model still in this call is ``_closed``, whatever closed each (one bad key beside keys denied the model:
        1.9.1.5 waited for ever, asking nothing). The first such refusal goes back, with the hint that retrying will
        not help."""
        if self.first_key_refusal is None:
            return None
        try:
            refused = self.cs.refused_entries()
            live = [e for e in (self.entries[n] for n in self.order)
                    if e.servable and e.entry not in refused and self.ledger.missing_until(e.entry) <= now]
            closed = [self._closed(e, fp) for e in live for fp in e.fps if (e.entry, fp) in self._raw]
            if not closed or not all(closed):
                return None
            T = _t()
            from .. import host_text
            exc, ident, kind, status = self.first_key_refusal
            return WalkRaise(T._with_retry_hint(host_text.take_off_the_advice(exc), kind=kind), "hopeless", ident,
                             kind, status)
        except Exception:  # noqa: BLE001
            return None

    def entry_of_model(self, model: Any) -> Optional[_Entry]:
        low = str(model or "").strip().lower()
        for e in self.order:
            if self.entries[e].model.strip().lower() == low:
                return self.entries[e]
        return None

    # -- the keys the carousel holds back ------------------------------------------------------------------------
    def _refresh_bad(self, now: float) -> None:
        """The core's view of a key: its own rests, plus (for this step) every key the carousel holds back - a rest
        ``_on_failure`` wrote, a retired credential, another profile's word (``shared_health``)."""
        engine = self.t.engine
        transient: Set[Tuple[str, str]] = set()
        wake = 0.0
        for name in self.order:
            e = self.entries[name]
            if not e.servable:
                continue
            for fp in e.fps:
                raw = self._raw.get((e.entry, fp))
                if raw is None:
                    continue
                try:
                    healthy = engine.healthy_count(e.ident, [raw]) > 0
                except Exception:  # noqa: BLE001
                    healthy = True
                if not healthy:
                    transient.add((e.entry, fp))
                    try:
                        back = engine.next_recovery_seconds(e.ident, [raw])
                    except Exception:  # noqa: BLE001
                        back = None
                    if back is not None:
                        at = now + max(0.05, float(back))
                        wake = at if wake == 0.0 else min(wake, at)
        for item, until in list(self._held.items()):
            if until > now:
                transient.add(item)
                wake = until if wake == 0.0 else min(wake, until)
            else:
                self._held.pop(item, None)
        self._transient = transient
        self._carousel_wake = wake
        self.cs.bad_keys = set(self._call_bad) | transient

    def _note_call_bad(self) -> None:
        self._call_bad = {b for b in self.cs.bad_keys if b not in self._transient}

    # -- sending -------------------------------------------------------------------------------------------------
    def _request_for(self, e: _Entry, request: Dict[str, Any], why: str) -> Optional[Dict[str, Any]]:
        base = self.current
        if base is None or e.entry == base.entry:
            kwargs = dict(request)
        else:
            kwargs = reshape.for_entry(request, base.spot(), e.spot())
            if kwargs is None:
                return None
        if why == decide.WHY_CACHE or self.ledger.no_cache(e.entry):
            kwargs = _strip_cache(kwargs)
        if any(leg.entry == e.entry for leg in self.cs.legs):   # beside another of its model: not in that one's queue
            kwargs = reshape.vary_copy(kwargs, self.requests + self.copies)
        bound = self.request_bound(e) if self.request_bound is not None else None
        asked = kwargs.get("timeout")
        if bound is not None and isinstance(asked, (int, float)) and not isinstance(asked, bool) and bound < asked:
            kwargs = dict(kwargs, timeout=bound)        # a new dict: Hermes' own request is never touched
        return kwargs

    def _ready(self, act: decide.Action, request: Dict[str, Any], attempt: int,
               now: float) -> Optional[Tuple[_Entry, Dict[str, Any], str, str, Any]]:
        """What the core's send needs to leave: ``(entry, request, key, the key's fingerprint, client)``. ``None``: it
        cannot, what stopped it is noted, and the walk asks the core again."""
        from .carousel import fingerprint
        e = self.entries.get(act.entry or "")
        if e is None:
            return None
        kwargs = self._request_for(e, request, act.why)
        if kwargs is None:
            e.servable = False      # foreign for this call: Hermes alone can serve it
            return None
        key = self._pick(act, e)
        if key is None:
            return None
        fp = fingerprint(key)
        try:
            return e, kwargs, key, fp, self._client(e, key, attempt)
        except Exception as exc:  # noqa: BLE001 - no client: that key is refused as a dead connection
            if act.role == decide.FAN:
                self._hold(act, e, ())
            else:
                self.refused(e, key, exc, attempt, streamed=False, first_byte=False, started=now, now=now,
                             read=("rotate", "other", None), leg=_unopened(act, fp, now))
            return None

    def _hold(self, act: decide.Action, e: _Entry, fps: Any) -> None:
        """A send found no key it could use: the core leaves ``fps`` out for a moment. A copy (the fan) that cannot
        leave is skipped instead: the key it wanted is the one the reply asks next, so it must stay free."""
        if act.role == decide.FAN:
            self.cs.copied(e.entry)
            return
        for fp in fps:
            self._held[(e.entry, fp)] = self.clock() + PICK_HOLD_S

    def _pick(self, act: decide.Action, e: _Entry) -> Optional[str]:
        T = _t()
        allowed = [self._raw[(e.entry, fp)] for fp in act.keys if (e.entry, fp) in self._raw]
        if act.role != decide.LEAD:
            allowed = T._backup_keys(self.call, allowed, e.keys)      # E3: a subscription is never raced; E4
            if act.why != decide.WHY_STALL:     # S1 may reuse a key of the call: the core chose it (decisions/0006)
                allowed = self._off_open_groups(e, allowed)           # 1.8.2.4: never the open leg's quota group
        if not allowed:
            self._hold(act, e, act.keys)
            return None
        if act.why == decide.WHY_AGAIN:     # the pool still rests this key for its day: the core asks that very one
            return allowed[0]
        try:
            from .. import settings
            spread = not settings.is_on(settings.SPREAD_DISABLED)
        except Exception:  # noqa: BLE001
            spread = True
        try:
            key, status = self.t.engine.select(e.ident, allowed, spread=spread)
        except Exception:  # noqa: BLE001
            key, status = (allowed[0], "SUCCESS")
        if not key or status != "SUCCESS":
            from .carousel import fingerprint
            self._hold(act, e, [fingerprint(raw) for raw in allowed])
            return None
        return key

    def _off_open_groups(self, e: _Entry, allowed: List[str]) -> List[str]:
        """``allowed`` without the keys the user grouped (``key_quota_groups``) with a key an open leg of this entry
        holds: they share that project's quota and its refusals (1.8.2.4, as 1.9.0.6 filtered every backup)."""
        open_keys = [self._raw.get((e.entry, leg.key)) for leg in self.cs.legs if leg.entry == e.entry]
        open_keys = [k for k in open_keys if k]
        if not open_keys:
            return allowed
        try:
            from .pacing import PACER
            return [k for k in allowed if not any(PACER.same_scope(k, o) for o in open_keys)]
        except Exception:  # noqa: BLE001
            return allowed      # a failing question never shrinks the pool

    def _client(self, e: _Entry, key: str, attempt: int) -> Any:
        if e.same:
            return self.call.client_for(key, attempt)
        return self.call.entry_client(e.entry, key, attempt)

    def _note_send(self, act: decide.Action, e: _Entry, key: str, fp: str, now: float) -> decide.Leg:
        leader = self.cs.leader()
        self.ledger.sent(e.entry, fp, self.cs.conv, e.domain, at=now, role=act.role or decide.LEAD,
                         bucket=act.bucket, lead=leader.entry if leader is not None else None)
        leg = self.cs.open(act, fp, now)
        self.store.changed()
        self.requests += not leg.copy
        self.copies += leg.copy
        try:
            self.t._count_request(self.call, e.ident)
        except Exception:  # noqa: BLE001
            pass
        if act.role in (decide.LEG, decide.PROBE, decide.FAN):
            # the cost readout's extra requests (Agent Zero's ``_kame_ledger``): the first 1.9.0.7 builds counted only
            # the replies, so the panel said +0% while legs went out. Another model is a race, the reply's own model a
            # backup.
            try:
                T = _t()
                self.t._tally(T._SPEED_BACKUP if e.main or act.why == decide.FAN else T._SPEED_RACE)
            except Exception:  # noqa: BLE001
                pass
        try:
            from .. import runtime
            from .carousel import fingerprint as _fp
            runtime.note_sent(self.call.provider, self.call.entry_id(key) if e.same else "", _fp(key),
                              now=time.time())
        except Exception:  # noqa: BLE001
            pass
        self._say_send(act, e, fp, now)
        return leg

    def _say_copy(self, act: decide.Action, e: _Entry, fp: str) -> None:
        """One Events row of a kind for what a reply sends beside its own path (the fan) or to a spent key, one each would bury
        the rest: the first other model, more of the list, the copies of a model, a model's keys called used up. The live
        line of a copy stays on the request it is beside."""
        if act.why == decide.WHY_AGAIN:
            said, reason = "again " + e.entry, "today's quota looked used up - its keys are asked again, one at a time"
        elif act.why == decide.FAN:
            said, reason = e.entry, "also asked on other free keys - the first to answer is shown"
        elif self.cs.raced < 2:
            said, reason = "race", "asked beside the reply - the first to answer is shown"
        else:
            said, reason = "list", "no answer yet - more of your list is asked too; the first to answer is shown"
        if said in self._copies_said:
            return
        self._copies_said.add(said)
        try:
            _t()._emit(self.call, "sent", identity=e.ident, key=fp, reason=reason)
        except Exception:  # noqa: BLE001 - a row must never cost a reply
            logger.debug("kame: could not write the copies' row", exc_info=True)

    def _send_row(self, act: decide.Action, e: _Entry, fp: str, kind: str, reason: str) -> None:
        if act.why == decide.WHY_AGAIN:
            self._say_copy(act, e, fp)
        else:
            _t()._emit(self.call, kind, identity=e.ident, key=fp, reason=reason)

    def _say_send(self, act: decide.Action, e: _Entry, fp: str, now: float) -> None:
        """One Events row per request, in the words of 1.9.0.6 (the live line is ``_publish``'s)."""
        if act.role == decide.FAN:
            self._say_copy(act, e, fp)
            return
        T = _t()
        call = self.call
        label = T.model_label(e.ident)
        lead = self.cs.legs[0] if len(self.cs.legs) > 1 else None
        lead_label = T.model_label(self.entries[lead.entry].ident) if lead and lead.entry in self.entries else ""
        role, why = act.role, act.why
        try:
            if role == decide.LEAD and self.requests <= 1:
                kind, reason = "sent", f"{self.t.engine.healthy_count(e.ident, e.keys)} of {len(e.keys)} key(s) ready"
            elif role == decide.LEAD:
                prev = self._last_entry
                if prev and prev != e.entry:
                    kind, reason = "switch", f"{T.model_label(self.entries[prev].ident)} could not answer - " \
                                             f"{label} is answering"
                else:
                    kind, reason = "switch", f"the last key did not answer - asking this one (try {self.requests})"
            elif role == decide.PROBE:
                kind, reason = "switch", (f"{label} was busy a moment ago - asked again beside {lead_label}; "
                                          "the first to answer is shown")
            elif role == decide.RETRY and why == decide.WHY_CACHE:
                kind, reason = "switch", f"{label} refused its cache - asked again without it"
            elif role == decide.RETRY:
                kind, reason = "switch", f"every model of your list was busy - {label} is asked again"
            elif why == decide.WHY_SPEED:
                kind, reason = "switch", (f"{label} is usually much faster - asked beside {lead_label}; "
                                          "the first to answer is shown")
            elif why == decide.WHY_REPLACE:
                kind, reason = "switch", f"a request beside {lead_label} failed - {label} takes its place"
            else:
                waited = now - (self.cs.legs[0].asked_at if self.cs.legs else now)
                kind, reason = "switch", (f"no first word after {waited:.1f}s - {label} races it; "
                                          "the first to answer is shown")
            self._send_row(act, e, fp, kind, reason)
        except Exception:  # noqa: BLE001 - a row must never cost a reply
            logger.debug("kame: could not write the send row", exc_info=True)
        prev = self._last_entry
        self._last_entry = e.entry if role == decide.LEAD else self._last_entry
        try:
            activity = {
                "kind": "calling", "identity": e.ident, "model": label, "attempt": self.requests,
                "healthy": self.t.engine.healthy_count(e.ident, e.keys), "keys": len(e.keys),
                "started_at": time.time() - (self.clock() - self.cs.started_at), "key": fp,
                "role": role, "legs": len(self.cs.legs), "asking": self._asking(e),
            }
            activity.update(self._why_moved(role, e, prev, lead_label, label))
            self._activity = activity
            T._show(self.t, call, activity)
            self.t._say_attempt(call, e.ident, e.keys, self.requests)       # Hermes' status row, 1.8.1.8's words
        except Exception:  # noqa: BLE001
            pass

    def _asking(self, e: Optional["_Entry"] = None) -> List[str]:
        """1.9.1.3 (owner point 138): the models asked right now - the open requests of this reply, the one just sent
        included - for the rings' "answering" halo. ``identity`` is only the request sent LAST (a probe, or a model
        asked beside the lead while the lead still answers). Never raises."""
        out: List[str] = []
        try:
            for leg in self.cs.legs:
                ent = self.entries.get(leg.entry)
                if ent is not None and ent.ident not in out:
                    out.append(ent.ident)
            if e is not None and e.ident not in out:
                out.append(e.ident)
        except Exception:  # noqa: BLE001
            pass
        return out

    def _why_moved(self, role: str, e: "_Entry", prev: Optional[str], lead_label: str, label: str) -> Dict[str, Any]:
        """1.9.0.7 (H13): the live line's state when the reply is not simply asking its own model - another model
        answers because the first is overloaded, out of today's quota, or slower right now (R1a), or a model is
        asked beside the lead. ``{}``: the plain ``calling`` line."""
        T = _t()
        main = next((x for x in self.entries.values() if x.main), None)
        if role in (decide.LEG, decide.PROBE) and lead_label:
            lead = self.cs.legs[0].entry if self.cs.legs else ""
            if lead != e.entry and self._refused_kind.get(lead) == decide.DAY_SPENT:
                # D1 (decisions/0003): the next model asked beside a model refused for the day says why
                return {"kind": "out_of_day", "model": lead_label, "next": label}
            return {"kind": "beside", "main": lead_label}
        if role != decide.LEAD:
            return {}
        if prev and prev != e.entry and prev in self.entries:
            gone = self._refused_kind.get(prev, "")
            prev_label = T.model_label(self.entries[prev].ident)
            if gone == decide.MODEL_BUSY:
                return {"kind": "overloaded", "main": prev_label}
            if gone == decide.DAY_SPENT:
                return {"kind": "out_of_day", "model": prev_label, "next": label}
        if main is not None and main.entry != e.entry:
            try:
                slow = self.ledger.slow_state(main.entry)
            except Exception:  # noqa: BLE001
                slow = None
            if slow and slow[0]:
                return {"kind": "slower", "main": T.model_label(main.ident)}
            if self.ledger.model_state(main.entry).get("state") == "busy":
                return {"kind": "overloaded", "main": T.model_label(main.ident)}
        return {}

    # -- refusals ------------------------------------------------------------------------------------------------
    def _terminal(self, e: _Entry, key: str, verdict: str, kind: str, status: Any) -> bool:
        """Whether this refusal says the REQUEST is at fault: the port read it so (``raise``), or every key of the
        model refused this call the same way with a kind that may end a turn - 1.8.x's proof by unanimity
        (``KameTransport._pool_agrees_it_is_the_request``), which the walk lost in H5: without it a request every key
        refused with an unknown error was asked for ever (test_1_9_0_7_pool_agrees)."""
        if verdict == "raise":
            return True
        told = self._agreed.setdefault(e.entry, {})
        told[key] = (kind, status)
        try:
            return bool(_t().KameTransport._pool_agrees_it_is_the_request(told, e.keys, kind, status))
        except Exception:  # noqa: BLE001 - the proof is optional; without it the walk goes on
            return False

    def _as_stated(self, e: _Entry, key: str, k: kinds.Kind) -> kinds.Kind:
        """1.9.1.6: a per-minute refusal with the wait the provider stated, as ``_on_failure`` just read it in any of its
        forms (an SDK field, a header, the body, "try again in 7m12s"). ``kinds`` alone reads Google's ``retryDelay``:
        from 1.9.0.7 to 1.9.1.5 the walk rested every other provider's key 30 s, whatever it had asked for."""
        if k.kind != decide.MINUTE_SPENT:
            return k
        try:
            left = self.t._stated_back[(e.ident, key)] - _t().time.time()
        except (AttributeError, KeyError, TypeError):       # nothing was stated
            return k
        if left >= decide.DAY_STATED_S - 1.0:
            # 1.9.1.9: no minute lasts an hour. "limit: 0 ... per minute", back in 6 h, is a key out for the day: the next
            # model is asked beside it at once (D1), where a minute's refusal walked his 14 keys first
            return k._replace(kind=decide.DAY_SPENT, retry_after_s=max(left, decide.DAY_STATED_S))
        return k._replace(retry_after_s=max(0.0, left))

    def _teach(self, e: _Entry, exc: BaseException, k: Any, fp: str, now: float, role: Optional[str],
               leg: Optional[decide.Leg], kind: str = "") -> Tuple[decide.Refusal, bool]:
        """A refusal in the ledger and, unless the call is over for it (``role``), in the call: ``(refusal, whether it
        was a sign of its model)`` - one reply's copies are one sign (``decide.note_refusal``)."""
        from .. import host_text
        free, limit = "", 0
        if k.kind in (decide.DAY_SPENT, decide.MINUTE_SPENT):
            free, limit = kinds.quota_said(exc, host_text.without_advice)
        r = decide.Refusal(k.kind, e.entry, fp, now, retry_after_s=k.retry_after_s, bucket=k.bucket_named,
                           tokens=self.cs.tokens if k.kind == decide.TOO_BIG else 0, free=free, limit=limit,
                           one_model=k.kind in (decide.CREDENTIAL, decide.BILLING)
                           and kinds.of_one_model(kind, exc, host_text.without_advice))
        sign = True
        if role is not None:
            self.ledger.refused(r, self.cs.conv, e.domain, pool_size=len(e.keys))
        else:
            sign = decide.note_refusal(self.cs, self.ledger, r, leg=leg, domain=e.domain, pool_size=len(e.keys))
        if not _MISMATCH_LOGGED[0] and int(decide.BUCKET_MISMATCHES.get("n", 0) or 0) > 0:
            _MISMATCH_LOGGED[0] = True
            logger.warning("kame: a daily refusal named another model than the one asked (%s); only that key and "
                           "model rest", decide.BUCKET_MISMATCHES.get("last"))
        return r, sign

    def refused(self, e: _Entry, key: str, exc: BaseException, attempt: int, *, streamed: bool, first_byte: bool,
                started: float, word_at: Optional[float] = None, now: Optional[float] = None,
                read: Optional[Tuple[str, str, Any]] = None, role: Optional[str] = None,
                leg: Optional[decide.Leg] = None) -> decide.Refusal:
        """One refusal of a request of this call: read by ``_on_failure`` (recorded, the key rested on the carousel),
        written in ``calls.jsonl``, mapped onto a core kind and taught to the ledger and the call. ``role``: given for
        a request no longer in the call (a probe heard after the call was answered, R6): the model and the key learn
        the refusal, the call does not (``_heard_refused``). ``leg``: the request's own core leg (two of one call may
        share a model and a key, decisions/0006; one never opened is a leg the call does not hold). A copy's refusal
        (the fan) moves the reply nowhere: no rotation, and not why the reply changed model."""
        T = _t()
        # read before the refusal may give a copy the lead
        own = role != decide.WHY_TRY and (leg is None or leg.role != decide.FAN)
        from .. import timings
        from .carousel import fingerprint
        call = self.call
        now = self.clock() if now is None else now
        fp = fingerprint(key)
        if read is None:
            try:
                credential = T.counted_as(call.entry(key) if e.same else None, key)
            except Exception:  # noqa: BLE001
                credential = ""
            try:
                call._kame_asked_again = getattr(leg, "why", None) == decide.WHY_AGAIN      # no second row for it
                verdict, kind, status = self.t._on_failure(e.ident, key, exc, e.ident, attempt, streamed, False,
                                                           call=call, credential_id=credential)
            except Exception:  # noqa: BLE001 - the reading itself failed: a dead connection of that key
                logger.debug("kame: could not read a refusal", exc_info=True)
                verdict, kind, status = "rotate", "other", None
        else:
            verdict, kind, status = read
        k = kinds.to_kind(exc, kind, status=status, stream_started=streamed, first_byte=first_byte,
                          terminal=self._terminal(e, key, verdict, kind, status))
        k = self._as_stated(e, key, k)
        # the panel's and /kame's "rotations": the old loop counted each move off a refused key; the walk does here
        self.t.rotations = getattr(self.t, "rotations", 0) + own * _moves_key(verdict, k.kind)
        try:
            rest_s = self.t.engine.next_recovery_seconds(e.ident, [key])
            rest_source = self.t.engine.unsized_backoff_label(e.ident, key) or None   # 1.8.1.0: the rung is visible
        except Exception:  # noqa: BLE001
            rest_s, rest_source = None, None
        try:
            timings.record(identity=e.ident, key_fingerprint=fp, attempt=attempt, outcome=verdict, kind=kind,
                           status_code=status, started_at=started, ended_at=now, first_sign_at=word_at,
                           rest_s=rest_s, rest_source=rest_source,
                           call_id=str(getattr(call, "_kame_call_id", "") or ""),
                           channel=getattr(call, "channel", "main"), task=str(getattr(call, "task", "") or ""),
                           **self._row_fields(e, fp, k.kind, role=role, leg=leg))
        except Exception:  # noqa: BLE001
            logger.debug("kame: could not write a refusal row", exc_info=True)
        carried = self.cs.carried
        r, sign = self._teach(e, exc, k, fp, now, role, leg, kind)
        if role is not None:
            return self._heard_refused(e, r)
        self.requests += self.cs.carried - carried      # a copy already out took its place: the reply's next request
        self._note_call_bad()
        self._note_denied(e, fp, r, kind, status)
        if k.kind in (decide.CREDENTIAL, decide.BILLING):
            if self.first_key_refusal is None:
                self.first_key_refusal = (exc, e.ident, kind, status)
            self._marks |= {("*", fp), (decide.paid_from(e.entry), fp), (e.entry, fp)}
        if k.kind in (decide.CREDENTIAL, decide.BILLING, *_REQUEST_KINDS):
            self._unstick()
        self.store.changed()
        if k.kind in _REQUEST_KINDS and self.first_refusal is None:
            self.first_refusal = (exc, e.ident, kind, status)
        self.last_error, self.last_kind, self.last_status = exc, kind, status
        if own:
            self._refused_kind[e.entry] = k.kind
        if sign and k.kind in (decide.MODEL_BUSY, decide.DEAD_CONNECTION):
            self._health_bad(e)
        return r

    def _note_denied(self, e: _Entry, fp: str, r: decide.Refusal, kind: str, status: Any) -> None:
        """What a denial closed for its key: one model, when its words name it (1.9.1.6), or every model of the call.
        Any other refusal of the key takes the note back."""
        self._denied.pop((e.entry, fp), None)
        self._denied.pop(("*", fp), None)
        if kind == "denied":
            self._denied[(e.entry if r.one_model else "*", fp)] = _ONE_MODEL if r.one_model else status

    def empty(self, e: Optional[_Entry], key: str) -> None:
        """1.9.1.1 K1 (owner point 117): the winner ended with nothing at all. The core learns it as Agent Zero's walk
        already told it: the call moves to the next usable model at once and the model waits behind in this
        conversation (``decide.Ledger.empty``). With no other key the walk may use, the key stays allowed (the port's
        empty budget bounds it): never a wait with nothing to ask. Never raises."""
        if e is None:
            return
        try:
            from .carousel import fingerprint
            fp = fingerprint(key)
            self.cs.refused(decide.Refusal(decide.EMPTY, e.entry, fp, self.clock()))
            self._note_call_bad()
            self._marks.add((e.entry, fp))
            self._unstick()
        except Exception:  # noqa: BLE001
            logger.debug("kame: could not note an empty answer", exc_info=True)

    def _health_bad(self, e: _Entry) -> None:
        """A busy or dead sign in the model's record (the panel's and the next calls' order). Never raises."""
        try:
            _t().HEALTH.note(e.ident, False, call_id=getattr(self.call, "_kame_call_id", None))
        except Exception:  # noqa: BLE001
            pass

    def _heard_refused(self, e: _Entry, r: decide.Refusal) -> decide.Refusal:
        """R6: the refusal of a probe heard after its call was answered. Its model and key learned it (the carousel's
        rest, its row, the ledger); the call, answered and gone, learns nothing."""
        if r.kind in (decide.MODEL_BUSY, decide.DEAD_CONNECTION):
            self._health_bad(e)
        self.store.changed()
        return r

    def forget_request_refusals(self) -> None:
        """The continuation is asked again in another shape (a provider that refuses the prefill, 1.1.2): the
        refusals of the request itself were about the old shape, so the core may ask the same models again."""
        self.cs.refusals = [r for r in self.cs.refusals if r.kind != decide.REQUEST_FAULT]
        self.first_refusal = None

    def _row_fields(self, e: _Entry, fp: str, outcome: str, role: Optional[str] = None,
                    leg: Optional[decide.Leg] = None) -> Dict[str, Any]:
        """The calls.jsonl fields of 1.9.0.7 (H9), when ``timings.record`` takes them. ``role``: the leg's, when it
        already left the call state (a probe heard after the win); ``leg``: the request's own, as in ``refused``. A
        model asked because nobody has timed it is written as ``try``, apart from the reply's own copies (``fan``)."""
        try:
            from .. import timings
            if not getattr(timings, "TAKES_LEG_FIELDS", False):
                return {}
        except Exception:  # noqa: BLE001
            return {}
        if role is None:
            if leg is None:
                leg = next((l for l in self.cs.legs if l.entry == e.entry and l.key == fp), None)
            role = _role_of(leg) if leg else ""
        if self.cs.aux:
            role = "aux"
        return {"role": role, "entry": e.entry, "conv": self.cs.conv[:8], "passed": self.cs.passed or "",
                "bucket": self.ledger.bucket_of(e.entry), "leg_outcome": outcome}

    def raise_for(self, act: decide.Action) -> WalkRaise:
        """What Hermes gets when the core ends the reply."""
        T = _t()
        from .. import host_text
        call = self.call
        why = act.why or ""
        if why == decide.USER_STOP:
            try:
                return WalkRaise(call.cancel_error(), why)
            except Exception:  # noqa: BLE001
                return WalkRaise(InterruptedError("the request was cancelled"), why)
        if why == "max_wait" and self.cs.aux:
            return WalkRaise(self.last_error or TimeoutError("background job budget"), why, self.home_ident,
                             self.last_kind)      # the port stops the job with its own words (H10)
        if why == "max_wait":
            from ..core.carousel import format_duration
            waited = self.clock() - self.cs.started_at
            try:
                T._emit(call, "gave_up", identity=self.home_ident,
                        reason=f"no model of your list could answer for {format_duration(waited)} - "
                               f"max_total_wait_seconds is {format_duration(self.cs.max_wait_s or 0.0)}")
            except Exception:  # noqa: BLE001
                pass
            if self.last_error is not None:      # the user's own bound: the provider's last refusal goes back
                return WalkRaise(T._with_retry_hint(host_text.take_off_the_advice(self.last_error),
                                                    kind=self.last_kind), why, self.home_ident, self.last_kind,
                             self.last_status)
            error = ConnectionError(f"kame: no model of your list could answer for {format_duration(waited)}, "
                                    "past max_total_wait_seconds")
            return WalkRaise(T._with_retry_hint(error), why, self.home_ident)
        if self.first_refusal is not None:
            exc, ident, kind, status = self.first_refusal
            return WalkRaise(host_text.take_off_the_advice(exc), why, ident, kind, status)
        if self.last_error is not None:
            return WalkRaise(host_text.take_off_the_advice(self.last_error), why, self.home_ident, self.last_kind)
        return WalkRaise(ConnectionError("kame: no model of your list can serve this request"), why,
                         self.home_ident)

    def _judge_loser(self, e: _Entry, started: float, now: float) -> None:
        """model_health's rule: a leg still silent past its p95 while another leg won is a failure of its model
        (cold: past its leg trigger); anything shorter, or a leg that is speaking (its caller looks), says nothing."""
        T = _t()
        try:
            p95 = self.stats.first_word_q(e.entry, 0.95)
            limit = p95 if p95 is not None else decide.trigger_s(e.candidate(), self.stats)
            if now - started >= limit:
                T.HEALTH.note(e.ident, False, call_id=getattr(self.call, "_kame_call_id", None))
        except Exception:  # noqa: BLE001
            pass

    def _close_loser(self, e: _Entry, fp: str, started: float, now: float, outcome: str, attempt: int,
                     word_at: Optional[float] = None, leg: Optional[decide.Leg] = None,
                     by: Optional[decide.Leg] = None) -> None:
        """A request that did not carry the reply: closed, judged and written. ``by``: the one that did. A request whose
        own model answered on another key says nothing against the model, nor does a copy (the fan): the request it
        copies is the one judged."""
        from .. import timings
        fields = self._row_fields(e, fp, outcome, leg=leg)    # before the leg leaves the call state: its role
        self.cs.close(e.entry, fp, leg)
        copied = leg is not None and leg.role == decide.FAN
        silent = leg is None or leg.first_sign_at is None       # never spoke, or began and froze (``_held_turn``)
        if outcome == "lost" and silent and not copied and not (by is not None and by.entry == e.entry):
            self._judge_loser(e, started, now)
        elif outcome == "empty" and leg is not None and leg.why == decide.WHY_TRY:
            self._health_bad(e)         # nothing to time: a model that answers with nothing is not tried on every reply
        try:
            if getattr(timings, "TAKES_LEG_FIELDS", False):
                timings.record(identity=e.ident, key_fingerprint=fp, attempt=attempt, outcome=outcome,
                               started_at=started, ended_at=now, first_sign_at=word_at,
                               call_id=str(getattr(self.call, "_kame_call_id", "") or ""),
                               channel=getattr(self.call, "channel", "main"),
                               task=str(getattr(self.call, "task", "") or ""), **fields)
        except Exception:  # noqa: BLE001
            pass

    def _hear(self, e: _Entry, fp: str, key: str, started: float, age: float, attempt: int,
              look: Callable[[], Optional[Tuple[str, Any]]], close: Callable[[], None],
              signs: Callable[[], Tuple[Optional[float], Optional[float]]] = lambda: (None, None),
              leg: Optional[decide.Leg] = None) -> None:
        """R6 (MECHANISMS M4; 1.8.4.2 S1e): a probe that lost the race is heard, not cut. Its first word comes after
        the reply's own, so cut at the win it could never show that its model serves again: one 503 kept the main off
        the list for good (live A/B 2026-12-04). So is a model nobody has timed (1.9.1.5, ``decide.WHY_TRY``): cut, it
        would never be timed. On a thread of its own it is heard until ``look`` says it worked
        (``("ok", None)``: a working chunk or an answer), failed (``("failed", exc)``) or ended with no word
        (``("end", None)``), or for ``decide.hear_s`` from its send (``age`` seconds ago); then ``close`` ends it and
        ``_heard`` notes the verdict. The reply never waits for it. ``signs``: its (first chunk, first word) times.
        ``leg``: its core leg, as in ``refused``."""
        fields = self._row_fields(e, fp, "lost", leg=leg)     # before the leg leaves the call state: its role
        self.cs.close(e.entry, fp, leg)
        steps = max(1, int((max(0.0, decide.hear_s(e.entry, self.stats) - age)) / HEAR_STEP_S + 0.999))
        home = os.environ.get("HERMES_HOME", "")
        ledger = self.ledger

        def judge() -> None:
            seen = None
            pause = threading.Event()             # real time even under a test's frozen clock
            try:
                for _step in range(steps):
                    seen = look()
                    if seen is not None:
                        break
                    pause.wait(HEAR_STEP_S)
                else:
                    seen = look()
            except Exception:  # noqa: BLE001 - a judge never raises; what it could not read teaches nothing
                seen = ("end", None)
            finally:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
            # a verdict belongs to the home and ledger it was heard for (a test that moved on, a moved home: dropped)
            if os.environ.get("HERMES_HOME", "") != home or self.store.ledger() is not ledger:
                return
            first_at, word_at = signs()
            self._heard(e, fp, key, started, attempt, seen, fields, first_at, word_at)

        threading.Thread(target=judge, name="kame-probe-heard", daemon=True).start()

    def _end_loser(self, e: _Entry, fp: str, sl: Any, leg: Any, now: float, attempt: int, by: Any) -> None:
        """A stream leg that lost the race to ``by``: a probe, or a model nobody has timed, is heard to its first word
        (R6, MECHANISMS M4), any other closed and written as ``lost``."""
        if _to_hear(leg):
            self._hear_leg(e, fp, sl, attempt, leg)
            return
        sl.abort()
        self._close_loser(e, fp, sl.started, now, "lost", attempt, sl.word_at, leg=leg, by=by)

    def _end_lost_request(self, e: _Entry, fp: str, leg: Any, key: str, started: float, now: float, attempt: int,
                          look: Callable[[], Optional[Tuple[str, Any]]]) -> None:
        """A request without a stream that lost the race: a probe is heard to its answer (R6; the request is left to
        finish anyway), any other written as ``lost``."""
        if _to_hear(leg):
            self._hear(e, fp, key, started, max(0.0, now - started), attempt, look, lambda: None, leg=leg)
            return
        self._close_loser(e, fp, started, now, "lost", attempt, leg=leg)

    def _hear_leg(self, e: _Entry, fp: str, sl: Any, attempt: int, leg: Optional[decide.Leg] = None) -> None:
        """``_hear`` for a stream leg: its first working chunk (text, a tool call or reasoning) is the model serving."""
        def look() -> Optional[Tuple[str, Any]]:
            if sl.word_at is not None:
                return ("ok", None)
            if sl.failed is not None:
                return ("failed", sl.failed)
            if sl.ended_at is not None:
                return ("end", None)
            return None
        self._hear(e, fp, sl.key, sl.started, max(0.0, _t().time.monotonic() - sl.started), attempt, look, sl.abort,
                   lambda: (sl.first_at, sl.word_at), leg=leg)

    def _heard_answer(self, e: _Entry, tried: bool, started: float, word_at: Optional[float],
                      faster: Optional[str]) -> None:
        """A request that lost was heard to its first word: a model nobody had timed is timed by it; a busy one answered
        again, and leads the next reply unless ``faster`` beat it clearly (R1a)."""
        T = _t()
        if tried:
            if word_at is not None:
                T.KameTransport._remember_first_word(self.call, e.ident, e.reasoning, word_at - started)
        elif faster:
            other = T.model_label(self.entries[faster].ident if faster in self.entries else faster)
            logger.info("kame: %s answered again beside the last reply, but slower than %s - the next replies "
                        "start on %s for a while", T.model_label(e.ident), other, other)
        else:
            logger.info("kame: %s answered again beside the last reply - the next reply starts on it",
                        T.model_label(e.ident))

    def _heard(self, e: _Entry, fp: str, key: str, started: float, attempt: int, seen: Optional[Tuple[str, Any]],
               fields: Dict[str, Any], first_at: Optional[float], word_at: Optional[float]) -> None:
        """R6: note what hearing a lost probe found (``_hear``): a failure is read as any refusal of the model and the
        key (``refused(role=...)``); else ``decide.note_heard`` (ok: the busy state ends; silence: one more busy
        sign), the model's record, and the request's one row in calls.jsonl. A model nobody had timed (``try``) is timed
        by its first word; its silence is no busy sign, only an answer it did not give, which ends the tries a while."""
        T = _t()
        from .. import timings
        now, tried = self.clock(), fields.get("role") == decide.WHY_TRY
        try:
            if seen is not None and seen[0] == "failed":
                self.refused(e, key, seen[1], attempt, streamed=first_at is not None, first_byte=first_at is not None,
                             started=started, word_at=word_at, now=now, role=fields.get("role") or decide.PROBE)
                return
            verdict = decide.HEARD_SILENT if seen is None else (decide.HEARD_OK if seen[0] == "ok" else None)
            # 1.9.1.3: its first working chunk, so a main back but slower than the winner does not lead again
            faster = decide.note_heard(self.ledger, e.entry, fp, verdict if verdict == decide.HEARD_OK or not tried
                                       else None, self.cs.conv, e.domain, at=now, first_at=word_at, sent_at=started)
            if verdict is not None or tried:
                T.HEALTH.note(e.ident, verdict == decide.HEARD_OK,
                              call_id=getattr(self.call, "_kame_call_id", None))
            if verdict == decide.HEARD_OK:
                self._heard_answer(e, tried, started, word_at, faster)
            self.store.changed()
            if getattr(timings, "TAKES_LEG_FIELDS", False):
                timings.record(identity=e.ident, key_fingerprint=fp, attempt=attempt, outcome="lost",
                               started_at=started, ended_at=now, first_sign_at=word_at,
                               call_id=str(getattr(self.call, "_kame_call_id", "") or ""),
                               channel=getattr(self.call, "channel", "main"),
                               task=str(getattr(self.call, "task", "") or ""), **fields)
        except Exception:  # noqa: BLE001 - a verdict must never cost anything else
            logger.debug("kame: could not note a heard probe", exc_info=True)

    def _internal_log(self) -> None:
        n = int(decide.INTERNAL_ERRORS.get("n", 0))
        if n > _INTERNAL_LOGGED[0]:
            _INTERNAL_LOGGED[0] = n
            logger.warning("kame: the decision core met an internal error (%s); it waited and asked again",
                           decide.INTERNAL_ERRORS.get("last"))

    # -- the race (streams) --------------------------------------------------------------------------------------
    def _end_overdue(self, calls: _HeldCalls, live: Dict[Any, Any], now: float, attempt: int) -> None:
        """The dead legs (silent past their ceiling, L7) end as ``dead_connection``; one that began a call or has its answer
        ready is not one, however old: the answer watch is its judge (``_held_turn``)."""
        for core_leg in decide.overdue_legs(self.cs, self.stats, now):
            sl = next((s for s, v in live.items() if v[2] is core_leg), None)
            if sl is None:
                self.cs.close(core_leg.entry, core_leg.key, core_leg)
                continue
            if sl in calls.open or sl in calls.ready:
                continue
            e, _fp, _leg = live.pop(sl)
            sl.abort()
            ceiling = decide.leg_ceiling_s(e.entry, self.stats)
            self.refused(e, sl.key, DeadLeg(f"kame: no sign from {_t().model_label(e.ident)} for "
                                            f"{ceiling:.0f}s - the connection is taken for dead"),
                         attempt, streamed=sl.first_at is not None, first_byte=sl.first_at is not None,
                         started=sl.started, word_at=sl.word_at, now=now,
                         read=("rotate", "timeout", None), leg=core_leg)

    def _held_turn(self, calls: _HeldCalls, live: Dict[Any, Any], race_q: Any, now: float) -> Any:
        """One look at the tool calls being written: the request whose turn came, or ``None``. One silent for the answer
        limit is cut, as an answer is; one silent for less is a silent request again for the core, which asks beside it."""
        for sl in calls.gone_quiet(now, calls.quiet_s):
            sl.abort()
            race_q.put((sl, "error", _t()._AnswerWatch(calls.quiet_s).error()))
        for sl in calls.stuck(now):
            live[sl][2].first_sign_at = None
        return calls.turn(now)

    def _next(self, calls: _HeldCalls, now: float, cut_at: Optional[float] = None) -> decide.Action:
        """The core's next action. While a tool call is being written nothing is asked; while one is open nothing but the
        user ends the reply (it was over at the call's first piece before 1.9.1.6). ``cut_at``: when an answer was cut that
        another model may go on with (``decide.others_go_on``)."""
        if calls.goes_on(now):
            return decide.Action("wait", why="legs")
        act = None if cut_at is None else decide.others_go_on(self.cs, self.cands, self.ledger, self.stats, now, cut_at)
        if act is None:
            act = decide.next_action(self.cs, self._core_cands(), self.ledger, self.stats, now)
        act = self._settings_over(act, now)
        self._internal_log()
        return decide.Action("wait", why="legs") if act.do == "raise" and calls.open else act

    def _is_free(self, e: _Entry, fp: str) -> bool:
        """Whether a provider called this key free for this model."""
        return self.ledger.is_free(fp, self.ledger.bucket_of(e.entry))

    def _close_paid(self, calls: _HeldCalls, live: Dict[Any, Any], sl: Any, now: float, attempt: int) -> None:
        """A tool call begins: the requests beside it on keys no provider called free would cost money, and close as at a
        win. The others stay open until a call is whole."""
        by = live[sl][2]
        for other, (e, fp, leg) in list(live.items()):
            if other is not sl and not self._is_free(e, fp):
                live.pop(other)
                calls.drop(other)
                self._end_loser(e, fp, other, leg, now, attempt, by)

    def _silent_line(self, live: Dict[Any, Any]) -> None:
        """The live line of a reply nobody has answered yet."""
        T, call, current = _t(), self.call, self.current
        extras = [f"{T.model_label(other.ident)} is asking too"
                  for other in {self.entries.get(getattr(s, "entry_name", ""), None) for s in live}
                  if other is not None and other is not current]
        try:
            self.t._say_silent_wait(call, current.ident if current else self.home_ident, current.keys if current else [],
                                    getattr(call, "_kame_started", self.cs.started_at), extras)
        except Exception:  # noqa: BLE001
            pass

    def race(self, request: Dict[str, Any], progress: Any, attempt: int, *, seen_entry: Optional[str] = None,
             hand_over: Optional[Callable[[], Optional[BaseException]]] = None,
             before_send: Optional[Callable[[], None]] = None,
             others_request: Optional[Dict[str, Any]] = None) -> Iterator[Any]:
        """Open the legs the core asks for and return ``(stream, key, started, entry)`` of the winner: the first leg
        that shows text or a whole tool call (or, for an empty or reasoning-only reply, the leg that ended). A generator: it
        yields keep-alives and the provisional winner's live thoughts. Raises ``WalkRaise`` when the core ends the
        reply; ``hand_over`` may return an exception to raise instead of waiting (H7). ``others_request``: how another model
        is asked to go on with the text of ``seen_entry`` (``decide.others_go_on``); ``None``: only that one may."""
        T = _t()
        call = self.call
        cs = self.cs
        cs.seen = seen_entry is not None
        cs.seen_entry = seen_entry
        cs.new_race()
        cut_at = self.clock() if others_request is not None else None
        if seen_entry is not None and seen_entry in self.entries:
            self.current = self.entries[seen_entry]
        else:
            base = self.entry_of_model((request or {}).get("model"))
            if base is not None:
                self.current = base
        race_q: "queue.Queue" = queue.Queue()
        live: Dict[Any, Tuple[_Entry, str, decide.Leg]] = {}
        wire = getattr(call, "wire", None)
        provisional = None
        last_work = self.clock()
        winner = None
        calls = _HeldCalls(self.t._answer_quiet_s(call), lambda leg: self._is_free(*live[leg][:2]))
        try:
            guard = self.t._quiet_bound(self.home_ident, self.current.reasoning if self.current else False)
        except Exception:  # noqa: BLE001
            guard = None
        last_beat = self.clock()
        silent_next = last_beat + getattr(T, "_SILENT_LINE_EVERY_S", 5.0)

        def live_now(payload: Any, waiting: bool) -> bool:
            if wire is None or not wire.live(payload):
                return False
            from .. import wires
            if getattr(wire, "live_in_order", True) and (waiting or wires._view_finish(payload)):
                return False
            return True

        def close_all(outcome: str) -> None:
            now = self.clock()
            for sl, (e, fp, leg) in list(live.items()):
                sl.abort()
                self._close_loser(e, fp, sl.started, now, outcome, attempt, sl.word_at, leg=leg)
            live.clear()

        try:
            for _guard in range(1_000_000):
                now = self.clock()
                if call.cancelled():
                    close_all("user_stop")
                    raise WalkRaise(call.cancel_error(), decide.USER_STOP)
                self._end_overdue(calls, live, now, attempt)
                if provisional not in live:
                    provisional = None
                if provisional is not None and guard and now - last_work >= guard:
                    pv = live.get(provisional)
                    if pv is not None and pv[2].first_sign_at is not None:
                        pv[2].first_sign_at = None      # gone quiet mid-thought: silent again, a leg may join
                winner = self._held_turn(calls, live, race_q, now)
                if winner is not None:
                    break
                provisional = calls.holder or provisional
                self._refresh_bad(now)
                hopeless = self._hopeless(now)
                if hopeless is not None:
                    close_all("lost")
                    raise hopeless
                act = self._next(calls, now, cut_at)
                if act.do == "send":
                    if before_send is not None:
                        before_send()           # a background job's budget (H10); raises to stop
                    asks = request if others_request is None or act.entry == seen_entry else others_request
                    ready = self._ready(act, asks, attempt, now)
                    if ready is None:
                        continue
                    e, kwargs, key, fp, client = ready
                    sl = T._StreamLeg(race_q, key, client, is_hedge=(act.role != decide.LEAD))
                    sl.race_kind = act.role
                    sl.entry_name = e.entry
                    if e.entry != (self.current.entry if self.current else e.entry):
                        sl.cross = e.ident
                        sl.cross_model = e.model
                    sl.start(call.wire, kwargs)          # the request first; the rows and the live line after it
                    core_leg = self._note_send(act, e, key, fp, now)
                    live[sl] = (e, fp, core_leg)
                    continue
                if act.do == "raise":
                    close_all("lost")
                    raise self.raise_for(act)
                if hand_over is not None and not live:
                    self.wait_until, self.wait_why = self._wake_or(act.until), act.why
                    handed = hand_over()
                    if handed is not None:
                        raise handed
                until = min(act.until if act.until is not None else now + POLL_S, calls.next_look(now))
                if self._carousel_wake:
                    until = min(until, self._carousel_wake)
                timeout = max(0.01, min(until - now, last_beat + KEEPALIVE_S - now, POLL_S))
                try:
                    if not live and race_q.empty():
                        self._sleep(timeout)        # nothing in flight: a plain wait on the transport's clock
                        raise queue.Empty
                    sl, kind, payload = race_q.get(timeout=timeout)
                except queue.Empty:
                    t_now = self.clock()
                    if (provisional is None and getattr(call, "channel", "main") == "main"
                            and t_now >= silent_next and live):
                        silent_next = t_now + getattr(T, "_SILENT_LINE_EVERY_S", 5.0)
                        self._silent_line(live)
                    if t_now - last_beat >= KEEPALIVE_S:
                        last_beat = t_now
                        yield T._KEEPALIVE
                    continue
                if sl not in live:
                    continue                    # a leg already closed
                e, fp, core_leg = live[sl]
                t_now = self.clock()
                if kind == "chunk":
                    if calls.reads(sl, payload):
                        sl.buffer.append(payload)
                        core_leg.first_sign_at = core_leg.first_sign_at or t_now
                        if calls.wins(sl, payload, t_now):
                            winner = sl
                            break
                        progress.stir()
                        if calls.takes_the_lead(sl):
                            # its silence is judged as a call's (``_held_turn``), not as a thought's
                            provisional, last_work = sl, float("inf")
                            self._close_paid(calls, live, sl, t_now, attempt)
                        continue
                    if not T._carries_answer(payload):
                        if sl is provisional:
                            if live_now(payload, bool(sl.buffer)):
                                progress.stir()
                                last_beat = t_now
                                yield payload
                            else:
                                sl.buffer.append(payload)
                        elif provisional is None and len(live) == 1 and not sl.buffer and live_now(payload, False):
                            progress.stir()     # alone in the race: a word-less chunk goes out as unraced
                            last_beat = t_now
                            yield payload
                        else:
                            sl.buffer.append(payload)
                        continue
                    if core_leg.first_sign_at is None:
                        core_leg.first_sign_at = t_now
                    if provisional is None:
                        provisional = sl
                        last_work = t_now
                        for other, (oe, ofp, oleg) in list(live.items()):
                            if other is sl or oleg.first_sign_at is not None:
                                continue
                            live.pop(other, None)
                            # L7: the silent legs close at the provisional winner (a probe is heard, R6)
                            self._end_loser(oe, ofp, other, oleg, t_now, attempt, core_leg)
                        kept = []
                        for held in sl.buffer:
                            if live_now(held, bool(kept)):
                                progress.stir()
                                last_beat = t_now
                                yield held
                            else:
                                kept.append(held)
                        sl.buffer = kept
                    if sl is provisional:
                        last_work = t_now
                        if live_now(payload, bool(sl.buffer)):
                            progress.stir()
                            last_beat = t_now
                            yield payload
                        else:
                            sl.buffer.append(payload)
                    else:
                        sl.buffer.append(payload)
                    continue
                sl.done = True
                if kind == "end" and sl in calls.open:
                    payload = T._ToolCallLeftOpen("the stream ended inside a tool call")
                elif kind == "end":
                    if sl in calls.ready:
                        continue                # whole, and waiting its turn
                    if sl is provisional or len(live) == 1:
                        winner = sl             # an empty or reasoning-only reply: the port's empty rules
                        break
                    live.pop(sl, None)
                    self._close_loser(e, fp, sl.started, t_now, "empty", attempt, sl.word_at, leg=core_leg)
                    continue
                # a failure of one leg
                if calls.drop(sl) and len(live) == 1:
                    sl.error, winner = payload, sl      # a cut call with nobody beside it: the transport asks it again whole
                    break
                live.pop(sl, None)
                if sl is provisional:
                    provisional = None
                self.refused(e, sl.key, payload, attempt, streamed=sl.first_at is not None,
                             first_byte=sl.first_at is not None, started=sl.started, word_at=sl.word_at, now=t_now,
                             leg=core_leg)
            else:  # pragma: no cover - the loop always ends on a win or a raise
                raise WalkRaise(ConnectionError("kame: the walk made no progress"), "internal")
        except BaseException:
            for sl in list(live):
                if sl is not winner:
                    sl.abort()
            raise

        # -- the win ---------------------------------------------------------------------------------------------
        now = self.clock()
        e, fp, core_leg = live.pop(winner)
        self.won_late = core_leg.started_at - core_leg.asked_at
        # judged at its first piece, not at the end of its call: how soon it spoke is what the core compares
        decide.note_win(cs, self.cands, self.ledger, self.stats, e.entry, fp, calls.said.get(winner, now),
                        first_word_s=(winner.word_at or now) - winner.started + self.won_late)
        self.store.changed()
        # a copy of a model no request of the reply's own is out on (another model's, or each of them failed) is the
        # reply's next request ("answered on request 2"); one that was only quicker is the same request, and nothing was
        # saved from an error. ``refused`` counted the copy that took a refused request's place
        self.requests += core_leg.role == decide.FAN and not any(x.entry == e.entry for x in cs.own_legs())
        for other, (oe, ofp, oleg) in list(live.items()):
            # one that had its answer ready spoke in time: it says nothing against its model (``by`` itself: not judged)
            self._end_loser(oe, ofp, other, oleg, now, attempt, oleg if other in calls.ready else core_leg)
        live.clear()
        self.won_role = _role_of(core_leg)
        cs.close(e.entry, fp, core_leg)
        self._win(e, winner)
        if winner.word_at is not None:      # its own: a call another request began, and lost, stirred ``progress`` before
            progress.first_sign_at = winner.word_at
        return T._RaceStream(winner, race_q, calls.quiet_s), winner.key, winner.started, e

    def won_row_fields(self, fp: str) -> Dict[str, Any]:
        """The H9 fields of the winner's ``answered`` row (empty while ``timings`` does not take them)."""
        if self.won is None:
            return {}
        try:
            from .. import timings
            if not getattr(timings, "TAKES_LEG_FIELDS", False):
                return {}
        except Exception:  # noqa: BLE001
            return {}
        return {"role": "aux" if self.cs.aux else (self.won_role or decide.LEAD), "entry": self.won.entry,
                "conv": self.cs.conv[:8], "passed": self.cs.passed or "",
                "bucket": self.ledger.bucket_of(self.won.entry), "leg_outcome": "won"}

    def _win(self, e: _Entry, leg: Any) -> None:
        call = self.call
        self.won = e
        self._last_entry = e.entry
        try:
            setattr(call, "_kame_conv", self.cs.conv)       # 1.9.1.8: the chat's mark in the record, for ``self_view``
        except Exception:  # noqa: BLE001
            pass
        try:
            # 1.9.1.3 (owner point 138): the losers are closed; only the winner is asked now. 1.9.1.6: a background job's
            # win says nothing, a reply may have started beside it (``transport._show``)
            if self._activity and getattr(call, "channel", "main") != "secondary":
                T = _t()
                T._publish(self.t, dict(self._activity, asking=[e.ident]))
        except Exception:  # noqa: BLE001
            pass
        try:
            if e.ident != self.home_ident:
                setattr(call, "_kame_answered_by", e.ident)
                setattr(call, "_kame_answered_model", e.model)
            if getattr(leg, "response", None) is not None:
                call.attach_response(leg.response)
        except Exception:  # noqa: BLE001
            pass

    # -- once (non-streaming, H6) --------------------------------------------------------------------------------
    def once(self, request: Dict[str, Any], attempt: int, *, create: Callable[[Any, Dict[str, Any]], Any],
             is_empty: Callable[[Any], bool], host_cancel: Optional[Callable[[], bool]] = None,
             hand_over: Optional[Callable[[], Optional[BaseException]]] = None,
             before_send: Optional[Callable[[], None]] = None) -> Tuple[Any, str, float, "_Entry"]:
        """The same walk for a non-streaming call: each leg is a thread running ``create(client, kwargs)``; the first
        answer wins, the others are left to finish on their own (a paid request is never thrown away: a late
        answer is simply not used). Returns ``(result, key, started, entry)``. ``host_cancel`` tells whether a
        cancel came from Hermes' stale timer (H6) - then the legs keep running."""
        call = self.call
        cs = self.cs
        cs.stream = False
        done_q: "queue.Queue" = queue.Queue()
        live: Dict[int, Tuple[_Entry, str, decide.Leg, str, float]] = {}
        seq = [0]
        base = self.entry_of_model((request or {}).get("model"))
        if base is not None:
            self.current = base

        results: Dict[int, Tuple[str, Any]] = {}      # R6: what a probe that lost got, for its judge

        def run(n: int, client: Any, kwargs: Dict[str, Any]) -> None:
            try:
                result = create(client, kwargs)
                results[n] = ("ok", result)
                done_q.put((n, "ok", result))
            except BaseException as exc:  # noqa: BLE001 - judged by the walk
                results[n] = ("error", exc)
                done_q.put((n, "error", exc))

        def heard(n: int) -> Callable[[], Optional[Tuple[str, Any]]]:
            def look() -> Optional[Tuple[str, Any]]:
                got = results.get(n)
                if got is None:
                    return None
                if got[0] == "error":
                    return ("failed", got[1])
                return ("end", None) if is_empty(got[1]) else ("ok", None)
            return look

        while True:
            now = self.clock()
            if call.cancelled() and not (host_cancel is not None and host_cancel()):
                for n, (e, fp, leg, _k, started) in list(live.items()):
                    self._close_loser(e, fp, started, now, "user_stop", attempt, leg=leg)
                live.clear()
                raise WalkRaise(call.cancel_error(), decide.USER_STOP)
            for core_leg in decide.overdue_legs(cs, self.stats, now):
                n = next((m for m, v in live.items() if v[2] is core_leg), None)
                if n is None:
                    cs.close(core_leg.entry, core_leg.key, core_leg)
                    continue
                e, fp, _l, key, started = live.pop(n)
                self.refused(e, key, DeadLeg("kame: no answer past the leg's ceiling"), attempt, streamed=False,
                             first_byte=False, started=started, now=now, read=("rotate", "timeout", None),
                             leg=core_leg)
            self._refresh_bad(now)
            hopeless = self._hopeless(now)
            if hopeless is not None:
                for n, (e, fp, leg, _k, started) in list(live.items()):
                    self._close_loser(e, fp, started, now, "lost", attempt, leg=leg)
                live.clear()
                raise hopeless
            if live and not done_q.empty():
                act = decide.Action("wait", until=now + POLL_S, why="legs")    # an answer in hand is read first
            else:
                act = self._settings_over(decide.next_action(cs, self._core_cands(), self.ledger, self.stats, now),
                                          now)
            self._internal_log()
            if act.do == "send":
                if before_send is not None:
                    before_send()
                ready = self._ready(act, request, attempt, now)
                if ready is None:
                    continue
                e, kwargs, key, fp, client = ready
                seq[0] += 1
                import contextvars
                ctx = contextvars.copy_context()
                threading.Thread(target=ctx.run, args=(run, seq[0], client, kwargs), name="kame-walk-leg",
                                 daemon=True).start()
                core_leg = self._note_send(act, e, key, fp, now)
                live[seq[0]] = (e, fp, core_leg, key, now)
                continue
            if act.do == "raise":
                for n, (e, fp, leg, _k, started) in list(live.items()):
                    self._close_loser(e, fp, started, now, "lost", attempt, leg=leg)
                live.clear()
                raise self.raise_for(act)
            if hand_over is not None and not live:
                self.wait_until, self.wait_why = self._wake_or(act.until), act.why
                handed = hand_over()
                if handed is not None:
                    raise handed
            until = act.until if act.until is not None else now + POLL_S
            if self._carousel_wake:
                until = min(until, self._carousel_wake)
            try:
                if not live and done_q.empty():
                    self._sleep(max(0.01, min(until - now, POLL_S)))
                    raise queue.Empty
                n, kind, payload = done_q.get(timeout=max(0.01, min(until - now, POLL_S)))
            except queue.Empty:
                continue
            if n not in live:
                continue
            e, fp, core_leg, key, started = live[n]
            t_now = self.clock()
            if kind == "ok":
                if is_empty(payload) and len(live) > 1:
                    live.pop(n, None)
                    self._close_loser(e, fp, started, t_now, "empty", attempt, leg=core_leg)
                    continue
                live.pop(n, None)
                core_leg.first_sign_at = t_now
                decide.note_win(cs, self.cands, self.ledger, self.stats, e.entry, fp, t_now,
                                first_word_s=t_now - started)
                self.store.changed()
                for m, (oe, ofp, ol, okey, ostarted) in list(live.items()):
                    self._end_lost_request(oe, ofp, ol, okey, ostarted, t_now, attempt, heard(m))
                live.clear()
                self.won_role = core_leg.role
                cs.close(e.entry, fp, core_leg)
                self._win(e, None)
                return payload, key, started, e
            live.pop(n, None)
            self.refused(e, key, payload, attempt, streamed=False, first_byte=False, started=started, now=t_now,
                         leg=core_leg)


__all__ = ["Walk", "WalkRaise", "DeadLeg", "KEEPALIVE_S"]
