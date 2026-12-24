"""1.9.0.7 (H1): the kinds adapter - a refusal as the port reads it, mapped onto one kind of the decision core.

The port keeps its own readers (``core.classify``, the transport's ``_on_failure``, which records the refusal and rests
the key on the carousel). This module only names the result in the shared vocabulary of ``core.decide``
(PLAN_1.9.0.7.md section 1.1): the core then decides what to do. It also holds the provider's words for a refusal of
the payload itself (moved here from ``payload_pace``, which 1.9.0.7 deletes: the core's lock ledger replaces it).

Pure: no I/O, no logging, never raises. A key never appears in what it returns.
"""
from __future__ import annotations

import json
import re
from typing import Any, NamedTuple, Optional, Tuple

from . import decide
from .provider_quirks import names_broken_answer, names_one_model, quota_reach

#: The words a provider uses for a refusal of the payload itself (Google, 2026-11-24). Lower-case substrings.
IDENTICAL_PAYLOAD_INDICATORS = (
    "identical or near-identical request",
    "near-identical request",
    "identical request payload",
    "duplicate request payload",
)

#: 1.9.0.7 (study, A0 item 1): a 4xx that names the provider's explicit cache. Matched on the text with spaces,
#: dashes and underscores taken out, lower case.
CACHE_MARKERS = ("cachedcontent", "cachecontrol", "explicitcaching", "cachingisnotsupported")

#: A provider's own timeout statuses (the provider answered, so the MODEL is slow, not the key): ``model_busy``.
PROVIDER_TIMEOUT_STATUSES = frozenset({408, 499, 504, 524})

#: A 429 that names no window: the user's "Rest after an unsized throttle" (``Walk.__init__`` reads it), 30 s by default.
#: It is a floor under the owner's ladder for the bare ``RESOURCE_EXHAUSTED`` (``core.carousel``): 0 gives 1, 2, 4 ... s.
UNSIZED_REST_S = 30.0

#: The port's own kinds (``_on_failure``, ``vocabulary``) and the core kind each one is.
_INTERNAL = {
    "daily": decide.DAY_SPENT,
    "per_minute": decide.MINUTE_SPENT,
    "rate_limit": decide.MINUTE_SPENT,
    "payload_repeat": decide.IDENTICAL_LOCK,
    "server": decide.MODEL_BUSY,
    "model_not_ready": decide.MODEL_BUSY,
    "model_missing": decide.MODEL_MISSING,
    "auth": decide.CREDENTIAL,
    "auth_permanent": decide.CREDENTIAL,
    "revoked": decide.CREDENTIAL,
    "denied": decide.CREDENTIAL,
    "auth_refresh": decide.CREDENTIAL,
    "insufficient_quota": decide.BILLING,
    "billing": decide.BILLING,
    "content_filter": decide.REQUEST_FAULT,
    "upstream_error": decide.MODEL_BUSY,        # an aggregator relays the failure of the model's host (1.9.1.6)
    "host_breaker": decide.REQUEST_FAULT,
    "empty": decide.EMPTY,
}

#: 1.9.1.6: the statuses on which the port's word means the REQUEST was refused though the status alone says a key or a
#: server: a relayed failure of these, and a terminal "other" on those (llama.cpp's full context is a 500, a safety
#: refusal a 403). Never a 503: "no available channel" is nobody serving the model now.
_OF_THE_REQUEST = {"upstream_error": (400, 404, 413, 422), "other": (401, 403, 500)}

_TOO_BIG_WORDS = ("context_length_exceeded", "maximum context length", "context length", "context window",
                  "too many tokens", "prompt is too long", "input is too long", "exceeds the maximum number of tokens",
                  "request entity too large", "payload too large")
_RETRY_DELAY = re.compile(r'"?retry_?delay"?\s*[:=]\s*"?(\d+(?:\.\d+)?)s', re.I)
#: B0.6: "Please retry in 7h32m10.5s" - the return a daily refusal states, kept for display only
_RETRY_IN = re.compile(r"retry in\s+(?:(\d+)\s*h\s*)?(?:(\d+)\s*m(?!s)\s*)?(?:(\d+(?:\.\d+)?)\s*s)?", re.I)
_QUOTA_MODEL = re.compile(r'"?quota_?dimensions"?\s*:\s*\{[^{}]*?"model"\s*:\s*"([^"]+)"', re.I)


class Kind(NamedTuple):
    """What a refusal is to the core: its kind, the retry the provider stated (seconds) and the model a daily 429
    names as its quota bucket (``None`` when none). Unpacks as the plan's ``(kind, retry_after_s, bucket_named)``."""

    kind: str
    retry_after_s: Optional[float] = None
    bucket_named: Optional[str] = None


