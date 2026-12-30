"""The client Hermes is handed when it asks a provider profile for one.

Hermes builds every model client through ``ProviderProfile.create_client`` when
the profile supplies one (``agent_runtime_helpers._provider_supplied_client``,
and the same seam in ``auxiliary_client``). It is the documented way for a
plugin to bring its own transport, and the plugin catalog's rule 9 names
provider profiles as an allowed surface. The companion package
``hermes-kame-provider`` registers a profile per bundled API-key provider whose
``create_client`` lands in :func:`make_client` here.

The client has the shape Hermes already expects from that provider — a
``GeminiNativeClient`` for Google's native endpoint, an ``openai.OpenAI`` for
everything else — so every ``isinstance`` and attribute Hermes reads keeps
working. Only ``chat.completions.create`` is KAME's: it runs the request
through :class:`transport.KameTransport`, which chooses the key, reads every
refusal and moves to the next key. Each key gets its own inner client, built
the way Hermes builds one, and they share one keep-alive connection pool.

Nothing in Hermes is replaced or wrapped. If anything here cannot be built,
:func:`make_client` returns ``None`` and Hermes builds its own client exactly
as it would have without KAME.
"""

from __future__ import annotations

import logging
import os
import random
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from . import settings, wires
from .core import multikey
from .core.keys import parse_keys
from .core.carousel import Carousel, fingerprint
from .core.region import parse_region, region_from_overrides
from . import settings
from .transport import Call, KameTransport, attempt_read_timeout

logger = logging.getLogger(__name__)


#: Aux task pins Hermes gives its auxiliary models (``auxiliary_client.py``
#: and the provider profiles). Naming the task from the model puts a real
#: label on the Secondary tab's task column instead of "other" — and a
#: model that matches none of them is still auxiliary, just labelled by
#: what it is.
_AUX_MODEL_TASKS: Tuple[Tuple[str, str], ...] = (
    ("vision", "vision"),
    ("vl", "vision"),
    ("-v-", "vision"),
    ("flash", "title"),
    ("turbo", "title"),
    ("nano", "title"),
    ("mini", "compression"),
    ("haiku", "compression"),
)


def _guess_aux_task(model: str) -> str:
    """A readable task label for an auxiliary model, or ``"other"``.

    Heuristic and honest about it: the label feeds a display column, never
    a decision, so a wrong guess costs a wrong word on one row rather
    than a wrong route for a call.
    """
    text = str(model or "").strip().lower()
    for needle, task in _AUX_MODEL_TASKS:
        if needle in text:
            return task
    return "other"

#: One transport per plugin namespace — and so per Hermes profile home. The
#: carousel engine inside it is process-wide on purpose (``core.carousel.
#: ENGINE``): the owner's profiles share the same physical keys, and a key one
#: profile just saw refused is refused for the others too.
TRANSPORT = KameTransport(jitter=lambda: random.uniform(0.1, 1.5))


def note_rotating(rotating: bool) -> None:
    """What ``/kame`` and the snapshot say of this process. Nobody had set it since 1.9.0.7, so a working rotation read
    "not installed" (1.9.1.9, seen in the owner's Hermes)."""
    TRANSPORT.installed, TRANSPORT.reason = rotating, "active" if rotating else "not rotating"


#: How long a client trusts the key list it read before asking the pool again.
#: A request-scoped client lives for one turn or a few; this only bounds how
#: stale its list can get inside a long one.
KEYS_TTL_S = 30.0


def enabled() -> bool:
    """Whether KAME should supply clients at all. The escape hatches win."""
    return not (settings.is_on(settings.ROTATION_DISABLED) or settings.is_on(settings.CAROUSEL_DISABLED))


def _pool_name(provider: str, base_url: str = "") -> str:
    """The pool Hermes keeps this provider's keys in.

    A custom endpoint's profile is ``custom``, but Hermes pools its keys under
    ``custom:<name>`` (``credential_pool.get_custom_provider_pool_key``), which
    is the pool 1.8.1.8 read off the agent. Every other provider pools under
    its own name.
    """
    name = str(provider or "")
    if name == "custom" or name.startswith("custom:"):
        try:
            from agent.credential_pool import get_custom_provider_pool_key

            return get_custom_provider_pool_key(base_url or "") or name
        except Exception:
            logger.debug("kame: could not name the custom pool for %s", base_url, exc_info=True)
    return name


def _host_of(address: Any) -> str:
    """The host (and port) of an address, ``""`` when it names none. Two paths of one host are one place for a key."""
    try:
        from urllib.parse import urlsplit

        return urlsplit(str(address or "").strip()).netloc.rsplit("@", 1)[-1].lower()
    except Exception:
        return ""


def _row_host(row: Any) -> str:
    """Where Hermes says a pool row's key belongs; ``""``: the row names no address."""
    return _host_of(getattr(row, "runtime_base_url", None) or getattr(row, "base_url", None))


def _rows_of(rows: List[Any], base_url: str) -> List[Any]:
    """1.9.1.6: the rows whose key may go to ``base_url``. Once a row names that host, a row that names another is
    another company's or gateway's key (Hermes refuses the same swap: ``credential_pool_entry_serves_endpoint``). When
    none does, the address is a relay the user set for the chat and every row still goes to it."""
    here = _host_of(base_url)
    if not here or not any(_row_host(row) == here for row in rows):
        return rows
    return [row for row in rows if _row_host(row) in ("", here)]


def _pool_keys(provider: str, base_url: str = "") -> Tuple[List[str], Dict[str, Any]]:
    """``(keys, entry_by_key)`` from Hermes' own pool for ``provider``. Never raises."""
    keys: List[str] = []
    entries: Dict[str, Any] = {}
    provider = _pool_name(provider, base_url)
    try:
        from agent.credential_pool import load_pool

        pool = load_pool(provider)
        rows = _rows_of(list(pool.entries()) if pool is not None else [], base_url)
    except Exception:
        logger.debug("kame: could not read the %s pool", provider, exc_info=True)
        return keys, entries
    listed = []
    for entry in rows:
        try:
            raw = multikey.key_on(entry)
        except Exception:
            continue
        if not raw:
            continue
        parts, _rejected = multikey.split_value(raw)
        if len(parts) > 1:
            listed.append((parts, entry))
            continue
        if raw not in entries:
            entries[raw] = entry
            keys.append(raw)
    # A row holding a comma list only supplies the parts nobody else owns —
    # the 1.8.1.8 ``candidates`` rule, for the same reason.
    for parts, entry in listed:
        for part in parts:
            if part not in entries:
                entries[part] = entry
                keys.append(part)
    _note_shape(provider, rows, keys)
    return keys, entries


#: What each provider's pool turned out to be, the last time a client read it:
#: rows, keys after splitting, how many the host considers spent, and where
#: they came from. Numbers only — the panel's "is it even seeing my keys?"
#: card (1.6.0.0), fed from here now that ``pool_binding`` is gone.
SEEN_POOLS: Dict[str, Dict[str, Any]] = {}


def _fingerprints(keys: List[str]) -> List[str]:
    """The keys' fingerprints (``core.carousel.fingerprint``: six hex of a hash, never key material), sorted."""
    try:
        from .core.carousel import fingerprint

        return sorted({fingerprint(k) for k in keys if k})
    except Exception:  # pragma: no cover - a readout
        return []


