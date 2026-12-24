"""KAME's provider profiles: Hermes' own, with KAME's client (1.9.0.5: part of this package).

Until 1.9.0.4 this lived in a second plugin, ``hermes-kame-provider``, because Hermes imports an installed
plugin as a model-provider plugin only when its manifest says ``kind: model-provider``. One package can do
the same through the public ``providers.register_provider()``: ``register(ctx)`` calls :func:`install`, which
forces Hermes' bundled discovery first (so a bundled profile registered later cannot overwrite ours) and
then registers, for every bundled API-key profile, a *new* profile object of a subclass of the bundled
profile's class carrying the same field values. Everything - endpoints, model catalog, auth, request
shaping, error classification - is inherited unchanged. Only the two client factories are added:
``create_client`` (Chat Completions, Responses) and ``create_messages_client`` (Anthropic Messages, asked by
Hermes from the release that offers it on).

* a profile whose bundled ``create_client`` supplies its own client (Gemini's native client) is wrapped by
  ``facade.make_profile_client`` when it speaks an API key, and returned untouched otherwise (OAuth,
  external-process clients);
* otherwise the request goes to ``facade.make_client``;
* if KAME is not loaded for this home (the process-wide profile registry is shared by every profile home a
  gateway serves) or cannot build a client, the answer is exactly what the bundled profile returns.

The bundled profile objects are never modified, wrapped or rebound. The facade is found through the
``sys.modules`` registry the facade publishes (``facade.publish``), keyed by profile home.

1.9.1.4: a profile registered by a plugin of the Hermes home (Gemini on Hermes 1.0, ``plugins/google``) lives in
that home's own layer, read before the process-wide registry. Only another provider plugin of the same home may
replace it (Hermes' documented "User overrides", last writer wins), so the companion ``hermes-kame-provider`` is
back: Hermes imports it right after ``google`` and it registers KAME's copy with the same client code as here.
1.9.0.9 to 1.9.1.3 did it from this package through two private Hermes names, which the catalog does not allow.
Without the companion such a profile is not rotated and ``/kame`` says so (:func:`not_rotated_notice`).
1.9.1.6: the same code travels inside this plugin (``kame_home_providers``) and Hermes 1.1 and later load it with it
(``provides_model_providers``): one install. Only a Hermes 1.0 still needs the separate companion.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import sys
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

#: The name the rotation plugin publishes itself under (``facade.REGISTRY_KEY``).
REGISTRY_KEY = "kame_rotation_registry_v1"

#: Profiles whose ``auth_type`` means "one API key per request" - the shape KAME can rotate. OAuth,
#: external-process and SDK-chain profiles keep Hermes' own client.
_ROTATABLE_AUTH = frozenset({"api_key"})

#: The wires KAME's clients speak: Chat Completions and Responses through ``create_client``, Anthropic
#: Messages through ``create_messages_client`` (a Hermes that does not ask the latter builds its own).
_ROTATABLE_WIRES = frozenset({"chat_completions", "codex_responses", "anthropic_messages"})

#: 1.9.1.4: the companion that takes the profiles of this home's plugins (Gemini on Hermes 1.0) through Hermes'
#: public override path. Hermes offers a plugin no public way to put a profile in a home's layer from outside a
#: scan of that home (the catalog review of 1.9.1.3 asked to drop the two private names 1.9.0.9 used for it).
PROVIDER_PLUGIN = "hermes-kame-provider"
#: The first companion version that takes a home plugin's profiles (1.9.0.4 and older took only bundled ones).
PROVIDER_PLUGIN_MIN = (1, 9, 1, 4)
PROVIDER_INSTALL = "hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-provider"
OLD_PROVIDER_NOTICE = ("hermes-kame-provider is older than API Rotation and does not rotate Gemini on this Hermes: "
                       "update it with `hermes plugins update hermes-kame-provider`, then restart Hermes")

#: Set by Hermes in the child process of ``plugins.isolation: host``.
HOST_ISOLATION_ENV = "HERMES_PLUGIN_HOST_PROCESS"
HOST_ISOLATION_NOTICE = ("API Rotation needs `plugins.isolation: in_process`; in `host` mode Hermes keeps its "
                         "own single-key client")

#: What ``/kame``, the panel and the chat line read.
_STATUS: Dict[str, Any] = {"installed": [], "host_isolation": False, "home": [], "not_rotated": []}


def reset_status() -> None:
    _STATUS["installed"] = []
    _STATUS["host_isolation"] = False
    _STATUS["home"] = []
    _STATUS["not_rotated"] = []


def status() -> Dict[str, Any]:
    """A copy of what ``register_profiles`` did: names installed, and whether host isolation blocked it."""
    return {"installed": list(_STATUS["installed"]), "host_isolation": bool(_STATUS["host_isolation"]),
            "home": list(_STATUS["home"]), "not_rotated": list(_STATUS["not_rotated"])}


# --- finding the facade ------------------------------------------------------------------------------


def _home() -> str:
    try:
        from hermes_constants import get_hermes_home

        return str(get_hermes_home())
    except Exception:
        return os.environ.get("HERMES_HOME", "")


def _rotation_plugin() -> Optional[Any]:
    registry = sys.modules.get(REGISTRY_KEY)
    if registry is None:
        return None
    homes = getattr(registry, "homes", {}) or {}
    return homes.get(os.path.normcase(_home()))


def _facade() -> Optional[Any]:
    plugin = _rotation_plugin()
    return getattr(plugin, "facade", None) if plugin is not None else None


# --- the profile class -------------------------------------------------------------------------------


def _kame_profile_class(base: type) -> type:
    def create_client(self, **client_kwargs: Any) -> Any:
        own = base.create_client(self, **client_kwargs)
        facade = _facade()
        if facade is None:
            return own
        if own is not None:
            maker = getattr(facade, "make_profile_client", None)
            if maker is None:
                return own
            try:
                wrapped = maker(self.name, self, base, client_kwargs, own)
            except Exception:
                logger.warning("kame: %s client could not be wrapped; Hermes keeps its own", self.name,
                               exc_info=True)
                return own
            return own if wrapped is None else wrapped
        try:
            return facade.make_client(self.name, client_kwargs, getattr(self, "api_mode", "") or "")
        except Exception:
            logger.warning("kame: %s client could not be built; Hermes builds its own", self.name, exc_info=True)
            return None

    def create_messages_client(self, **client_kwargs: Any) -> Any:
        own_hook = getattr(base, "create_messages_client", None)
        own = own_hook(self, **client_kwargs) if callable(own_hook) else None
        if own is not None:
            return own
        facade = _facade()
        maker = getattr(facade, "make_messages_client", None) if facade is not None else None
        if maker is None:
            return None
        try:
            return maker(self.name, client_kwargs)
        except Exception:
            logger.warning("kame: %s Messages client could not be built; Hermes builds its own", self.name,
                           exc_info=True)
            return None

    return type("Kame" + base.__name__, (base,), {
        "create_client": create_client,
        "create_messages_client": create_messages_client,
        "__doc__": f"{base.__name__} with KAME's rotating client.",
        "__module__": __name__,
    })


def _copy_as(profile: Any, cls: type) -> Any:
    """A new ``cls`` instance carrying ``profile``'s field values."""
    fields = dataclasses.fields(profile)
    init = {f.name: getattr(profile, f.name) for f in fields if f.init}
    copy = cls(**init)
    for f in fields:
        if not f.init:
            object.__setattr__(copy, f.name, getattr(profile, f.name))
    return copy


