"""Hermes' own fallback chain, read-only (1.8.2.7).

KAME never chooses a model (R02). Hermes does, from the list the user keeps in
its config (``fallback_providers``, plus the legacy ``fallback_model``). This
module only READS that list so KAME can tell, when every key of the model in
use is resting, whether handing the call to Hermes would reach another model
(``transport.KameTransport._drive``, ``decisions/0025``). It never writes it.

Source: the same two keys Hermes reads (``fallback_providers`` first, then
``fallback_model``, duplicates dropped; ``hermes_cli/fallback_config.py:126``),
read from ``config.yaml`` in ``HERMES_HOME`` (each profile has its own). Not
the host's helper, on purpose: this must keep working if that import path moves.
Any failure is an empty chain: with no chain KAME behaves exactly as before.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .region import _REGION_RE

logger = logging.getLogger(__name__)

_yaml_said = False


def _load_yaml(text: str) -> Any:
    """Parse ``config.yaml`` the way a stock Hermes can.

    1.8.2.9 (catalog review of 1.8.2.8, 2026-10-19): core Hermes does not ship PyYAML, so
    ``import yaml`` failed inside the callers' ``except Exception`` and the fallback
    list was silently never read - no hand-over, no cross-model race, no switch limit.
    Hermes' own ``hermes_yaml`` (core since v0.21.6) first, PyYAML second; with neither,
    say so once in the log instead of acting as if the user had no list.
    """
    global _yaml_said
    try:
        from hermes_yaml import safe_load  # type: ignore[import-not-found]
    except ImportError:
        try:
            from yaml import safe_load  # type: ignore[no-redef]
        except ImportError:
            if not _yaml_said:
                _yaml_said = True
                logger.warning(
                    "kame: config.yaml cannot be read - neither hermes_yaml nor PyYAML is "
                    "installed, so the fallback model list is ignored")
            raise _NoYaml("neither hermes_yaml nor PyYAML is installed")
    return safe_load(text)


class _NoYaml(ImportError):
    """No YAML reader on this install: a fact about the install, not a file mid-save."""
_lock = threading.Lock()


def _home() -> Optional[Path]:
    """The home of the profile this reply belongs to. 1.9.1.6: asked of Hermes first; the process' own HERMES_HOME is
    the launch profile's, so a gateway serving several profiles gave them all the launch profile's list."""
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except Exception:
        value = os.environ.get("HERMES_HOME", "").strip()
        return Path(value) if value else None


def _identity(provider: Any, model: Any) -> Optional[str]:
    provider = str(provider or "").strip()
    model = str(model or "").strip()
    if not provider or not model:
        return None
    # KAME lowercases every identity (``Carousel.identity``); the chain must match,
    # or "Qwen/Qwen3-235B" never finds its pool (review H3).
    return f"{provider.lower()}:{model.lower()}"


#: 1.9.0.6 (Agent Zero issue #1, a user's llama.cpp): providers that run a model on the user's own machine.
LOCAL_PROVIDERS = frozenset({"ollama", "llama_cpp", "llamacpp", "llama.cpp", "llama-cpp", "lmstudio", "lm_studio",
                             "lm-studio", "vllm", "sglang", "localai", "koboldcpp", "tabbyapi", "oobabooga",
                             "text-generation-webui", "jan", "gpt4all", "mlx", "local"})
_PRIVATE_HOST = re.compile(r"://(localhost|127\.|0\.0\.0\.0|\[::1\]|host\.docker\.internal|10\.|192\.168\.|"
                           r"172\.(1[6-9]|2\d|3[01])\.|[^/:]+\.local\b)", re.I)


def is_local(provider: Any, base_url: Any = "") -> bool:
    """A model served on the user's own machine or network (llama.cpp, Ollama, LM Studio, a LAN box).

    Such a model has no key to rotate and no rate limit, and asking it a request it was not expecting can make
    the server load another model for minutes. KAME never moves a reply to one the user did not put in the list."""
    try:
        if str(provider or "").strip().lower() in LOCAL_PROVIDERS:
            return True
        return bool(_PRIVATE_HOST.search(str(base_url or "")))
    except Exception:
        return False


def _from_config(config: Any) -> Tuple[Optional[str], List[str]]:
    """``(primary identity, [fallback identities])`` from a loaded config dict."""
    primary: Optional[str] = None
    model = config.get("model") if isinstance(config, dict) else None
    if isinstance(model, dict):
        primary = _identity(model.get("provider"), model.get("default") or model.get("model"))
    elif isinstance(model, str) and isinstance(config, dict):
        # The legacy one-line form (review L5): ``model: name`` beside ``provider: x``.
        primary = _identity(config.get("provider"), model)
    chain: List[str] = []
    entries: List[Any] = []
    if isinstance(config, dict):
        for key in ("fallback_providers", "fallback_model"):
            value = config.get(key)
            if isinstance(value, dict):
                entries.append(value)
            elif isinstance(value, list):
                entries.extend(value)
    for entry in entries:
        if isinstance(entry, dict):
            ident = _identity(entry.get("provider"), entry.get("model"))
            if ident and ident not in chain and ident != primary:
                chain.append(ident)
    return primary, chain


#: 1.8.2.9 (idle-CPU finding, 2026-10-24): the gateway loads this plugin once per profile and
#: each copy used to parse the 42 KB ``config.yaml`` three times every five seconds, ~120 ms
#: each with the pure-Python reader the real Hermes ships (about 30% of a core while idle).
#: The file is now looked at (one ``stat``) at most once a second and parsed only when its
#: ``(mtime, size)`` changed; ``read``, ``entry_source`` and ``switch_limit`` share that one
#: parse. A file that will not parse (Hermes is saving it) keeps the last good reading.
_STAMP_EVERY_S = 1.0
_NONE = "none"          # no config.yaml
_NO_YAML = "noyaml"     # no YAML reader on this install (a fact about the install)
_OK = "ok"
_BAD = "bad"            # unreadable now and nothing good known yet
_parsed: Dict[str, Dict[str, Any]] = {}
_forgets = [0]                  # how many times ``forget`` ran: a read that began before one is looked at again at once


def _stamp_of(path: Path) -> Optional[Tuple[int, int]]:
    try:
        info = path.stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


def _config(home: Optional[Path]) -> Tuple[str, Any, Dict[str, Any]]:
    """``(kind, parsed config, derived-values memo)`` for ``home``'s ``config.yaml``.

    ``kind`` is ``_OK``, ``_NONE``, ``_NO_YAML`` or ``_BAD``. The memo belongs to one parse: it
    is dropped with it, so derived values never outlive the text they came from."""
    if home is None:
        return _NONE, {}, {}
    key = str(home)
    now = time.monotonic()
    with _lock:
        entry, asked = _parsed.get(key), _forgets[0]
        if entry is not None and now - entry["checked"] < _STAMP_EVERY_S:
            return entry["kind"], entry["config"], entry["memo"]
    path = home / "config.yaml"
    stamp = _stamp_of(path)
    with _lock:
        entry = _parsed.get(key)
        if entry is not None and entry["stamp"] == stamp and not entry.get("retry"):
            entry["checked"] = now
            return entry["kind"], entry["config"], entry["memo"]
    if stamp is None:
        fresh = {"stamp": None, "kind": _NONE, "config": {}, "memo": {}, "checked": now}
    else:
        try:
            config = _load_yaml(path.read_text(encoding="utf-8")) or {}
            fresh = {"stamp": stamp, "kind": _OK, "config": config, "memo": {}, "checked": now}
        except _NoYaml:
            fresh = {"stamp": stamp, "kind": _NO_YAML, "config": {}, "memo": {}, "checked": now}
        except Exception as error:
            # 1.8.2.7 (review M3): a file Hermes is saving right now, or one Windows holds for a
            # moment, is not "no chain": keep what was last read. 1.8.2.9 (review, 2026-10-24): a read
            # that FAILED (the file is held) is looked at again in a second; text that would not
            # parse is not parsed again until its stamp changes, or a typo left in the file would
            # bring the idle CPU back.
            held = isinstance(error, OSError)
            with _lock:
                previous = _parsed.get(key)
                if previous is not None and previous["kind"] == _OK:
                    previous["checked"] = now
                    previous["retry"] = held
                    if not held:
                        previous["stamp"] = stamp
                    return previous["kind"], previous["config"], previous["memo"]
                fresh = {"stamp": stamp, "kind": _BAD, "config": {}, "memo": {}, "checked": now,
                         "retry": held}
                _parsed[key] = fresh
            return _BAD, {}, fresh["memo"]
    with _lock:
        if asked != _forgets[0]:       # 1.9.1.8: a save came while this was read: the old text is not kept for a second
            fresh["checked"] = now - _STAMP_EVERY_S
            fresh["retry"] = True      # 1.9.1.9: nor believed for its date: two saves in one instant look like one
        _parsed[key] = fresh
    return fresh["kind"], fresh["config"], fresh["memo"]


def read(home: Optional[Path] = None) -> Tuple[Optional[str], Tuple[str, ...]]:
    """``(primary identity or None, fallback identities in Hermes' order)``."""
    home = home if home is not None else _home()
    kind, config, memo = _config(home)
    if kind != _OK:
        return None, ()
    value = memo.get("read")
    if value is None:
        primary, chain = _from_config(config)
        value = memo["read"] = (primary, tuple(chain))
    return value


def entry_source(entry: str, home: Optional[Path] = None) -> Optional[Tuple[str, str]]:
    """``(model as written, base_url or "")`` of the primary or a chain entry, or None.

    1.8.2.8 (review R7): the identity is lowercased, but some providers' model ids
    are not; and two entries of one provider name may point at two endpoints. The
    stream race asks the next model by its own name, only on the same endpoint.
    """
    home = home if home is not None else _home()
    if home is None:
        return None
    kind, config, memo = _config(home)
    if kind == _BAD:
        return None
    table = memo.get("sources")
    if table is None:
        rows: List[Any] = []
        model = config.get("model") if isinstance(config, dict) else None
        if isinstance(model, dict):
            rows.append(model)
        if isinstance(config, dict):
            for name in ("fallback_providers", "fallback_model"):
                value = config.get(name)
                rows.extend(value if isinstance(value, list) else [value] if isinstance(value, dict) else [])
            rows.extend(_aux_rows(config))     # 1.9.0.9: a background task's own model heads its lane
        table = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            written = str(row.get("model") or row.get("default") or "").strip()
            ident = _identity(row.get("provider"), written)
            if ident and ident not in table:
                table[ident] = (written, str(row.get("base_url") or "").strip().rstrip("/"))
        memo["sources"] = table
    found = table.get(entry)
    return found if found is not None else _lane_source(entry)


def _aux_rows(config: dict) -> List[dict]:
    """1.9.0.9: the ``auxiliary.<task>`` sections that pin a real provider and model (not "auto"/"main")."""
    block = config.get("auxiliary")
    rows = []
    for section in (block.values() if isinstance(block, dict) else ()):
        if not isinstance(section, dict):
            continue
        provider = str(section.get("provider") or "").strip().lower()
        model = str(section.get("model") or "").strip().lower()
        if provider not in ("", "auto", "main") and model not in ("", "auto"):
            rows.append(section)
    return rows


def _lane_source(entry: str) -> Optional[Tuple[str, str]]:
    """1.9.0.9: where an entry of a secondary's own list (KAME's lanes.json) is served."""
    try:
        from .. import lanes

        return lanes.secondary_source(entry)
    except Exception:
        return None


def _lane_ladder(origin: str, lane: str) -> List[str]:
    """1.9.0.9 (RULES P17): a secondary with a model of its own walks [its model] + its own list, kept in KAME
    (``lanes.py``); never the main model or the main list unless the user wrote them there."""
    chain_l = _lane_chain(lane)
    origin = str(origin or "").strip().lower()
    if not chain_l:
        return [origin] if origin else []
    if not origin:
        return chain_l
    first = next((entry for entry in chain_l if _same(origin, entry)), origin)
    return [first] + [entry for entry in chain_l if entry != first]


def _lane_chain(lane: str) -> List[str]:
    try:
        from .. import lanes

        return list(lanes.secondary_list(lane))
    except Exception:
        return []


def forget() -> None:
    with _lock:
        _parsed.clear()
        _forgets[0] += 1


def _same(identity: str, entry: str) -> bool:
    """KAME suffixes some identities (``gemini:m:us-central1``); compare the prefix.

    1.8.3.1 (review R13): a suffix counts only when KAME itself adds it. The one KAME adds is the
    region of ``Carousel.identity(provider, model, region)`` (``core/region.py``: ``global``, ``us-central1``,
    a bare ``us`` / ``eu`` ..., ``az-<resource>``, ``xr-<prefix>``). A model's own colon tag
    (``ollama:llama3:8b``) is another model than the listed ``ollama:llama3``."""
    if identity == entry:
        return True
    if not identity.startswith(entry + ":"):
        return False
    suffix = identity[len(entry) + 1:]
    return bool(_REGION_RE.match(suffix)) or suffix.startswith(("az-", "xr-"))


def later_entries(identity: str, home: Optional[Path] = None) -> List[str]:
    """The chain entries Hermes would try AFTER ``identity``.

    ``[]`` when there is no chain, when ``identity`` is not in ``[primary]+chain``
    and is not the primary's stand-in, or when it is already the last entry.
    """
    primary, chain = read(home)
    if not chain:
        return []
    order = ([primary] if primary else []) + list(chain)
    for index, entry in enumerate(order):
        if _same(identity, entry):
            return order[index + 1:]
    return []


def auxiliary_model(task: str, home: Optional[Path] = None) -> Optional[str]:
    """The model written for a background task in Hermes' config (``auxiliary.<task>.model``).

    1.9.0.3 (C10). ``""`` when the task is not configured (absent, empty or ``auto``), the model as written
    when it is, ``None`` when the config cannot be read - the caller then does nothing (fail open)."""
    home = home if home is not None else _home()
    kind, config, _memo = _config(home)
    if kind != _OK or not isinstance(config, dict):
        return None
    block = config.get("auxiliary")
    section = block.get(str(task or "")) if isinstance(block, dict) else None
    if not isinstance(section, dict):
        return ""
    value = str(section.get("model") or "").strip()
    if value.lower() not in ("", "auto"):
        return value
    # Design review 2026-11-18: a provider written for the task (with its default model) is a choice too.
    provider = str(section.get("provider") or "").strip()
    return "" if provider.lower() in ("", "auto", "main") else provider


def primary_identity(home: Optional[Path] = None) -> Optional[str]:
    return read(home)[0]


def ladder(origin: str, home: Optional[Path] = None, started_on: str = "", lane: str = "") -> List[str]:
    """The models KAME may use for a reply that STARTS on ``origin``, in order. (1.8.3.1, decisions/0034 D1)

    ``ladder(X) = [X] + ([main] + list, in the user's order, X removed)``. For X = the main model this is
    the order of 1.8.3.0 (``[main] + list``); for a list model picked by hand, or any model nobody
    listed, the pick comes first and the rest of the user's own words follow. Identities are lower case;
    an origin that carries a pool suffix (``gemini:m:global``) is written as the list entry it belongs
    to. With no list known (no list, no config, a config that cannot be read) the ladder is ``[X]``: no
    list means no switch, as before. An empty origin is not a model: the user's order alone.
    """
    if lane:
        return _lane_ladder(origin, lane)      # 1.9.0.9 (RULES P17): a secondary's own lane
    home = home if home is not None else _home()
    primary, chain = read(home)
    # 1.9.0.6 (Agent Zero issue #1): a LOCAL main model joins only a reply that started on it; KAME never moves or
    # races a reply onto it (it is not in the user's list; a llama.cpp server would reload its model for minutes).
    if primary and _primary_is_local(home) and not any(_same(str(m or "").strip().lower(), primary)
                                                        for m in (origin, started_on)):
        primary = None
    order = ([primary] if primary else []) + list(chain)
    origin = str(origin or "").strip().lower()
    if not chain:
        return [origin] if origin else []
    if not origin:
        return order
    first = next((entry for entry in order if _same(origin, entry)), origin)
    return [first] + [entry for entry in order if entry != first]


def _primary_is_local(home: Optional[Path]) -> bool:
    try:
        kind, config, memo = _config(home)
        if kind != _OK:
            return False
        cached = memo.get("primary_local")
        if cached is None:
            model = config.get("model") if isinstance(config, dict) else None
            if isinstance(model, dict):
                cached = is_local(model.get("provider"), model.get("base_url"))
            else:
                cached = is_local(config.get("provider") if isinstance(config, dict) else "", "")
            memo["primary_local"] = cached
        return bool(cached)
    except Exception:
        return False


def after(origin: str, position: str, home: Optional[Path] = None, lane: str = "") -> List[str]:
    """What follows ``position`` in ``ladder(origin)`` (of the call's ``lane``, 1.9.0.9).

    ``[]`` at the last entry. A position the ladder does not hold (a model Hermes landed on by itself)
    starts a ladder of its own: ``ladder(position)[1:]``."""
    steps = ladder(origin, home, lane=lane)
    position = str(position or "").strip().lower()
    for index, entry in enumerate(steps):
        if position and _same(position, entry):
            return steps[index + 1:]
    return ladder(position, home, started_on=origin, lane=lane)[1:] if position else steps[1:]


#: Hermes' own default for ``agent.api_max_retries`` (``hermes_cli/config_defaults.py``).
HOST_SWITCH_LIMIT_DEFAULT = 3


def switch_limit(home: Optional[Path] = None) -> int:
    """How many times Hermes will switch model in ONE message.

    Read on the live host (1.8.2.7, owner's chain test 2026-10-17): every
    fallback activation is a "rebuilt-message restart", and a turn ends with
    "No reply" once the restarts pass ``agent.api_max_retries`` (default 3,
    ``agent/turn_iteration_prep.py``). A list with more fallback models than
    that can never reach its last ones when the first are all spent.
    """
    home = home if home is not None else _home()
    kind, config, memo = _config(home)
    limit = memo.get("limit")
    if limit is None:
        limit = HOST_SWITCH_LIMIT_DEFAULT
        try:
            agent = config.get("agent") if isinstance(config, dict) else None
            if isinstance(agent, dict) and agent.get("api_max_retries") is not None:
                limit = max(int(agent["api_max_retries"]), 1)
        except Exception:
            pass
        if kind != _BAD:
            memo["limit"] = limit
    return limit