def _note_shape(provider: str, rows: List[Any], keys: List[str]) -> None:
    try:
        if not rows and not keys:
            SEEN_POOLS.pop(provider, None)
            return
        origins = sorted({
            str(getattr(row, "source", "") or "?").split(":", 1)[0].split("#", 1)[0]
            for row in rows
        })
        SEEN_POOLS[provider] = {
            "provider": provider,
            "rows": len(rows),
            "keys": len(keys),
            "benched": sum(1 for row in rows if getattr(row, "last_status", None) == "exhausted"),
            "origin": ", ".join(origins),
            "split": len(keys) > len(rows),
            "at": time.time(),
            # 1.9.1.0 defect D: the keys' fingerprints (never a key), so every model's pool counts all of them
            "fps": _fingerprints(keys),
        }
        if len(SEEN_POOLS) > 32:  # pragma: no cover — bounded, never hit
            oldest = min(SEEN_POOLS, key=lambda name: SEEN_POOLS[name]["at"])
            SEEN_POOLS.pop(oldest, None)
        from .core.carousel import ENGINE

        ENGINE.recall(provider, keys)
    except Exception:  # pragma: no cover - a readout
        logger.debug("kame: could not note the pool shape", exc_info=True)


#: What makes a resolved credential a LIST: the separators ``core.keys`` splits on, and any whitespace
#: (it separates candidates in a paste, and no key contains one).
_SEPARATOR_IN_VALUE = re.compile(r"[,;|\s]")
#: What may be left of a value once its key is taken out and still leave a plain key (1.8.4.1, K1).
_ONLY_NOISE = re.compile(r"[,;|\s\"'\[\]()]*")


class _KeySource:
    """Every key this client may send, refreshed on a short clock."""

    def __init__(self, provider: str, api_key: str, base_url: str = "") -> None:
        self.provider = provider
        self.base_url = str(base_url or "")
        self.api_key = str(api_key or "").strip()
        self._lock = threading.Lock()
        self._keys: List[str] = []
        self._entries: Dict[str, Any] = {}
        self._read_at = 0.0

    def keys(self) -> List[str]:
        now = time.monotonic()
        with self._lock:
            if self._keys and now - self._read_at < KEYS_TTL_S:
                return list(self._keys)
        keys, entries = _pool_keys(self.provider, self.base_url)
        # The key Hermes resolved for this client is a working credential
        # whether or not the pool knows it — a comma-joined variable, a key
        # set by hand — and dropping it would narrow what Hermes would have sent.
        # 1.8.4.0 round 2 (F10): a line with a separator is never sent whole. It adds the keys the
        # pool's own parser reads from it (none when it parses to none: ``"K1,"`` is ``K1``,
        # ``",,"`` is nothing); only a value without a separator is kept as it is.
        # 1.8.4.1 (K1): a credential is cut only when the cut loses nothing but noise. ``12|secret``,
        # ``Bearer secret``, ``K1,short`` and ``short,tiny`` are one credential Hermes sends as it is
        # (1.8.3.1 sent them whole; 1.8.4.0 cut them, and a pool row holding the whole value then
        # added the cut piece as a phantom second key). A value with no separator is not looked at.
        if _SEPARATOR_IN_VALUE.search(self.api_key):
            parsed = parse_keys(self.api_key)[0]
            rest = self.api_key
            for part in parsed:
                rest = rest.replace(part, "")
            if len(parsed) >= 2 or _ONLY_NOISE.fullmatch(rest):
                wanted = parsed
            else:
                wanted = [self.api_key]
        else:
            wanted = [self.api_key] if self.api_key else []
        for part in wanted:
            if part not in entries:
                entries[part] = None
                keys.append(part)
        with self._lock:
            self._keys, self._entries, self._read_at = keys, entries, now
            return list(keys)

    def entry(self, key: str) -> Any:
        with self._lock:
            return self._entries.get(key)


def _api_key_type() -> str:
    """The host's name for a plain API-key credential (``AUTH_TYPE_API_KEY``)."""
    try:
        from agent.credential_pool import AUTH_TYPE_API_KEY

        return str(AUTH_TYPE_API_KEY)
    except Exception:
        # Without the host's constant the safe reading is its documented value;
        # any other type stays un-raced, so a wrong guess costs a backup, not a plan.
        return "api_key"


