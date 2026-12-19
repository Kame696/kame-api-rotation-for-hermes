"""1.9.0.7 (H3): the request Hermes built for one model, reshaped for another entry of the user's list.

``for_entry(kwargs, home, target)`` returns the kwargs to send to ``target`` (a ``Spot``), or ``None`` when KAME cannot
build them (the entry then counts as ``foreign`` for this call: Hermes alone can serve it).

* **Same profile** (Gemini to Gemini, one endpoint): the kwargs are copied with ``model`` set to the target, and the
  parts the provider's profile owns are rebuilt through Hermes' public seams: the reasoning config of each model
  (``hermes_constants.resolve_reasoning_config``, "the single chokepoint ... fallback activation"), then
  ``profile.build_extra_body`` and ``profile.build_api_kwargs_extras`` for the home model and for the target. What the
  home model's build produced and the target's does not is removed; what the target's produces is set. Anything
  Hermes added itself (the timeout, the user's ``request_overrides``, the prompt cache key, session tags the two builds
  agree on) is left as Hermes put it. If a seam fails, the 1.9.0.6 rule stands: only ``model`` changes.
* **Another profile, the same wire** (chat completions): Hermes' own
  ``agent.transports.chat_completions.ChatCompletionsTransport().build_kwargs`` builds the request for the target
  from the same messages and tools, so the messages are sanitized for the target (thought signatures, reasoning
  fields) and its max tokens, reasoning and extra body are its profile's. ``None`` when the build needs something KAME
  does not hold (it raises).
* A Responses or Anthropic Messages call serves same-profile entries only.

Every host name used is public (``hermes_cli/data/plugin_api.json`` group 0: ``providers``, ``providers.base``,
``agent.transports.chat_completions``, ``hermes_cli.config``, ``hermes_constants``). Tests inject their own.
Never raises.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

#: Native Gemini reads only these ``extra_body`` keys (``chat_completions.py``: any other is an unknown field, a 400).
NATIVE_GEMINI_BODY = ("thinking_config", "thinkingConfig", "max_output_tokens")
#: Keys of a request that are the conversation, never a profile's.
_CONVERSATION = ("model", "messages", "tools", "tool_choice", "stream", "timeout", "extra_body")

_LOGGED: set = set()


@dataclass(frozen=True)
class Spot:
    """Where a request goes: the list entry (``provider:model`` lower case), the provider's name, the model as the
    user wrote it, the endpoint, and the wire (``chat_completions``, ``codex_responses``, ``anthropic_messages``)."""

    entry: str
    provider: str
    model: str
    base_url: str = ""
    wire: str = "chat_completions"


def domain_of(base_url: str, provider: str = "") -> str:
    """The lock domain of an endpoint: its host (every Gemini model on one host shares Google's lock)."""
    try:
        host = urlparse(str(base_url or "")).hostname or ""
    except Exception:  # noqa: BLE001
        host = ""
    if host:
        return host.lower()
    if str(provider or "").lower() in ("gemini", "google", "google-gemini", "google-ai-studio"):
        return "generativelanguage.googleapis.com"
    return str(provider or "").lower()


def _same_endpoint(a: str, b: str) -> bool:
    return str(a or "").rstrip("/").lower() == str(b or "").rstrip("/").lower() or not a or not b


def same_profile(home: Spot, target: Spot) -> bool:
    return (home.provider.lower() == target.provider.lower() and _same_endpoint(home.base_url, target.base_url))


def _is_native_gemini(base_url: str) -> bool:
    try:
        host = urlparse(str(base_url or "")).hostname or ""
    except Exception:  # noqa: BLE001
        return False
    return host.endswith("generativelanguage.googleapis.com") and "/openai" not in str(base_url or "")


def _host_profiles() -> Callable[[str], Any]:
    from providers import get_provider_profile

    return get_provider_profile


def _host_reasoning() -> Callable[[str], Any]:
    from hermes_cli.config import load_config_readonly
    from hermes_constants import resolve_reasoning_config

    def reasoning(model: str) -> Any:
        return resolve_reasoning_config(load_config_readonly(), model)
    return reasoning


def _host_build() -> Callable[..., Dict[str, Any]]:
    from agent.transports.chat_completions import ChatCompletionsTransport

    def build(**params: Any) -> Dict[str, Any]:
        return ChatCompletionsTransport().build_kwargs(**params)
    return build


def _log_once(what: str, exc: BaseException) -> None:
    if what in _LOGGED:
        return
    _LOGGED.add(what)
    logger.info("kame: %s (%s: %s)", what, type(exc).__name__, exc)


def _profile_parts(profile: Any, model: str, base_url: str, rc: Any) -> Dict[str, Dict[str, Any]]:
    body = profile.build_extra_body(session_id=None, model=model, base_url=base_url, reasoning_config=rc) or {}
    extra, top = profile.build_api_kwargs_extras(reasoning_config=rc, model=model, base_url=base_url,
                                                session_id=None) or ({}, {})
    merged = dict(body)
    merged.update(extra or {})
    return {"body": merged, "top": dict(top or {})}


def _same_profile(kwargs: Dict[str, Any], home: Spot, target: Spot, profiles: Callable, reasoning: Callable
                  ) -> Dict[str, Any]:
    out = dict(kwargs)
    out["model"] = target.model
    if target.wire != "chat_completions":
        return out                       # Responses / Messages: the model only, as 1.9.0.6
    try:
        profile = profiles(target.provider)
        if profile is None:
            return out
        base_url = target.base_url or getattr(profile, "base_url", "") or ""
        h = _profile_parts(profile, str(home.model), base_url, reasoning(str(home.model)))
        t = _profile_parts(profile, str(target.model), base_url, reasoning(str(target.model)))
    except Exception as exc:  # noqa: BLE001 - a seam that fails: the model alone changes
        _log_once(f"could not rebuild the profile's parts for {target.entry}; only the model changes", exc)
        return out
    body = dict(out.get("extra_body") or {}) if isinstance(out.get("extra_body"), dict) else {}
    for name in h["body"]:
        if name not in t["body"]:
            body.pop(name, None)
    for name, value in t["body"].items():
        body[name] = value
    if _is_native_gemini(base_url):
        body = {k: v for k, v in body.items() if k in NATIVE_GEMINI_BODY}
    if body:
        out["extra_body"] = body
    else:
        out.pop("extra_body", None)
    for name in h["top"]:
        if name not in t["top"] and name not in _CONVERSATION:
            out.pop(name, None)
    for name, value in t["top"].items():
        if name not in _CONVERSATION:
            out[name] = value
    return out


def _other_profile(kwargs: Dict[str, Any], home: Spot, target: Spot, profiles: Callable, reasoning: Callable,
                   build: Callable) -> Optional[Dict[str, Any]]:
    if home.wire != "chat_completions" or target.wire != "chat_completions":
        return None                      # a Responses or Messages call serves same-wire entries only
    profile = profiles(target.provider)
    if profile is None:
        return None
    base_url = target.base_url or getattr(profile, "base_url", "") or ""
    params: Dict[str, Any] = {
        "model": target.model,
        "messages": list(kwargs.get("messages") or []),
        "tools": kwargs.get("tools"),
        "provider_profile": profile,
        "base_url": base_url,
        "reasoning_config": reasoning(str(target.model)),
        "provider_name": target.provider,
    }
    if kwargs.get("timeout") is not None:
        params["timeout"] = kwargs.get("timeout")
    # max tokens: Hermes' build applies the target profile's own ``get_max_tokens`` (``profile_max``) as it does for
    # its own requests; nothing is added here, so the request is the one Hermes would build
    built = dict(build(**params))
    for name in ("stream", "stream_options"):
        if name in kwargs and name not in built:
            built[name] = kwargs[name]
    return built


def for_entry(kwargs: Any, home: Spot, target: Spot, *, profiles: Optional[Callable] = None,
              reasoning: Optional[Callable] = None, build: Optional[Callable] = None) -> Optional[Dict[str, Any]]:
    """The kwargs for ``target``, or ``None`` when KAME cannot build them (see the module docstring). Never raises;
    Hermes' own dict is never changed."""
    try:
        kwargs = dict(kwargs or {})
        if target.entry == home.entry and target.model == home.model:
            return kwargs
        try:
            profiles = profiles or _host_profiles()
            reasoning = reasoning or _host_reasoning()
        except Exception as exc:  # noqa: BLE001 - no host seams (a test, a stripped install)
            if same_profile(home, target):
                _log_once("Hermes' profile seams are not importable; a sibling gets the model name only", exc)
                return dict(kwargs, model=target.model)
            _log_once("Hermes' profile seams are not importable; another provider cannot be served here", exc)
            return None
        if same_profile(home, target):
            return _same_profile(kwargs, home, target, profiles, reasoning)
        try:
            return _other_profile(kwargs, home, target, profiles, reasoning, build or _host_build())
        except Exception as exc:  # noqa: BLE001 - a parameter KAME does not hold: foreign for this call
            _log_once(f"could not build a request for {target.entry}; Hermes serves it", exc)
            return None
    except Exception as exc:  # noqa: BLE001
        _log_once("could not reshape a request", exc)
        return None


def vary_copy(kwargs: Dict[str, Any], n: int) -> Dict[str, Any]:
    """1.9.1.5: copy ``n`` of a request (the fan), with ``n`` newlines in front of its first tool's description, so no
    two requests of a reply start with the same text. On Google's Interactions route, the one Hermes uses, requests
    that start alike wait in one queue, where a copy buys nothing; different ones wait apart
    (research/1.9.1.5/PHASE1_FINDINGS.md L). Any provider may do the same with prompts that start alike, and newlines
    change no instruction. A request without tools is copied as it is. Hermes' own dicts are never changed."""
    try:
        tools = list(kwargs["tools"])
        first = holder = dict(tools[0])
        if isinstance(first.get("function"), dict):
            holder = first["function"] = dict(first["function"])
        holder["description"] = "\n" * n + holder["description"]
        return dict(kwargs, tools=[first] + tools[1:])
    except Exception:  # noqa: BLE001 - no tools, or a shape KAME does not know
        return dict(kwargs)


__all__ = ["Spot", "for_entry", "same_profile", "domain_of", "vary_copy", "NATIVE_GEMINI_BODY"]