def is_identical_refusal(text: Any) -> bool:
    """Did the provider refuse this request for being sent too often (the identical-payload lock)?"""
    try:
        low = str(text or "").lower()
    except Exception:  # noqa: BLE001 - a reader never raises
        return False
    return any(word in low for word in IDENTICAL_PAYLOAD_INDICATORS)


def _safe(read: Any, default: Any = None) -> Any:
    try:
        return read()
    except Exception:  # noqa: BLE001 - hostile attributes on a third-party exception
        return default


def quota_said(exc: Any, clean: Any) -> Tuple[str, int]:
    """1.9.1.5: who pays for the refused key and how many requests a day it has, in the provider's own words
    (``decide.quota_words``). ``clean`` takes off what Hermes adds to a provider's message
    (``host_text.without_advice``): its paragraph about the free tier is no word of the provider on this key."""
    try:
        return decide.quota_words(_texts(exc, clean=clean))
    except Exception:  # noqa: BLE001 - not read: not known
        return "", 0


def of_one_model(kind: str, exc: Any, clean: Any) -> bool:
    """1.9.1.6: a "this key may not", or an allowance that is over, whose own words are about one model (``kind``: the
    failure's; ``clean`` as in ``quota_said``)."""
    try:
        words = _texts(exc, clean=clean)
        if kind in ("insufficient_quota", "billing"):
            return quota_reach("insufficient_quota", "", words, "") == "per_model"
        return kind == "denied" and names_one_model(words)
    except Exception:  # noqa: BLE001 - not read: the whole key, as before
        return False


def _texts(exc: Any, text: str = "", clean: Any = None) -> str:
    """Everything the refusal says, as one text: the message, the parsed body, the details and the response's own
    text, each through ``clean`` when given. Bounded; never raises."""
    parts = [str(text or "")]
    if exc is not None:
        parts.append(_safe(lambda: str(exc), "") or "")
        for name in ("body", "details", "message"):
            value = _safe(lambda: getattr(exc, name, None))
            if value is None:
                continue
            if isinstance(value, (dict, list, tuple)):
                parts.append(_safe(lambda: json.dumps(value, default=str), "") or "")
            else:
                parts.append(_safe(lambda: str(value), "") or "")
        response = _safe(lambda: getattr(exc, "response", None))
        if response is not None:
            parts.append(_safe(lambda: str(getattr(response, "text", "") or ""), "") or "")
    joined = " ".join(p if clean is None else clean(p) for p in parts if p)
    return joined[:40000]


def _status_of(exc: Any, status: Any) -> Optional[int]:
    for value in (status, _safe(lambda: getattr(exc, "status_code", None)),
                  _safe(lambda: getattr(getattr(exc, "response", None), "status_code", None)),
                  _safe(lambda: getattr(exc, "code", None))):
        if isinstance(value, bool):
            continue
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if 100 <= number <= 599:
            return number
    return None


def _internal_kind(verdict: Any) -> str:
    """The port's word for this refusal: a ``core.classify.Verdict`` (its ``kind``), or the kind string the
    transport's ``_on_failure`` returned. ``""`` when there is none."""
    if verdict is None:
        return ""
    if isinstance(verdict, str):
        return verdict.strip().lower()
    for name in ("kind", "reason"):
        value = _safe(lambda: getattr(verdict, name, None))
        if isinstance(value, str) and value:
            return value.strip().lower()
    return ""


def _window(verdict: Any) -> str:
    value = _safe(lambda: getattr(verdict, "quota_window", ""), "") if verdict is not None else ""
    return str(value or "").lower()


def _bucket_named(texts: str) -> Optional[str]:
    match = _QUOTA_MODEL.search(texts)
    if not match:
        return None
    named = match.group(1).strip()
    if named.lower().startswith("models/"):
        named = named[len("models/"):]
    return named or None


def _retry(texts: str, verdict: Any) -> Optional[float]:
    reset_at = _safe(lambda: getattr(verdict, "reset_at", None)) if verdict is not None else None
    if isinstance(reset_at, (int, float)) and not isinstance(reset_at, bool) and reset_at > 0:
        import time as _time

        left = float(reset_at) - _time.time()
        if left > 0:
            return left
    match = _RETRY_DELAY.search(texts)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return None
    return None


def _stated_return(exc: Any, texts: str, verdict: Any) -> Optional[float]:
    """The seconds until the return a daily refusal states: a ``retry-after`` header (seconds), ``retryDelay``, or the
    body's "retry in Nh Nm Ns"; ``None`` when it states nothing. Display only (B0.6)."""
    headers = _safe(lambda: getattr(getattr(exc, "response", None), "headers", None))
    if headers is not None:
        raw = _safe(lambda: headers.get("retry-after") or headers.get("Retry-After"))
        try:
            if raw is not None and float(raw) > 0:
                return float(raw)
        except (TypeError, ValueError):
            pass
    found = _retry(texts, verdict)
    if found is not None:
        return found
    for match in _RETRY_IN.finditer(texts):
        h, m, s = match.groups()
        if h or m or s:
            total = int(h or 0) * 3600 + int(m or 0) * 60 + float(s or 0)
            if total > 0:
                return total
    return None