class _FacadeCall(Call):
    """One request: the transport's view of the client making it."""

    def __init__(self, client: "_KameMixin", kwargs: Dict[str, Any], wire: Any = wires.CHAT) -> None:
        self._client = client
        self.kwargs = dict(kwargs)
        # 1.8.2.8: the automatic first-token wait is for streams only - a call
        # that does not stream sends nothing until it is done.
        self.streaming = bool(self.kwargs.pop("stream", None))
        self.provider = client._kame_provider
        # 1.8.2.3: the region is part of the identity (PC-01). Read from
        # the endpoint URL this client actually calls, with the per-key
        # override setting consulted at call time so a panel edit applies
        # without a restart. ``global`` keeps the two-part identity every
        # earlier version wrote, so nothing churns for flat providers.
        base_url = str(getattr(client._kame_keys, "base_url", "") or "")
        model = str(self.kwargs.get("model") or "")
        # 1.8.2.3: per-key region overrides are consulted where the key
        # is known (the transport's key loop), not here — the override entry
        # is written against the key label the panel shows.
        self.region, self.region_source = parse_region(base_url, model)
        # 1.8.2.3: per-key region overrides, consulted at call time so a
        # panel edit applies without a restart. The entry is written
        # against the key label the panel shows (the key fingerprint).
        overrides = settings.text_value(settings.KEY_REGION_OVERRIDES)
        if overrides:
            for label in (fingerprint(k) for k in self._client._kame_keys.keys()):
                override = region_from_overrides(overrides, label)
                if override:
                    self.region, self.region_source = override, "override"
                    break
        self.identity = Carousel.identity(self.provider, model, self.region)
        # 1.8.2.3: channel + task for the Secondary Events tab. Priority:
        # an explicit client tag (the strongest signal — set by anything
        # that *knows* this client is auxiliary), then the ContextVar the
        # host or a wrapper may have set, then the model heuristic (an aux
        # call usually carries a model other than the session's chat
        # model; the fast/flash/vision pins Hermes gives aux tasks are
        # nameable, so the task column gets a real label, not "other").
        client_aux = bool(getattr(client, "_kame_is_aux_client", False))
        client_task = str(getattr(client, "_kame_aux_task", "") or "")
        slot = ""
        host_task = ""
        try:
            from .core.events import get_aux_slot, host_job
            slot = get_aux_slot()
            # 1.8.2.6: Hermes' own per-call marker — the signal that actually
            # reaches here (see ``core.events.host_aux_task``). Before it,
            # nothing ever tagged a call and every aux row landed on Main.
            # 1.9.1.6: the guess of the next message carries no marker, only its own question.
            host_task = host_job(self.kwargs)
        except Exception:
            slot = host_task = ""
        # 1.8.2.9 (decisions/0032 A2): a task NAMED by the client, a ContextVar or the host's own
        # marker may be treated as cosmetic (a title); one guessed from the model name never is.
        self.task_known = bool(client_task or slot or host_task)
        if client_aux:
            self.channel = "secondary"
            self.task = client_task or slot or host_task or _guess_aux_task(model)
        elif slot or host_task:
            self.channel = "secondary"
            self.task = slot or host_task
        else:
            main_model = str(getattr(client, "_kame_main_model", "") or "")
            if main_model and model and model.strip().lower() != main_model.strip().lower():
                self.channel = "secondary"
                self.task = _guess_aux_task(model)
            else:
                self.channel = "main"
                self.task = "chat"
        self.wire = wire
        self.response: Any = None

    def attach_response(self, response: Any) -> None:
        self.response = response

    def status_owner(self) -> str:
        # One client per agent, so one spinner throttle per conversation.
        return f"client:{id(self._client):x}"

    def keys(self) -> List[str]:
        return self._client._kame_keys.keys()

    def entry(self, key: str) -> Any:
        return self._client._kame_keys.entry(key)

    def may_back_up(self, key: str) -> bool:
        """E3 (1.8.4.0): only a plain API key is raced; a subscription credential never is.

        The rule is on the credential's TYPE as the host records it, never on the
        provider. A key set by hand has no entry and is a plain key.
        """
        entry = self.entry(key)
        if entry is None:
            return True
        kind = str(getattr(entry, "auth_type", "") or "")
        return not kind or kind == _api_key_type()

    def client_for(self, key: str, attempt: int) -> Any:
        return self._client._kame_inner(key, attempt, self.identity, self.kwargs, self.streaming)

    def cancelled(self) -> bool:
        # 1.9.0.2 (H1): a stop sent to the client this request runs on, or to the one it was cloned from.
        return self._client._kame_is_cancelled()

    def host_budget_s(self) -> Optional[float]:
        """1.9.0.7 (H6): the budget Hermes gave this non-streaming request (``timeout``: its read, which Hermes pins
        to its stale budget, ``chat_completion_helpers.direct_api_call``), or ``None``."""
        return host_budget_of(self.kwargs.get("timeout"))

    def host_stale_cancel(self, started: float) -> bool:
        """1.9.0.7 (H6): is the stop on this request Hermes' stale timer rather than the user's? The FIRST cancel
        arriving within ``STALE_CANCEL_SLACK_S`` of ``started + budget`` is the timer (it calls ``cancel()``,
        ``client_lifecycle._abort_request_slot_client``); a second cancel, or one at any other moment, is a stop."""
        if self.streaming:
            return False
        budget = self.host_budget_s()
        if budget is None:
            return False
        times = list(self._client.__dict__.get("_kame_cancel_times") or [])
        node, hops = self._client.__dict__.get("_kame_cancel_parent"), 0
        while node is not None and hops < 16:
            times += list(getattr(node, "__dict__", {}).get("_kame_cancel_times") or [])
            node, hops = getattr(node, "__dict__", {}).get("_kame_cancel_parent"), hops + 1
        if len(times) != 1:
            return False
        return abs(times[0] - (started + budget)) <= STALE_CANCEL_SLACK_S

    # -- 1.9.0.7 (H4): the other entries of the user's list ------------------------------------------------

    def home_base_url(self) -> str:
        return str(getattr(self._client._kame_keys, "base_url", "") or "")

    def wire_name(self) -> str:
        return _wire_name_of(self.wire)

    def entry_servable(self, entry: str) -> bool:
        """Can KAME serve ``entry`` inside this call (R5 ``foreign`` when not)? See :func:`servable`."""
        return servable(entry, self.wire_name(), home_provider=self.provider, home_base_url=self.home_base_url())

    def entry_keys(self, entry: str) -> List[str]:
        """The keys of another provider's entry, from Hermes' own pool (or the profile's variables)."""
        return entry_keys(entry)

    def entry_client(self, entry: str, key: str, attempt: int) -> Any:
        """The inner client that asks ``entry`` (another provider of the list) on ``key``: that provider's own client,
        never a KAME client (no recursion into the transport); cached per (provider, endpoint, key) on this call's
        client and closed with it."""
        return self._client._kame_entry_client(entry, key)


#: 1.9.0.7 (H6): a cancel this close to ``start + budget`` is Hermes' stale timer.
STALE_CANCEL_SLACK_S = 2.0


def host_budget_of(timeout: Any) -> Optional[float]:
    """The read budget of a request's ``timeout`` (an ``httpx.Timeout``, a number, or nothing)."""
    try:
        if timeout is None or isinstance(timeout, bool):
            return None
        if isinstance(timeout, (int, float)):
            return float(timeout) if timeout > 0 else None
        read = getattr(timeout, "read", None)
        if isinstance(read, (int, float)) and not isinstance(read, bool) and read > 0:
            return float(read)
    except Exception:
        return None
    return None


# --- 1.9.0.7 (H4): an inner client for any servable entry ------------------------------------------------------

def _wire_name_of(wire: Any) -> str:
    """The wire's name as Hermes' profiles spell ``api_mode``."""
    if wire is wires.RESPONSES:
        return "codex_responses"
    if getattr(wires, "MESSAGES", None) is not None and wire is getattr(wires, "MESSAGES"):
        return "anthropic_messages"
    return "chat_completions"


def _profile_of(provider: str) -> Any:
    """Hermes' registered profile for ``provider`` (public ``providers.get_provider_profile``), or ``None``."""
    try:
        from providers import get_provider_profile

        return get_provider_profile(provider)
    except Exception:
        return None


def _provider_address(provider: str) -> str:
    """Where a provider's keys go when the list entry names no address: the user's own (Hermes' ``<PROVIDER>_BASE_URL``),
    then the profile's, then the one Hermes' registry holds. ``""`` when nobody knows (1.9.1.6: such an entry is Hermes'
    to serve; until then its key went to the client's default, ``api.openai.com``)."""
    known: Any = None
    try:
        from hermes_cli.auth import PROVIDER_REGISTRY

        known = PROVIDER_REGISTRY.get(provider)
    except Exception:
        logger.debug("kame: could not read Hermes' registry for %s", provider, exc_info=True)
    variable = str(getattr(known, "base_url_env_var", "") or "")
    own = profile_secret(variable) if variable else ""
    return (own or str(getattr(_profile_of(provider), "base_url", "") or "")
            or str(getattr(known, "inference_base_url", "") or "")).rstrip("/")


def entry_spot(entry: str) -> Optional[Tuple[str, str, str]]:
    """``(provider, model as written, base_url)`` of a list entry (``provider:model``), from the user's config;
    the provider's own address when the entry names none. ``None`` when the entry is not in the config."""
    try:
        from .core import fallback_chain

        provider = str(entry or "").split(":", 1)[0]
        source = fallback_chain.entry_source(entry)
        if source is None:
            return None
        written, base_url = source
        return provider, written, base_url or _provider_address(provider)
    except Exception:
        return None


def servable(entry: str, wire: str, *, home_provider: str = "", home_base_url: str = "") -> bool:
    """R5 ``foreign`` is ``not servable``: can KAME ask ``entry`` inside the call (1.9.0.7, H4)?

    The same provider on the same endpoint always (only the model changes). Another provider when its profile is
    KAME's own class (``provider_profiles``: the type name starts with ``Kame``), it speaks a plain API key, it speaks
    the call's wire and it has a key. A local model (llama.cpp, Ollama, a LAN box) never: 1.9.0.6's rule, KAME never
    moves a reply onto one (``fallback_chain.is_local``). Never raises."""
    try:
        from .core import fallback_chain

        spot = entry_spot(entry)
        provider = str(entry or "").split(":", 1)[0]
        base_url = spot[2] if spot else ""
        if fallback_chain.is_local(provider, base_url):
            return False
        if provider == str(home_provider or "").split(":", 1)[0] and (
                not base_url or not home_base_url
                or base_url.rstrip("/").lower() == str(home_base_url).rstrip("/").lower()):
            return True
        if spot is None or not base_url:
            return False
        profile = _profile_of(provider)
        if profile is None or not type(profile).__name__.startswith("Kame"):
            return False
        if str(getattr(profile, "auth_type", "") or "") != "api_key":
            return False
        if str(getattr(profile, "api_mode", "") or "chat_completions") != str(wire or "chat_completions"):
            return False
        return bool(entry_keys(entry))
    except Exception:
        return False