# --- installing --------------------------------------------------------------------------------------


def _note_status(kind: str, name: str) -> None:
    """Once per name in one list of ``_STATUS`` (``installed``, ``home``, ``not_rotated``)."""
    if name not in _STATUS[kind]:
        _STATUS[kind].append(name)


def install() -> List[str]:
    """Register KAME's copy of every rotatable bundled profile (process-wide), and note which home plugins'
    profiles the companion took (rotated) or nobody took (not rotated). Returns the rotated names. Never raises."""
    try:
        import providers

        # Forces Hermes' bundled discovery: a bundled profile registered later cannot overwrite ours.
        profiles = list(providers.list_providers())
    except Exception:
        logger.debug("kame: provider profiles unavailable", exc_info=True)
        return []
    done: List[str] = []
    for profile in profiles:
        name = getattr(profile, "name", "")
        try:
            if not name:
                continue
            source = providers.provider_source(name)
            if source not in ("bundled", "user"):
                continue
            if type(profile).__name__.startswith("Kame"):
                # Already KAME's: from this package (a second home's), or, for a home plugin's profile, from the
                # package that takes it inside Hermes' scan of this home (kame_home_providers or the companion).
                if source == "user":
                    if not (_from_inside(profile) or provider_installed()):
                        # A companion from 1.9.0.4 or older: its profile does not rotate (old_provider_notice).
                        _note_status("not_rotated", name)
                        continue
                    _note_status("home", name)
                    done.append(name)
                continue
            if getattr(profile, "auth_type", "") not in _ROTATABLE_AUTH:
                continue
            if (getattr(profile, "api_mode", "") or "chat_completions") not in _ROTATABLE_WIRES:
                continue
            if not dataclasses.is_dataclass(profile):
                continue
            if source == "user":
                # A home plugin's profile (Gemini on Hermes 1.0): a process-wide copy would never be asked, and
                # only a provider plugin of this home may replace it. Without the companion it is not rotated.
                _note_status("not_rotated", name)
                logger.warning("kame: %s comes from a plugin in this Hermes home; its keys are rotated only with "
                               "%s installed", name, PROVIDER_PLUGIN)
                continue
            providers.register_provider(_copy_as(profile, _kame_profile_class(type(profile))))
            done.append(name)
        except Exception:
            logger.debug("kame: left %s with Hermes' own profile", name or "?", exc_info=True)
    for name in done:
        _note_status("installed", name)
        if name in _STATUS["not_rotated"]:
            _STATUS["not_rotated"].remove(name)
    logger.debug("kame: %d provider profile(s) now ask KAME for a client", len(done))
    return done


