"""Hermes' own provider profiles from this home's plugins, with KAME's client (since 1.9.1.4).

The same file in two places: ``hermes-kame-api-rotation/kame_home_providers``, which Hermes 1.1 and later load by
themselves with API Rotation (``provides_model_providers`` in its manifest), and ``hermes-kame-provider``, the
separate package a Hermes 1.0 still needs. With both, the profile is taken once.

Hermes 1.0 ships Gemini as a plugin installed in every ``$HERMES_HOME`` (``plugins/google``). A profile a home
plugin registers lives in that home's own layer, which Hermes reads before the process-wide registry, so the
copy ``hermes-kame-api-rotation`` registers process-wide is never asked for it. Hermes' documented way to change
such a profile is another provider plugin of the same home registering the same name after it ("User overrides"
in the model-provider plugin guide): last writer wins. This package is that plugin, and nothing more.

When Hermes scans this home it imports ``google`` and then this package (sorted by name). For every profile of
this home's layer that speaks one API key per request, it registers a *new* profile object of a subclass of the
plugin's class carrying the same field values, through the public ``providers.register_provider`` (the scan puts
it in the home's layer). Everything - endpoints, models, auth, request shaping - is inherited unchanged; only the
two client factories are added, and they ask ``hermes-kame-api-rotation`` (found through the registry it
publishes in ``sys.modules``, per home) for a client that rotates the keys. Without that plugin loaded for this
home, or with KAME switched off, each answers exactly what the plugin's own profile answers.

Only public names of Hermes are used: ``register_provider``, ``list_providers``, ``bound_profile_resolver``.
The client code below is the same as ``hermes-kame-api-rotation/provider_profiles.py`` (a test keeps them equal).
"""

from __future__ import annotations

import dataclasses
import logging
import os
import sys
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

#: The name the rotation plugin publishes itself under (``facade.REGISTRY_KEY``).
REGISTRY_KEY = "kame_rotation_registry_v1"

#: Profiles whose ``auth_type`` means "one API key per request" - the shape KAME can rotate.
_ROTATABLE_AUTH = frozenset({"api_key"})

#: The wires KAME's clients speak.
_ROTATABLE_WIRES = frozenset({"chat_completions", "codex_responses", "anthropic_messages"})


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



def take_home_profiles() -> List[str]:
    """Register KAME's copy of every rotatable profile that a plugin of this home registered. Never raises."""
    try:
        from providers import bound_profile_resolver, list_providers, register_provider

        resolve = bound_profile_resolver()
        profiles = list(list_providers())
    except Exception:
        logger.debug("kame: provider profiles unavailable", exc_info=True)
        return []
    taken: List[str] = []
    for profile in profiles:
        name = getattr(profile, "name", "")
        try:
            if not name:
                continue
            own, _shared = resolve(name)
            if own is None or own is not profile:      # not from a plugin of this home: the rotation plugin's
                continue
            base = type(own)
            if base.__name__.startswith("Kame"):
                # KAME's copy from an earlier load: Hermes reloads an updated plugin while it runs, and a profile
                # the new load does not register goes back to Gemini's own plugin. Take it again, from its class.
                base = base.__mro__[1]
            if getattr(own, "auth_type", "") not in _ROTATABLE_AUTH:
                continue
            if (getattr(own, "api_mode", "") or "chat_completions") not in _ROTATABLE_WIRES:
                continue
            if not dataclasses.is_dataclass(own):
                continue
            register_provider(_copy_as(own, _kame_profile_class(base)))
            taken.append(name)
        except Exception:
            logger.debug("kame: left %s with its plugin's own profile", name or "?", exc_info=True)
    return taken


TAKEN = take_home_profiles()
logger.debug("kame: %d profile(s) of this home's plugins now ask KAME for a client", len(TAKEN))