def profile_secret(name: str) -> str:
    """A key variable of the profile this reply belongs to, by Hermes' public reader. 1.9.1.6 (the catalog's review):
    ``os.environ`` is the launch profile's, so a gateway serving several could lend its keys to another. A read Hermes
    refuses (no profile bound) is no key. Never raises."""
    try:
        from agent.secret_scope import get_secret
    except Exception:
        return str(os.environ.get(name) or "").strip()      # no such reader: a process has one profile
    try:
        return str(get_secret(name) or "").strip()
    except Exception:
        return ""


def entry_keys(entry: str) -> List[str]:
    """Every key of another provider's entry: Hermes' pool for it, else the profile's own variables. Never raises.
    1.9.1.6: here KAME chose the address, so a key that Hermes keeps for another host is never one of them."""
    try:
        spot = entry_spot(entry)
        provider = str(entry or "").split(":", 1)[0]
        base_url = spot[2] if spot else ""
        keys, rows = _pool_keys(provider, base_url)
        if keys:
            return [k for k in keys if _row_host(rows.get(k)) in ("", _host_of(base_url))]
        profile = _profile_of(provider)
        for name in tuple(getattr(profile, "env_vars", ()) or ()) if profile is not None else ():
            value = profile_secret(name)
            if value:
                parts, _rejected = multikey.split_value(value)
                return [p for p in parts if p] or [value]
        return []
    except Exception:
        return []


def _entry_inner(provider: str, base_url: str, key: str) -> Any:
    """That provider's own client on ``key``: the profile's ``create_client`` from its base class (the bundled
    client, e.g. native Gemini), else a plain ``openai.OpenAI``. Never a KAME client."""
    profile = _profile_of(provider)
    if profile is not None:
        cls = type(profile)
        base = next((c for c in cls.__mro__[1:] if hasattr(c, "create_client")
                     and not c.__name__.startswith("Kame")), None)
        if base is not None:
            own = base.create_client(profile, api_key=key, base_url=base_url)
            if own is not None:
                return own
    if not base_url:
        raise ValueError(f"no address is known for {provider}")      # never the client's default, another company's
    from openai import OpenAI

    kwargs: Dict[str, Any] = {"api_key": key, "base_url": base_url, "max_retries": 0}
    http = _keepalive_http(str(base_url or ""))
    if http is not None:
        kwargs["http_client"] = http
    return OpenAI(**kwargs)


class _KameMixin:
    """Shared by both client shapes: key source, inner clients, cancellation."""

    _kame_provider: str = ""

    def _kame_setup(self, provider: str, client_kwargs: Dict[str, Any]) -> None:
        self._kame_provider = provider
        self._kame_kwargs = dict(client_kwargs)
        self._kame_keys = _KeySource(provider, str(client_kwargs.get("api_key") or ""),
                                     str(client_kwargs.get("base_url") or ""))
        self._kame_cancelled = threading.Event()
        self._kame_inners: Dict[str, Any] = {}
        self._kame_lock = threading.Lock()
        # 1.8.2.3: channel hint for the Secondary Events tab. The main
        # agent's chat client carries the session's chat model, so an aux
        # call arriving on a client whose chat model differs from the
        # request's model is recognisable as auxiliary work. Set by
        # ``_kame_note_aux`` when a caller knows better (the provider
        # plugin or a host wrapper), read per request in ``_FacadeCall``.
        self._kame_main_model = str(client_kwargs.get("model") or "")
        self._kame_is_aux_client = False

    def _kame_note_aux(self, task: str = "") -> None:
        """Mark this client as auxiliary (its calls go to the Secondary tab).

        Callable by anything that *knows* a client is auxiliary — the
        provider plugin wrapping a profile's aux entry point, or a host
        shim. Not knowing is fine: the model heuristic in ``_FacadeCall``
        catches most of the rest, and an untagged aux call degrades to
        Main, which is the pre-1.8.2.3 behaviour rather than a wrong
        split.
        """
        self._kame_is_aux_client = True
        if task:
            self._kame_aux_task = task

    def _kame_create(self, **kwargs: Any) -> Any:
        call = _FacadeCall(self, kwargs)
        if kwargs.get("stream"):
            return TRANSPORT.stream(call)
        return TRANSPORT.complete(call)

    def _kame_responses_create(self, **kwargs: Any) -> Any:
        call = _FacadeCall(self, kwargs, wires.RESPONSES)
        if kwargs.get("stream"):
            return _EventStream(TRANSPORT.stream(call), call)
        return TRANSPORT.complete(call)

    def _kame_inner(self, key: str, attempt: int, identity: str = "", kwargs: Any = None,
                    streaming: bool = False) -> Any:
        key = key or self._kame_keys.api_key
        with self._kame_lock:
            inner = self._kame_inners.get(key)
            if inner is None:
                inner = self._kame_inners[key] = self._kame_build(key)
        timeout = attempt_read_timeout(getattr(self, "base_url", ""), attempt, identity=identity,
                                       kwargs=kwargs, streaming=streaming)
        if timeout is None:
            return inner
        return _WithTimeout(inner, timeout)

    def cancel(self) -> None:
        """Hermes' stop for a request in flight, from a thread that does not own it.

        1.9.0.2 (H1, audit F1). ``agent/client_lifecycle._abort_request_slot_client`` calls
        ``type(client).cancel()`` when the client has one and otherwise shuts the client's own
        sockets. KAME's sockets live in its per-key inner clients, so without this the host found
        none (``tcp_force_closed=0``) and the key loop never heard the stop: on 2026-11-15 a call
        rotated 282 more times after the owner pressed Stop. Serves the user's Stop, "background
        review superseded" and "cache_evict_in_flight" alike.

        Only a flag: the loop checks it before every attempt and every second of a wait, so it
        ends within about a second and sends nothing more. Nothing is closed from this thread
        (the host's own rule: ``close()`` from a stranger thread races the owner's TLS state);
        an attempt already on the wire runs to its own read timeout and is the last one.
        Never raises - the host is in the middle of tearing a turn down.
        """
        try:
            # 1.9.0.7 (H6): when each cancel came, so a non-streaming call can tell Hermes' stale timer (the first
            # cancel at its own budget) from the user's stop
            self.__dict__.setdefault("_kame_cancel_times", []).append(time.monotonic())
            stop = self.__dict__.get("_kame_stop")
            if stop is None:
                stop = self.__dict__.setdefault("_kame_stop", threading.Event())
            stop.set()
            flag = self.__dict__.get("_kame_cancelled")
            if flag is not None:
                flag.set()
        except Exception:  # pragma: no cover - a stop must never break the teardown
            logger.debug("kame: could not record a cancel", exc_info=True)

    def _kame_is_cancelled(self) -> bool:
        """This client was stopped or closed, or a client it was cloned from was stopped.

        A clone made by ``with_options`` hears its parent's ``cancel`` (the host may hold the
        parent while the request runs on the clone) but not its parent's ``close`` - a close is
        the host releasing the parent, not a stop of the work done on a copy of it.
        """
        flag = self.__dict__.get("_kame_cancelled")
        if flag is not None and flag.is_set():
            return True
        node, hops = self.__dict__.get("_kame_cancel_parent"), 0
        while node is not None and hops < 16:
            stop = getattr(node, "__dict__", {}).get("_kame_stop")
            if stop is not None and stop.is_set():
                return True
            node, hops = getattr(node, "__dict__", {}).get("_kame_cancel_parent"), hops + 1
        return False

    def _kame_entry_client(self, entry: str, key: str) -> Any:
        """1.9.0.7 (H4): another provider's own inner client for ``entry`` on ``key``, cached per (provider, endpoint,
        key) and closed with this client (``_kame_close``)."""
        spot = entry_spot(entry)
        provider = str(entry or "").split(":", 1)[0]
        base_url = spot[2] if spot else ""
        cache_key = (provider, base_url, key)
        with self._kame_lock:
            others = self.__dict__.setdefault("_kame_entry_inners", {})
            inner = others.get(cache_key)
            if inner is None:
                inner = others[cache_key] = _entry_inner(provider, base_url, key)
        return inner

    def _kame_close(self) -> None:
        self._kame_cancelled.set()
        with self._kame_lock:
            inners, self._kame_inners = list(self._kame_inners.values()), {}
            others = self.__dict__.get("_kame_entry_inners") or {}
            inners += list(others.values())
            self.__dict__["_kame_entry_inners"] = {}
        for inner in inners:
            try:
                inner.close()
            except Exception:  # pragma: no cover - closing a client
                logger.debug("kame: could not close an inner client", exc_info=True)