def ensure() -> List[str]:
    """Notice when Hermes put a home plugin's own profile back (an update of the google plugin while Hermes runs):
    a public rescan of the home lets the companion take it again; otherwise the name is reported not rotated
    until Hermes restarts. Called at each turn's start: one lookup per name rotated through the companion.
    Returns the names taken again. Never raises."""
    names = list(_STATUS["home"])
    if not names:
        return []
    try:
        import providers

        lost = [n for n in names
                if not type(providers.get_provider_profile(n)).__name__.startswith("Kame")]
    except Exception:
        return []
    if not lost:
        return []
    try:
        # Public: re-scan this home's plugin dirs; the companion takes a profile again when Hermes imports it.
        providers.refresh_bound_home()
    except Exception:
        logger.debug("kame: home rescan unavailable", exc_info=True)
    _STATUS["home"] = [n for n in _STATUS["home"] if n not in lost]
    again = [n for n in install() if n in lost]
    if again:
        logger.info("kame: %s was re-imported by Hermes; API Rotation took it again", ", ".join(again))
    return again


def register_profiles() -> List[str]:
    """What ``register(ctx)`` calls: install the profiles unless Hermes runs plugins in ``host`` isolation."""
    if os.environ.get(HOST_ISOLATION_ENV) == "1":
        _STATUS["host_isolation"] = True
        logger.warning("kame: %s", HOST_ISOLATION_NOTICE)
        return []
    _STATUS["host_isolation"] = False
    return install()


# --- what to tell the user ---------------------------------------------------------------------------


def _provider_version() -> Optional[tuple]:
    """The installed companion's version as a tuple, ``None`` when it is not installed in this home."""
    try:
        home = _home()
        folder = os.path.join(home, "plugins", PROVIDER_PLUGIN) if home else ""
        if not folder or not os.path.isdir(folder):
            return None
        manifest = os.path.join(folder, "plugin.yaml")
        if not os.path.isfile(manifest):
            return ()  # a folder without a version: treated as an old companion
        with open(manifest, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("version:"):
                    text = line.split(":", 1)[1].strip().strip('"').strip("'")
                    return tuple(int(part) for part in text.split(".") if part.isdigit())
        return ()
    except Exception:
        return None


def _from_inside(profile: Any) -> bool:
    """Whether a package that takes home plugins' profiles made this one: ``kame_home_providers``, which Hermes 1.1
    loads from inside this plugin, or a companion from 1.9.1.4 on (an older one has no ``take_home_profiles``)."""
    return hasattr(sys.modules.get(type(profile).__module__), "take_home_profiles")


def provider_installed() -> bool:
    """Whether a companion that takes home plugins' profiles (1.9.1.4 or later) is installed in this home."""
    version = _provider_version()
    return version is not None and version >= PROVIDER_PLUGIN_MIN


def old_provider_present() -> bool:
    """Whether a companion from 1.9.0.4 or older is installed (it never takes a home plugin's profile)."""
    version = _provider_version()
    return version is not None and version < PROVIDER_PLUGIN_MIN


def old_provider_notice() -> str:
    """The "update the companion" sentence, or ``""`` when no old companion is installed."""
    return OLD_PROVIDER_NOTICE if old_provider_present() else ""


def isolation_notice() -> str:
    return HOST_ISOLATION_NOTICE if _STATUS["host_isolation"] else ""


def not_rotated_notice() -> str:
    """Providers whose profile comes from a plugin in this home that no KAME package took."""
    names = _STATUS["not_rotated"]
    if not names:
        return ""
    which = ", ".join(names)
    if provider_installed():
        return (f"{which} comes from a plugin in this Hermes home that Hermes reloaded: its keys are NOT rotated "
                "until Hermes restarts")
    if old_provider_present():
        return ""  # old_provider_notice already says it, with the command
    return (f"{which} comes from a plugin in this Hermes home: its keys are NOT rotated until you update Hermes to 1.1 "
            f"or newer, or install the companion hermes-kame-provider (`{PROVIDER_INSTALL}`), then restart Hermes")


def problems() -> List[str]:
    """The notices that mean something does not work (shown as a problem, not a tip)."""
    return [text for text in (isolation_notice(), old_provider_notice(), not_rotated_notice()) if text]


def notices() -> List[str]:
    """Every sentence the readouts (``/kame``, the panel, the chat line) owe the user about this package. 1.9.1.5: the
    chat says once when a provider's keys are not rotated, too: an update from 1.9.1.3 without the companion stopped
    Gemini's rotation and only ``/kame`` told."""
    return problems()