def _compact(low: str) -> str:
    return re.sub(r"[\s_\-]", "", low)


def to_kind(exc: Any, verdict: Any = None, *, status: Any = None, text: str = "", stream_started: bool = False,
            first_byte: bool = False, terminal: bool = False) -> Kind:
    """``(kind, retry_after_s, bucket_named)`` of one refusal (PLAN_1.9.0.7.md section 1.1, H1).

    ``verdict`` is the port's reading: a ``core.classify.Verdict`` or the internal kind ``_on_failure`` returned
    (``daily``, ``per_minute``, ``server``, ``timeout``, ``payload_repeat`` ...); ``None`` reads the refusal alone.
    ``terminal`` says the port found the REQUEST refused (``is_terminal``): with no finer kind it is a
    ``request_fault``. ``stream_started`` / ``first_byte`` say how far a stream got: taken for the callers, and no
    reading depends on them (whatever has no name is a dead connection, the next key). Never raises."""
    del stream_started, first_byte
    try:
        return _to_kind(exc, verdict, status=status, text=text, terminal=terminal)
    except Exception:  # noqa: BLE001 - the adapter never fails a reply
        return Kind(decide.DEAD_CONNECTION)


def _to_kind(exc, verdict, *, status, text, terminal) -> Kind:
    if isinstance(exc, (InterruptedError, KeyboardInterrupt, GeneratorExit)):
        return Kind(decide.USER_STOP)
    texts = _texts(exc, text)
    low = texts.lower()
    code = _status_of(exc, status)
    internal = _internal_kind(verdict)
    window = _window(verdict)

    # the identical-payload lock is about the request, whatever else the reading said
    if internal == "payload_repeat" or is_identical_refusal(low):
        return Kind(decide.IDENTICAL_LOCK)
    # what the model wrote is quoted in it, so it is read before any other word
    if names_broken_answer(code, texts):
        return Kind(decide.BROKEN_ANSWER)
    # a refusal that names the explicit cache: once more without it
    if (code is None or 400 <= code < 500) and any(m in _compact(low) for m in CACHE_MARKERS):
        return Kind(decide.CACHE_REFUSED)
    if internal == "model_missing":
        return Kind(decide.MODEL_MISSING)
    if code == 413 or ((terminal or internal in ("other", "")) and code in (400, 413, 422, None)
                       and any(word in low for word in _TOO_BIG_WORDS)):
        return Kind(decide.TOO_BIG)
    if terminal and code in _OF_THE_REQUEST.get(internal, ()):
        return Kind(decide.REQUEST_FAULT)

    # quota: a day is not a minute (the quotaId says which; the retryDelay of a day says nothing)
    daily = (internal == "daily" or window == "per_day" or "perday" in _compact(low)
             or "requestsperday" in _compact(low))
    if daily and (code in (429, None) or internal == "daily"):
        # B0.6: the stated return is for display only (Ledger.stated_until); the core rests for DAILY_COOLDOWN_S
        return Kind(decide.DAY_SPENT, _stated_return(exc, texts, verdict), _bucket_named(texts))
    if internal in ("per_minute", "rate_limit") or (code == 429 and internal in ("", "other")):
        retry = _retry(texts, verdict)
        if retry is None and window in ("", "unknown") and "perminute" not in _compact(low):
            retry = UNSIZED_REST_S
        return Kind(decide.MINUTE_SPENT, retry)

    # the model, not the key
    if internal == "timeout":
        if code in PROVIDER_TIMEOUT_STATUSES:
            return Kind(decide.MODEL_BUSY)
        return Kind(decide.DEAD_CONNECTION)
    if code in PROVIDER_TIMEOUT_STATUSES:
        return Kind(decide.MODEL_BUSY)
    mapped = _INTERNAL.get(internal)
    if mapped is not None:
        return Kind(mapped)
    if code is not None and 500 <= code < 600 and code != 501:
        return Kind(decide.MODEL_BUSY)
    if code is None and any(word in low for word in ("overloaded", "high demand", "unavailable")):
        return Kind(decide.MODEL_BUSY)
    if code == 404 and internal in ("", "other") and "not found" in low and not terminal:
        return Kind(decide.MODEL_MISSING)
    if code in (401, 403):
        return Kind(decide.CREDENTIAL)
    if code == 402:
        return Kind(decide.BILLING)
    if terminal:
        return Kind(decide.REQUEST_FAULT)
    # a connection that died, a stream that closed before its first byte, a leg silent past its ceiling, or any
    # other failure the port rotates on: the next key of the same model
    return Kind(decide.DEAD_CONNECTION)