class _WithTimeout:
    """An inner client whose next request carries a per-attempt timeout, on whichever wire it speaks."""

    def __init__(self, inner: Any, timeout: float) -> None:
        self._inner = inner
        self._timeout = timeout
        from types import SimpleNamespace

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._timed(
            lambda: inner.chat.completions.create)))
        self.responses = SimpleNamespace(create=self._timed(lambda: inner.responses.create))
        self.messages = SimpleNamespace(create=self._timed(lambda: inner.messages.create),
                                        stream=self._timed(lambda: inner.messages.stream))

    def _timed(self, target: Any) -> Any:
        def call(**kwargs: Any) -> Any:
            kwargs.setdefault("timeout", self._timeout)
            return target()(**kwargs)

        return call


class _EventStream:
    """What ``responses.create(stream=True)`` returns: an iterable of the wire's events.

    Hermes iterates it, closes it, and reads the attempt's HTTP response from
    it for its interrupt and diagnostics paths; everything else is the events.
    """

    def __init__(self, events: Any, call: "_FacadeCall") -> None:
        self._events = events
        self._call = call

    def __iter__(self) -> Any:
        return iter(self._events)

    def __next__(self) -> Any:
        return next(self._events)

    @property
    def response(self) -> Any:
        return self._call.response

    def close(self) -> None:
        close = getattr(self._events, "close", None)
        if callable(close):
            close()


#: How long a reading of Hermes' configuration (TLS settings, declared wire)
#: is reused for the same provider and endpoint. Hermes builds a client per
#: turn, and per auxiliary call; re-reading config.yaml for each one cost
#: ~5 ms a client. A change made in the config is seen within this many seconds.
CONFIG_READ_TTL_S = 5.0

_CONFIG_READS: Dict[Tuple[str, str, str], Tuple[float, Any]] = {}


def _cached(kind: str, provider: str, base_url: str, read: Any) -> Any:
    key = (kind, str(provider or ""), str(base_url or ""))
    now = time.monotonic()
    hit = _CONFIG_READS.get(key)
    if hit is not None and now - hit[0] < CONFIG_READ_TTL_S:
        return hit[1]
    value = read()
    if len(_CONFIG_READS) > 256:  # pragma: no cover — bounded, never hit
        _CONFIG_READS.clear()
    _CONFIG_READS[key] = (now, value)
    return value


def _verify_for(base_url: str) -> Any:
    return _cached("verify", "", base_url, lambda: _read_verify(base_url))


def _read_verify(base_url: str) -> Any:
    """httpx ``verify`` for ``base_url``, the way Hermes resolves it.

    Hermes pops ``ssl_ca_cert`` / ``ssl_verify`` from the client kwargs before
    a profile is asked for a client, so they are read again here from the same
    place Hermes' auxiliary client reads them (``_resolve_aux_verify``): a
    custom provider's TLS settings, else the platform trust store.
    """
    try:
        from agent.ssl_verify import resolve_httpx_verify
        from hermes_cli.config import get_custom_provider_tls_settings, load_config_readonly

        tls = get_custom_provider_tls_settings(str(base_url or ""), config=load_config_readonly())
        return resolve_httpx_verify(
            ca_bundle=tls.get("ssl_ca_cert"), ssl_verify=tls.get("ssl_verify"), base_url=str(base_url or ""))
    except Exception:
        logger.debug("kame: TLS settings unreadable; using the platform store", exc_info=True)
        return True


def _keepalive_http(base_url: str) -> Any:
    try:
        from agent.process_bootstrap import build_keepalive_http_client

        return build_keepalive_http_client(base_url or "", verify=_verify_for(base_url))
    except Exception:
        logger.debug("kame: no keep-alive client builder in this Hermes", exc_info=True)
        return None


#: Error bodies larger than this are left for Hermes to read its own way
#: (``bounded_response.DEFAULT_ERROR_BODY_MAX_BYTES``). Google's are ~2 KB.
ERROR_BODY_KEEP_MAX = 64 * 1024


def _keep_error_body(response: Any) -> None:
    """httpx response hook: read a refusal's body so it can be read twice.

    Google says whether a 429 is the per-minute or the per-day quota only in
    ``QuotaFailure.violations[].quotaId``. ``gemini_http_error`` keeps the
    ``ErrorInfo`` entry and drops that one, and on the streaming path the body
    is drained (``read_streaming_error_body``) before the exception exists, so
    ``exc.response`` arrives with nothing left to read. Until 1.8.1.8 KAME
    wrapped the host factory to keep it; that is the kind of rebinding the
    catalog forbids, and it is not needed: reading the body here, on KAME's own
    connection, caches it on the response (httpx ``Response.read``). Hermes then
    reads the same bytes it always did — ``iter_bytes`` replays a read body —
    and ``core.evidence`` finds them on ``exc.response``.

    Only refusals, only bodies that say they are small. Never raises: a body
    that cannot be read here is read, or not, by Hermes exactly as before.
    """
    try:
        if int(getattr(response, "status_code", 0) or 0) < 400:
            return
        length = response.headers.get("content-length")
        if length is not None and int(length) > ERROR_BODY_KEEP_MAX:
            return
        response.read()
    except Exception:
        logger.debug("kame: refusal body left unread", exc_info=True)


def _with_error_body_hook(http: Any) -> Any:
    if settings.is_on(settings.QUOTA_ID_DISABLED):
        return http
    try:
        hooks = http.event_hooks
        response_hooks = list(hooks.get("response", []))
        if _keep_error_body not in response_hooks:
            response_hooks.append(_keep_error_body)
            hooks["response"] = response_hooks
            http.event_hooks = hooks
    except Exception:
        logger.debug("kame: could not keep refusal bodies on this client", exc_info=True)
    return http


def _gemini_client_class() -> Any:
    from agent.gemini_native_adapter import GeminiNativeClient

    class KameGeminiClient(_KameMixin, GeminiNativeClient):
        """A ``GeminiNativeClient`` whose requests go through KAME's carousel."""

        def __init__(self, provider: str, client_kwargs: Dict[str, Any]) -> None:
            safe = {k: v for k, v in client_kwargs.items()
                    if k in {"api_key", "base_url", "default_headers", "timeout", "http_client"}}
            first, _rejected = multikey.split_value(str(safe.get("api_key") or ""))
            if first:
                safe["api_key"] = first[0]
            if "http_client" not in safe:
                http = _keepalive_http(str(safe.get("base_url") or ""))
                if http is None:
                    import httpx

                    http = httpx.Client(
                        timeout=safe.get("timeout") or httpx.Timeout(connect=15.0, read=600.0, write=30.0, pool=30.0),
                        verify=_verify_for(str(safe.get("base_url") or "")))
                safe["http_client"] = http
            _with_error_body_hook(safe["http_client"])
            GeminiNativeClient.__init__(self, **safe)
            self._kame_safe = safe
            self._kame_setup(provider, client_kwargs)
            from types import SimpleNamespace

            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._kame_create))

        def _kame_build(self, key: str) -> Any:
            return GeminiNativeClient(**dict(self._kame_safe, api_key=key))

        def close(self) -> None:
            self._kame_close()
            GeminiNativeClient.close(self)

    return KameGeminiClient


def _openai_client_class() -> Any:
    from openai import OpenAI

    class KameOpenAIClient(_KameMixin, OpenAI):
        """An ``openai.OpenAI`` whose chat completions go through KAME's carousel."""

        def __init__(self, provider: str, client_kwargs: Dict[str, Any], responses_wire: bool = False) -> None:
            kwargs = dict(client_kwargs)
            kwargs.setdefault("max_retries", 0)
            first, _rejected = multikey.split_value(str(kwargs.get("api_key") or ""))
            if first:
                kwargs["api_key"] = first[0]
            if "http_client" not in kwargs:
                http = _keepalive_http(str(kwargs.get("base_url") or ""))
                if http is not None:
                    kwargs["http_client"] = http
            try:
                from agent.codex_headers import apply_required_codex_headers

                apply_required_codex_headers(kwargs, access_token=kwargs.get("api_key", ""),
                                             base_url=str(kwargs.get("base_url", "")))
            except Exception:
                logger.debug("kame: codex header helper unavailable", exc_info=True)
            OpenAI.__init__(self, **kwargs)
            self._kame_openai_kwargs = kwargs
            self._kame_setup(provider, client_kwargs)
            from types import SimpleNamespace

            self._kame_chat = SimpleNamespace(completions=SimpleNamespace(create=self._kame_create))
            self._kame_responses = SimpleNamespace(create=self._kame_responses_create)
            if responses_wire:
                # Declared Responses-only: Hermes' auxiliary path uses a profile's client
                # as-is and calls ``chat.completions`` on it, where it would have wrapped its
                # own client in ``CodexAuxiliaryClient``. Hermes' own adapter is put on that
                # attribute instead, over this client's carousel ``responses``.
                try:
                    from agent.auxiliary_client import _ChatShim, _CodexCompletionsAdapter

                    self._kame_chat = _ChatShim(_CodexCompletionsAdapter(self, ""))
                except Exception:
                    logger.debug("kame: Hermes' Responses chat adapter unavailable", exc_info=True)

        @property
        def chat(self) -> Any:  # type: ignore[override]
            return self._kame_chat

        @property
        def responses(self) -> Any:  # type: ignore[override]
            return self._kame_responses

        def _kame_build(self, key: str) -> Any:
            return OpenAI(**dict(self._kame_openai_kwargs, api_key=key))

        def close(self) -> None:
            self._kame_close()
            OpenAI.close(self)

    return KameOpenAIClient


_CLASSES: Dict[str, Any] = {}

_CHAT_WIRE = "chat_completions"
_RESPONSES_WIRE = "codex_responses"
_MESSAGES_WIRE = "anthropic_messages"


def _with_hermes_headers(provider: str, client_kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """``client_kwargs`` with the headers Hermes would have put on this client.

    The main agent applies its endpoint headers (NVIDIA's billing origin, the
    Kimi Code user agent, a profile's attribution, the user's own
    ``default_headers``) before it asks the profile, so they arrive here. The
    auxiliary path asks the profile first and computes them only for the
    client it builds itself (``auxiliary_client._endpoint_default_headers``),
    so an auxiliary request reaches KAME without them; they are computed here
    the same way, by the same function.
    """
    if "default_headers" in client_kwargs:
        return client_kwargs
    try:
        from agent.auxiliary_client import _endpoint_default_headers

        headers = _endpoint_default_headers(str(client_kwargs.get("base_url") or ""), provider, xai=True)
    except Exception:
        logger.debug("kame: could not read Hermes' default headers for %s", provider, exc_info=True)
        return client_kwargs
    if not headers:
        return client_kwargs
    return dict(client_kwargs, default_headers=dict(headers))


def _wire(provider: str, base_url: str, declared: str = "") -> str:
    """Which wire Hermes will speak to this provider/endpoint: chat, responses or messages."""
    return _cached("wire", provider, f"{base_url}|{declared}", lambda: _read_wire(provider, base_url, declared))


def _read_wire(provider: str, base_url: str, declared: str = "") -> str:
    """The wire, from the same facts Hermes picks it from.

    A Messages endpoint (by URL, as Hermes' auxiliary path detects it) or a
    configured ``api_mode`` wins; then the profile's own declared mode.
    """
    try:
        from agent.auxiliary_client import _endpoint_speaks_anthropic_messages

        if _endpoint_speaks_anthropic_messages(base_url):
            return _MESSAGES_WIRE
    except Exception:
        lowered = base_url.lower().rstrip("/")
        if lowered.endswith(("/anthropic", "/anthropic/v1")) or "api.anthropic.com" in lowered:
            return _MESSAGES_WIRE
    configured = _configured_mode(provider, base_url)
    if configured in (_CHAT_WIRE, _RESPONSES_WIRE, _MESSAGES_WIRE):
        return configured
    mode = str(declared or "").strip().lower()
    return mode if mode in (_RESPONSES_WIRE, _MESSAGES_WIRE) else _CHAT_WIRE


def _configured_mode(provider: str, base_url: str) -> str:
    """An ``api_mode`` the owner configured for this provider or endpoint, or ``""``."""
    try:
        from hermes_cli.config import load_config_readonly

        config = load_config_readonly() or {}
    except Exception:
        return ""
    name = str(provider or "").strip().lower()

    def _declared(section: Any) -> str:
        if not isinstance(section, dict):
            return ""
        return str(section.get("api_mode") or "").strip().lower()

    model = config.get("model")
    if isinstance(model, dict) and str(model.get("provider") or "").strip().lower() == name:
        mode = _declared(model)
        if mode:
            return mode
    aux = config.get("auxiliary")
    if isinstance(aux, dict):
        for section in aux.values():
            if isinstance(section, dict) and str(section.get("provider") or "").strip().lower() == name:
                mode = _declared(section)
                if mode:
                    return mode
    customs = config.get("custom_providers")
    if isinstance(customs, list):
        for entry in customs:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("base_url") or "").rstrip("/") == base_url.rstrip("/") or (
                    name and str(entry.get("name") or "").strip().lower() == name):
                mode = _declared(entry)
                if mode:
                    return mode
    return ""


_SYNCED_LISTS: set = set()


def _follow_the_list(api_key: Any) -> None:
    """A list Hermes hands over that the pool has not seen yet: sync it, off the turn.

    The variable was edited while Hermes ran (the Settings field writes .env).
    ``envsync`` normally runs at start; this catches the edit without one. Once
    per distinct value, on a daemon thread, so building a client never waits on
    auth.json.
    """
    if not isinstance(api_key, str) or len(multikey.split_value(api_key)[0]) < 2:
        return
    import hashlib

    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    if digest in _SYNCED_LISTS:
        return
    _SYNCED_LISTS.add(digest)

    def run() -> None:
        try:
            from . import envsync

            envsync.sync()
        except Exception:
            logger.debug("kame: could not sync a new key list", exc_info=True)

    # The caller's context carries the profile's secret scope (Hermes reads keys
    # through ``agent.secret_scope``); a bare thread would start without it.
    import contextvars

    context = contextvars.copy_context()
    threading.Thread(target=context.run, args=(run,), name="kame-envsync", daemon=True).start()


def make_client(provider: str, client_kwargs: Dict[str, Any], api_mode: str = "") -> Optional[Any]:
    """KAME's client for ``provider``, or ``None`` to let Hermes build its own.

    ``None`` whenever KAME is switched off, there is no key to rotate, the
    shape cannot be built, or the endpoint speaks Anthropic Messages (that
    client comes through :func:`make_messages_client`) — every one of those
    leaves Hermes exactly where it would have been without this plugin.
    """
    if not enabled():
        return None
    if not str(client_kwargs.get("api_key") or "").strip():
        return None
    _follow_the_list(client_kwargs.get("api_key"))
    base_url = str(client_kwargs.get("base_url") or "")
    wire = _wire(provider, base_url, api_mode)
    if wire == _MESSAGES_WIRE:
        logger.debug("kame: %s speaks Anthropic Messages - its client comes from the Messages seam", provider)
        return None
    client_kwargs = _with_hermes_headers(provider, client_kwargs)
    try:
        from agent.gemini_native_adapter import is_native_gemini_base_url

        native_gemini = is_native_gemini_base_url(str(client_kwargs.get("base_url") or ""))
    except Exception:
        native_gemini = False
    shape = "gemini" if native_gemini else "openai"
    try:
        cls = _CLASSES.get(shape)
        if cls is None:
            cls = _CLASSES[shape] = _gemini_client_class() if native_gemini else _openai_client_class()
        if native_gemini:
            return cls(provider, client_kwargs)
        return cls(provider, client_kwargs, responses_wire=(wire == _RESPONSES_WIRE))
    except Exception:
        logger.warning("kame: could not build a %s client; Hermes builds its own", provider, exc_info=True)
        return None


# --- a profile that supplies its own client (1.9.0.5, B1) --------------------


_PROFILE_CLASSES: Dict[type, Any] = {}


def _profile_client_class(own_cls: type) -> Any:
    """``KameProfileClient``: ``own_cls`` (the bundled profile's client type) with the carousel in front."""
    cached = _PROFILE_CLASSES.get(own_cls)
    if cached is not None:
        return cached

    class KameProfileClient(_KameMixin, own_cls):  # type: ignore[misc, valid-type]
        """The client a bundled profile built, with every request going through KAME's carousel.

        One inner client per key, each made by the bundled profile's own ``create_client`` (Hermes'
        native Gemini client: Interactions or generateContent per model, keep-alive http, TLS). Nothing
        of the wire is re-implemented here.
        """

        def _kame_build(self, key: str) -> Any:
            inner = self._kame_base.create_client(
                self._kame_profile, **dict(self._kame_build_kwargs, api_key=key))
            return inner if inner is not None else self._kame_own

        def close(self) -> None:
            # Hermes reads ``is_closed`` on a client it is done with (the old Gemini wrapper set it too).
            self.is_closed = True
            self._kame_close()
            close = getattr(self._kame_own, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # pragma: no cover - closing a client
                    logger.debug("kame: could not close the profile's own client", exc_info=True)

    KameProfileClient.__name__ = KameProfileClient.__qualname__ = "KameProfileClient"
    _PROFILE_CLASSES[own_cls] = KameProfileClient
    return KameProfileClient


def _has_chat_completions(client: Any) -> bool:
    try:
        return callable(client.chat.completions.create)
    except Exception:
        return False


def make_profile_client(provider: str, profile: Any, base_cls: type, client_kwargs: Dict[str, Any],
                        own: Any) -> Any:
    """KAME's client around ``own``, the client the bundled ``profile`` built itself - or ``own`` untouched.

    Wrapped only when KAME is on, the profile speaks a plain API key (an OAuth or external-process client
    is never rotated), ``own`` has ``chat.completions.create`` and there is a key to rotate. Never raises.
    """
    try:
        if own is None or not enabled():
            return own
        if str(getattr(profile, "auth_type", "") or "") != "api_key" or not _has_chat_completions(own):
            return own
        api_key = client_kwargs.get("api_key")
        if not isinstance(api_key, str) or not api_key.strip():
            return own
        _follow_the_list(api_key)
        cls = _profile_client_class(type(own))
        client = cls.__new__(cls)
        client.__dict__.update(own.__dict__)
        client._kame_own = own
        client._kame_base = base_cls
        client._kame_profile = profile
        client._kame_build_kwargs = dict(client_kwargs)
        client._kame_setup(provider, client_kwargs)
        from types import SimpleNamespace

        client.chat = SimpleNamespace(completions=SimpleNamespace(create=client._kame_create))
        return client
    except Exception:
        logger.warning("kame: could not wrap the %s client; Hermes keeps its own", provider, exc_info=True)
        return own


# --- the Anthropic Messages wire ---------------------------------------------


class _MessagesProxy:
    """``client.messages``: ``create`` and ``stream`` through the carousel, the rest Hermes' own."""

    def __init__(self, owner: "KameMessagesClient") -> None:
        self._owner = owner

    def create(self, **kwargs: Any) -> Any:
        call = _FacadeCall(self._owner, kwargs, wires.MESSAGES)
        if kwargs.get("stream"):
            return _MessageStream(call)
        return TRANSPORT.complete(call)

    def stream(self, **kwargs: Any) -> "_MessageStreamManager":
        return _MessageStreamManager(_FacadeCall(self._owner, kwargs, wires.MESSAGES))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._owner._kame_primary.messages, name)


class _MessageStreamManager:
    """What ``messages.stream()`` returns: a context manager around one carousel call."""

    def __init__(self, call: "_FacadeCall") -> None:
        self._call = call
        self._stream: Optional[_MessageStream] = None

    def __enter__(self) -> "_MessageStream":
        self._stream = _MessageStream(self._call)
        return self._stream

    def __exit__(self, *exc: Any) -> None:
        if self._stream is not None:
            self._stream.close()


class _MessageStream:
    """The carousel's Messages events, with the SDK ``MessageStream`` surface Hermes reads.

    One message however many keys it took: ``get_final_message`` is folded
    from the events Hermes was actually handed (``wires._MessagesEmitter``),
    so a continued answer arrives whole.
    """

    def __init__(self, call: "_FacadeCall") -> None:
        self._call = call
        self._emitter = wires._MessagesEmitter()
        self._events = self._emitter.run(TRANSPORT._views(call))
        self._done = False

    def __iter__(self) -> Any:
        return self

    def __next__(self) -> Any:
        try:
            return next(self._events)
        except StopIteration:
            self._done = True
            raise

    @property
    def response(self) -> Any:
        return self._call.response

    def until_done(self) -> None:
        for _ in self:
            pass

    def get_final_message(self) -> Any:
        if not self._done:
            self.until_done()
        snapshot = self._emitter.final_message()
        if snapshot is None:
            raise RuntimeError("kame: the Messages stream ended without a message")
        return snapshot

    def get_final_text(self) -> str:
        message = self.get_final_message()
        return "".join(str(getattr(block, "text", "") or "") for block in getattr(message, "content", []) or []
                       if getattr(block, "type", "") == "text")

    def close(self) -> None:
        close = getattr(self._events, "close", None)
        if callable(close):
            close()


class KameMessagesClient(_KameMixin):
    """An Anthropic Messages client whose requests go through KAME's carousel.

    Every key's client is built by Hermes' own ``build_anthropic_client`` —
    auth style, beta headers, endpoint normalisation and attribution exactly
    as Hermes would have done it. Attributes the carousel does not own are the
    first key's client's.
    """

    def __init__(self, provider: str, client_kwargs: Dict[str, Any]) -> None:
        from agent.anthropic_adapter import build_anthropic_client

        # The optional hermes-kame-bridge wraps this function to ask profiles
        # first (its stand-in for #133461). A per-key client must come from
        # Hermes' own builder, never from the profile again.
        if getattr(build_anthropic_client, "_kame_bridge", False):
            build_anthropic_client = getattr(build_anthropic_client, "__wrapped__", build_anthropic_client)
        self._kame_builder = build_anthropic_client
        self._kame_messages_kwargs = {
            "timeout": client_kwargs.get("timeout"),
            "drop_context_1m_beta": bool(client_kwargs.get("drop_context_1m_beta") or False),
        }
        self._kame_base_url = client_kwargs.get("base_url")
        self._kame_options: Dict[str, Any] = {}
        first, _rejected = multikey.split_value(str(client_kwargs.get("api_key") or ""))
        self._kame_first_key = first[0] if first else str(client_kwargs.get("api_key") or "")
        self._kame_primary = self._kame_build(self._kame_first_key)
        self._kame_setup(provider, client_kwargs)
        self.base_url = getattr(self._kame_primary, "base_url", self._kame_base_url)
        self.messages = _MessagesProxy(self)

    def _kame_build(self, key: str) -> Any:
        # A fresh SDK client costs ~0.4 s (its own HTTP pool and TLS context), paid on the
        # first request of every key. A key with the first key's credential shape gets the
        # first client's copy instead: same headers, same connection pool, its own key.
        primary = self.__dict__.get("_kame_primary")
        if primary is not None and self._kame_same_auth(key):
            field = "auth_token" if getattr(primary, "auth_token", None) else "api_key"
            try:
                return primary.with_options(**{field: key})
            except Exception:  # pragma: no cover - fall back to Hermes' own builder
                logger.debug("kame: could not derive a Messages client", exc_info=True)
        client = self._kame_builder(key, self._kame_base_url, **self._kame_messages_kwargs)
        if self._kame_options:
            client = client.with_options(**self._kame_options)
        return client

    def _kame_same_auth(self, key: str) -> bool:
        """Would Hermes authenticate ``key`` the way it authenticated the first key?

        Only the key's own shape (OAuth token or API key) can make two keys of one
        endpoint differ; every other part of Hermes' choice is the endpoint's.
        """
        try:
            from agent.anthropic_adapter import _is_oauth_token
        except Exception:
            return False
        try:
            return bool(_is_oauth_token(key)) == bool(_is_oauth_token(self._kame_first_key))
        except Exception:
            return False

    def with_options(self, **options: Any) -> "KameMessagesClient":
        clone = object.__new__(KameMessagesClient)
        clone.__dict__.update(self.__dict__)
        clone._kame_options = dict(self._kame_options, **options)
        clone._kame_primary = self._kame_primary.with_options(**options)
        clone._kame_inners = {}
        clone._kame_lock = threading.Lock()
        clone._kame_cancelled = threading.Event()
        clone.__dict__.pop("_kame_stop", None)      # 1.9.0.2 (H1): its own stop starts clear
        clone._kame_cancel_parent = self             # and it hears the parent's cancel
        clone.messages = _MessagesProxy(clone)
        return clone

    copy = with_options

    def close(self) -> None:
        self._kame_close()
        try:
            self._kame_primary.close()
        except Exception:  # pragma: no cover - closing a client
            logger.debug("kame: could not close the primary Messages client", exc_info=True)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_kame") or name.startswith("__"):
            raise AttributeError(name)
        primary = self.__dict__.get("_kame_primary")
        if primary is None:
            # Still being built: nothing to forward to, and getattr's contract
            # is AttributeError (a KeyError here broke hasattr() callers).
            raise AttributeError(name)
        return getattr(primary, name)


def make_messages_client(provider: str, client_kwargs: Dict[str, Any]) -> Optional[Any]:
    """KAME's Anthropic Messages client, or ``None`` to let Hermes build its own.

    Asked through ``ProviderProfile.create_messages_client``. A callable
    ``api_key`` (an Entra / OAuth bearer provider that mints per request) is
    Hermes' own business and is left to it, as is anything that fails to build.
    """
    if not enabled():
        return None
    api_key = client_kwargs.get("api_key")
    if not isinstance(api_key, str) or not api_key.strip():
        return None
    _follow_the_list(api_key)
    try:
        return KameMessagesClient(provider, client_kwargs)
    except Exception:
        logger.warning("kame: could not build a Messages client for %s; Hermes builds its own", provider,
                       exc_info=True)
        return None


# --- the registry the provider package finds this module through -----------

#: A plugin-owned name in ``sys.modules`` (never a Hermes one): the provider
#: package is imported by Hermes' provider discovery, this package by its
#: plugin manager, and neither may import the other by path without loading a
#: second copy with a second carousel. Keyed by profile home, because one
#: process can serve several homes.
REGISTRY_KEY = "kame_rotation_registry_v1"


def _home() -> str:
    try:
        from hermes_constants import get_hermes_home

        return os.path.normcase(str(get_hermes_home()))
    except Exception:
        return os.path.normcase(os.environ.get("HERMES_HOME", ""))


def publish(module: Any) -> None:
    """Let the provider package find ``module`` (this package) for the current home."""
    import sys
    from types import ModuleType

    registry = sys.modules.get(REGISTRY_KEY)
    if registry is None:
        registry = ModuleType(REGISTRY_KEY)
        registry.homes = {}
        registry.lock = threading.Lock()
        registry = sys.modules.setdefault(REGISTRY_KEY, registry)
    with registry.lock:
        registry.homes[_home()] = module


def retract(module: Any) -> None:
    import sys

    registry = sys.modules.get(REGISTRY_KEY)
    if registry is None:
        return
    with registry.lock:
        if registry.homes.get(_home()) is module:
            registry.homes.pop(_home(), None)
