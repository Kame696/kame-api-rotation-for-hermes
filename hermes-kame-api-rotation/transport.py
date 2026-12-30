"""The carousel, owned by KAME's own client instead of wrapped around Hermes'.

Until 1.8.1.8 this logic lived in ``dispatch_binding``, which replaced the two
Hermes functions every model call goes through. The plugin catalog's rule 9
forbids that (NousResearch/hermes-agent#131918), so 1.8.1.9 moves it one level
down: Hermes builds a client for each provider through the provider profile's
public ``create_client`` seam, the companion ``hermes-kame-provider`` plugin
answers that seam with ``facade.KameClient``, and every request that client is
asked to make runs through :class:`KameTransport` here.

The decisions are the 1.8.1.8 decisions, byte for byte where they do not touch
the agent: ``_on_failure`` (how a refusal is read, how long the key rests, when
the pool has proved the *request* is at fault), the unanimity rules, the
recovery wait, the resume budget and the stitcher. What changed is only where
the request comes from and where the answer goes:

* the key is chosen per call and handed to a per-key inner client, instead of
  being written onto the agent;
* a streamed answer reaches Hermes through the iterator this module yields,
  so "what the user has seen" is what this module passed on, and a cut answer
  is continued on another key inside the same stream Hermes is reading;
* a tool call is held until it is complete, so a stream that dies in the
  middle of one can be asked for again without Hermes ever holding half of it;
* while every key rests, the stream yields an empty keep-alive chunk now and
  then, so Hermes' own silence watchdog — which resets on every chunk — sees a
  provider that is alive rather than one that hung.
"""

from __future__ import annotations

import itertools
import contextvars
import json
import logging
import os
import queue
import re
import threading
import time
from collections import OrderedDict, deque
from types import SimpleNamespace
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from . import chat_line, chats, host_text, learned, recorder, runtime, self_view, settings, timings, wires
from .core import aux_budget, evidence, kinds, model_missing, multikey, provider_quirks, stitch, switch_budget, vocabulary
from .core.storm import StormFilter, Verdict as StormVerdict
from .core.events import EVENTS
from .core.carousel import (
    EMPTY_REST_S,
    DENIED_REST_S,
    REJECTED_REST_S,
    EMPTY_RETRY_BUDGET,
    ENGINE,
    Carousel,
    fingerprint,
    format_duration,
    is_bare_resource_exhausted,
    is_terminal,
)
from .core.classify import classify, looks_like_upstream_wrapper, resolve_evidence_body
from .core.lifetime import LIFETIME
from .core.model_health import HEALTH
from .core.quota import QuotaScope

try:
    # 1.9.0.7 (H12): the speech module loads with this one, never on a reply's path. Imported inside the walk, its
    # httpx import cost about a second before the first request of a process that had not loaded it yet (measured
    # 2026-12-04 in tests/test_1_9_0_1_matrix.py case 9; Hermes itself loads it in register(), so it never paid).
    from . import voice as _voice
except Exception:  # pragma: no cover - a reply never depends on speech
    _voice = None

logger = logging.getLogger(__name__)

#: 1.9.0.8: ``_close_row`` checks and sets a call's ``_kame_closed`` under this lock (two threads, one row).
_CLOSE_ROW_LOCK = threading.Lock()

#: What the storm filter would have said if it were switched off: print
#: everything, hold nothing back. A constant rather than a branch around the
#: logging block, so the switched-off path runs the same code as the other one
#: and cannot drift away from it.
_ALWAYS_LOUD = StormVerdict(speak_full=True)
#: Raised to mean "the user pressed the button", not "the provider failed".
#: Retrying these would ignore an interrupt, so they pass straight through.
_CONTROL_FLOW = (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError)

#: Longest single sleep while the whole pool is resting. Slept in one-second
#: slices so an interrupt is honoured within a second, and re-checked after so
#: a key that recovers early is used immediately.
_SLEEP_SLICE_S = 1.0
_MAX_SLEEP_S = 60.0

# 1.8.2.3. Three hint families, one per truth an error can carry.
#
# TRANSIENT — the next call on a fresh key very likely succeeds: per-minute
# throttles, timeouts, server errors, connection resets, a dropped stream,
# an empty answer. Retrying is the right move and the agent should know it.
#
# QUOTA_WALL — a daily/monthly quota is genuinely spent. This is the v1/v2
# bug the design pass called out: a "retry and you will succeed" hint on a
# daily quota turns a clean failure into an agent retry loop, because the
# one thing that will NOT help until the quota rolls over is retrying.
# The hint says the opposite, in the same breath it names the wait.
#
# PERMANENT — auth, billing, permission, a model the key may not use: no
# amount of retrying repairs these, and the hint says so.
#
# Unknown kinds get NO hint: a confident wrong hint is worse than silence.
_TRANSIENT_KINDS = frozenset({
    "timeout", "server", "server_overload", "connection",
    "rate_limit", "empty", "",  # empty kind = unknown -> transient-shaped silence below
})
_QUOTA_WALL_KINDS = frozenset({
    "quota", "daily", "insufficient_quota",
})
_PERMANENT_KINDS = frozenset({
    "auth", "billing", "denied", "permission",
})
_RETRY_HINT = (
    "\n\n⚠️ This appears to be a temporary API issue.  "
    "Retrying the same tool call will very likely succeed."
)
_QUOTA_HINT = (
    "\n\n⛔ This is a spent daily/monthly quota, not a temporary failure.  "
    "Do NOT keep retrying this model now — switch model or wait for the quota "
    "to roll over."
)
_PERMANENT_HINT = (
    "\n\n⛔ This failure will repeat until its cause is fixed (a bad or "
    "unauthorised key, or a model this key may not use).  Retrying will not help."
)
_RETRY_HINT_MARKER = "Retrying the same tool call"
_QUOTA_HINT_MARKER = "Do NOT keep retrying"
_PERMANENT_HINT_MARKER = "Retrying will not help"


class KamePoolResting(Exception):
    """Every key of this model is resting for long and Hermes has another model.

    1.8.2.7 (decisions/0025, notes/2026-10-16-fallback-design-review.md). Raised
    instead of waiting, ONLY when the user set a fallback chain in Hermes and
    turned off "never fall back to another model". The shape is chosen so Hermes
    takes its fastest correct path: ``__init__._on_api_error_classification``
    maps this class to ``upstream_rate_limit`` (no host pool rotation, no pool
    gate, eager switch), and ``body["error"]["reset_at"]`` is where the host
    reads the cooldown that decides when it returns to the primary model.
    ``status_code`` is 429 so a hook that fails still reads a rate limit. No
    ``response`` and no ``retry_after`` on purpose: no header may add a backoff.
    """

    status_code = 429

    def __init__(self, message: str, reset_at: float) -> None:
        super().__init__(message)
        self.body = {"error": {
            "code": "kame_pool_resting",
            "type": "kame_pool_resting",
            "message": message,
            "reset_at": float(reset_at),
        }}


class _NoChain:
    """A mixin: this error never shows a cause or a context.

    1.9.0.6 (decisions/0037 C10). KAME raises its background-job stops inside ``except`` blocks, so Python chains the
    provider's own 503 as ``__context__`` and Hermes' classifier (``_from_cause_chain``) reads "overloaded" from it,
    blocking the whole provider for a minute for every background task. Reads of ``__cause__`` / ``__context__``
    answer ``None`` whatever the interpreter stored (``raise ... from None`` alone does not survive a raise made
    while another exception is being handled)."""

    @property
    def __cause__(self):                      # type: ignore[override]
        return None

    @__cause__.setter
    def __cause__(self, value):
        pass

    @property
    def __context__(self):                    # type: ignore[override]
        return None

    @__context__.setter
    def __context__(self, value):
        pass

    @property
    def __suppress_context__(self):           # type: ignore[override]
        return True

    @__suppress_context__.setter
    def __suppress_context__(self, value):
        pass


class KameAuxTimeout(_NoChain, TimeoutError):
    """A background job (a title, a summary...) used the budget KAME gives it and stops.

    1.8.2.9 (decisions/0032 A5). The shape is chosen for what the host does with it
    (``agent/auxiliary_client.py``, read on the real install): the TYPE NAME carries "Timeout", so
    ``_is_timeout_error`` is true; there is no ``status_code`` and the message holds none of the
    payment, rate-limit or auth words, so the host's credential rungs do not retry the call or
    rotate its own pool; title, compression and vision skip the same-provider retry and go to the
    task's fallback, then the user's own fallback list. KAME never picks that model. Never use
    ``KamePoolResting`` here: a 429 shape is retried and rotates the host's pool.
    """


class KameAuxStopped(_NoChain, RuntimeError):
    """A background job KAME stopped moments ago, asked again by a LATER lane of the host's own walk.

    1.8.4.2 (A1). :class:`KameAuxTimeout` makes the host move the job down the user's list once. Every
    further model of that walk asks KAME again; answering each with the same timeout-shaped error made the
    host hold the whole provider out of every background task for ten minutes
    (``auxiliary_health._CANDIDATE_QUARANTINE_TTL``). This one is a plain failure of that lane: no
    timeout, connection, DNS or SSL in its name, no ``status_code``, no ``response``, no ``body``, and
    a text with none of the host's words (``aux_budget.lane_message``).
    """


#: 1.8.4.2 (A1): ``(task, monotonic stamp, transport id)`` of the last background job KAME stopped in this context.
#: The host's walk runs in the context of the job that started it, so a second call of the same task
#: inside ``WALK_WINDOW_S`` is a lane of that walk.
_AUX_WALK: "contextvars.ContextVar[Optional[Tuple[str, float, int]]]" = contextvars.ContextVar(
    "kame_aux_walk", default=None)
WALK_WINDOW_S = 60.0
_WALK_TOKENS = itertools.count(1)


def _with_retry_hint(exc: BaseException, kind: str = "", quota_window: str = "") -> BaseException:
    """Append the hint that matches what the error actually is.

    Never creates a new exception — modifies ``args`` in place so the
    exception type, status_code and traceback are preserved.  Idempotent per
    family: a hint already present is not doubled, and a re-surfaced error
    never migrates families (the first, correct, hint wins).

    ``quota_window`` is the classifier's own verdict (``per_day``,
    ``per_month``, ``unknown``). A ``quota`` kind with a per-day window is
    the wall; a quota kind with an unknown window is only *assumed* transient
    when the classifier called the refusal per-minute — the reason the kind
    carries the window's name when it knows it.
    """
    try:
        msg = str(exc)
        if _RETRY_HINT_MARKER in msg or _QUOTA_HINT_MARKER in msg or _PERMANENT_HINT_MARKER in msg:
            return exc
        hint = ""
        if kind in _QUOTA_WALL_KINDS or quota_window in ("per_day", "per_month"):
            hint = _QUOTA_HINT
        elif kind in _TRANSIENT_KINDS:
            # "rate_limit" with a daily window was caught above; an unknown
            # empty kind is transient-shaped (a bare connection error from a
            # provider that said nothing) but stays silent rather than
            # confidently wrong.
            if kind == "":
                return exc
            hint = _RETRY_HINT
        elif kind in _PERMANENT_KINDS:
            hint = _PERMANENT_HINT
        else:
            return exc
        exc.args = (msg + hint,) + exc.args[1:]
    except Exception:
        pass
    return exc

#: A wait shorter than this is a hiccup and saying so would be noise. Longer
#: than this and silence becomes indistinguishable from a hang, which is the
#: real complaint behind "is it frozen?" — so the first notice goes out here.
#: Hermes' own give-up threshold, for the message only -- the real number lives
#: in ``HERMES_STREAM_STALE_GIVEUP`` and KAME never reads it to decide anything.
_HOST_BREAKER_THRESHOLD = 5

#: The kinds a same-answer pool is NOT allowed to promote to terminal. Every one
#: of them describes something that passes on its own: an outage ends, a
#: throttle expires, a quota rolls over, a socket that timed out once answers
#: the next time. Fifteen keys agreeing that the provider is down is fifteen
#: keys being right, not evidence about the request -- and promoting it would
#: throw away the single behaviour this plugin exists for.
#: The refusals that are about the *credential*, as opposed to about the
#: pairing of a credential with one model. Only these earn the "replace this
#: key" sentence; ``denied`` gets its own, because replacing the key is not
#: what fixes it.
_CREDENTIAL_REFUSALS = frozenset({"auth", "revoked"})

#: The provider's own word for *which* quota refused, put on the log line.
#: Only the period matters to a reader deciding whether a rest is sane: a
#: rolling window is seconds and a daily cap is hours, and Google's sentence
#: for the two is identical.
_WINDOW_TAG = {
    "per_minute": " {per-minute}",
    "per_day": " {PER-DAY}",
    "per_hour": " {per-hour}",
}


def _no_clock_fixes(body: Any, message: str) -> bool:
    """Whether a billing refusal names a missing entitlement, not an empty balance.

    Evidence only (R01): the structured code ``usage_not_included`` (the plan
    does not include this service) or the status ``FAILED_PRECONDITION`` (the
    free tier is not available where the account is). Both are read from the
    payload the provider sent, never from its name.
    """
    try:
        text = json.dumps(body, default=str) if isinstance(body, (dict, list)) else str(body or "")
    except Exception:
        text = str(body or "")
    text = (text + " " + str(message or "")).lower()
    return "usage_not_included" in text or "failed_precondition" in text


_NEVER_PROMOTED = frozenset(
    {"server", "timeout", "per_minute", "daily", "insufficient_quota", "auth",
     # 1.6.0.3, and it is the same defect the carousel's ladder had: this set
     # spoke only ``per_minute`` while ``classify.Verdict.reason`` says
     # ``rate_limit``. The carousel branch was taught both names in 1.4.0 and
     # this set was not, so for two years the commonest refusal there is could
     # walk straight past the exclusion that exists for it.
     #
     # What that cost is visible in the owner's 1.6.0.2 log: six times in
     # 46 minutes, every key in the pool answered ``rate_limit [429]``,
     # unanimity was read as proof that the *request* was at fault, and the
     # turn ended with a quota error on screen. The docstring below has always
     # claimed this cannot happen — "the case this plugin exists for, every
     # key spent, can never reach here" — and it was true only for a name the
     # classifier had stopped using.
     #
     # Unanimity is proof about the request only when the failure is one that
     # cannot pass on its own. A throttle passes on its own. That is what
     # waiting is for.
     "rate_limit",
     # 1.6.0.1. A pool where every key is a key the provider named dead is a
     # pool that needs new keys, not a request that is malformed. Promoting it
     # would end the turn with the wrong sentence on screen.
     "revoked",
     # Same round, same reasoning, and it is here to *preserve* behaviour
     # rather than change it: a denial used to arrive as ``auth`` and was
     # covered by the entry above. Now that it arrives under its own name it
     # needs its own entry, or a pool where no key may use one model would
     # end the turn instead of letting Hermes try another model.
     "denied"}
)

VIGIL_FIRST_S = 90.0

#: And then at this interval, so an hour-long wait produces a handful of lines
#: rather than sixty. Each one carries the current estimate, which moves as
#: keys recover, so a repeat is information rather than a reminder.
VIGIL_REPEAT_S = 600.0


# --- identities ---------------------------------------------------------

def _key_of(entry: Any) -> str:
    # Shared with ``pool_binding``, which fingerprints the same value on the
    # other side of the call to ask whether the bench is blaming the key that
    # actually went out. See ``core.multikey.key_on``.
    return multikey.key_on(entry)


#: 1.8.2.4. The request fields that carry prompt text, across the wires KAME
#: drives (chat ``messages``, Messages ``system``, Responses ``input``, Gemini
#: ``contents``, legacy ``prompt``).
_PROMPT_FIELDS = ("messages", "system", "input", "contents", "prompt")


def _prompt_size(request: Any) -> Tuple[int, int]:
    """About how many tokens the prompt takes of a model's window, and its weight with each picture whole (a request
    beside the reply uploads the pictures too): the core's ``prompt_size`` over every wire's prompt fields.

    1.8.2.3 passed ``len(request) // 4``. ``request`` is the kwargs *dict*,
    so that was the number of keyword arguments over four — zero or one for
    every call — and the hedging guard against doubling a huge prompt never
    fired. Until 1.9.1.6 a picture counted by its encoded size in both.
    """
    if not isinstance(request, dict):
        return 0, 0
    from .core import decide as _decide
    return _decide.prompt_size(*[request.get(name) for name in _PROMPT_FIELDS])


def _estimate_prompt_tokens(request: Any) -> int:
    """The tokens of ``_prompt_size``."""
    return _prompt_size(request)[0]


def counted_as(entry: Any, key: str) -> str:
    """The id this *key* is journalled under — never the row's, when they differ.

    One pool row can carry a comma-separated list, and ``candidates`` below
    maps every part of that list back to the same row. That is right for
    ``_apply_key``, which needs the row's base URL, and wrong for anything
    that counts: fourteen keys sharing one id are one credential as far as
    ``core.journal`` is concerned, and the journal is what feeds
    ``escalate.stretch`` — the only mechanism allowed to widen a bench on
    measured evidence.

    Two things broke on the owner's install because of it, both silently:

    * ``summarize`` groups blocks by ``(credential_id, model)`` and asks
      whether each one landed just after the *previous* block's deadline. With
      the fourteen merged into one series the previous block is a different
      key that refused a second earlier, its deadline is still a minute out,
      and the elapsed time is negative — so ``under_predictions`` could never
      reach the two it needs. Measured across 79 real blocks: zero.
    * ``_already_written`` drops a second row for the same ``(id, model)``
      inside ``ROTATION_DEDUPE_S``. Fourteen keys refusing about a second
      apart are, by that key, one refusal repeated — so most of them were
      never written down at all.

    The name is the one the split path already assigns
    (``core.multikey.child_id``), so a row written here lands in the same
    bucket as one written when the pool itself was split, and both sides of
    the journal finally speak about the same credential.
    """
    row = str(getattr(entry, "id", "") or "")
    if not row or not key:
        # No row means a key the pool does not know — a resolver
        # substitution, a fallback on ``agent.api_key``. ``record_block``
        # drops those, which is right: a statistic about a credential nobody
        # can name later teaches nothing.
        return row
    try:
        if multikey.key_on(entry) == key:
            # The row carries exactly this key. Its own id is already the
            # key's id, and inventing a second name for it would split one
            # credential's history in two.
            return row
        return multikey.child_id(row, key)
    except Exception:  # pragma: no cover - defensive
        return row


# --- watching the stream ----------------------------------------------------


class _Progress:
    """Tracks two different facts about one attempt, and never confuses them.

    The wrapper cannot count tokens — it does not own the stream any more than
    Agent Zero's v1.0.9 carousel does. It watches the callbacks instead, and
    every shim returns whatever the real callback returned, because Hermes uses
    those return values to control early stopping.

    * ``any`` — **the user has seen part of the answer.** This is the flag that
      forbids a plain retry, because a retry would print the same text twice.
      Only a delivery callback carrying a non-empty string can set it.
    * ``last_activity`` — **the stream is alive.** A reasoning token, a spinner
      frame, a tool name and a ``None`` sentinel all say yes, and not one of
      them is the answer.

    Until 1.6.0.3 both were the same ``touch()``, and the cost was measured on
    04/09/2026. Hermes fires ``on_first_delta`` on the first *reasoning* delta
    (``chat_completion_helpers.py:3937``) and on the first *tool name*
    (``:4039``), and routes its own spinner through ``thinking_callback``
    (``conversation_loop.py:2483``). On a thinking model — Gemini 3.8-flash —
    every turn opens with reasoning, so ``any`` was true before a single
    character of the answer existed. A 503 arriving there was read as a cut
    mid-answer, could not be stitched (there was nothing to continue from), and
    was handed back to Hermes as a failed turn. The host's own log for both of
    those turns says *"Streaming failed before delivery"*: it had delivered
    nothing at all.
    """

    __slots__ = (
        "any", "last_activity", "completed", "first_sign_at", "first_text_at", "usage",
    )

    def __init__(self) -> None:
        self.any = False
        self.last_activity = time.monotonic()
        self.completed = False
        #: When anything at all came back, and when the *answer* started —
        #: read only by ``timings``, which decides nothing. Kept apart for the
        #: same reason ``any`` and ``last_activity`` are: on a thinking model
        #: the first sign of life arrives long before the first character the
        #: user can read, and reporting one as the other would make every
        #: reasoning model look instant.
        self.first_sign_at: Optional[float] = None
        self.first_text_at: Optional[float] = None
        #: 1.9.1.1 K4: what the provider said the request was (prompt, cached, thought and output tokens, finish
        #: reason), for the calls.jsonl row only (``timings.usage_fields``). Never text, never a key.
        self.usage: Dict[str, Any] = {}

    def meter(self, payload: Any) -> None:
        """Note the usage and finish reason a chunk or a whole answer carries (K4). Never raises."""
        try:
            self.usage.update(timings.usage_fields(payload))
        except Exception:  # noqa: BLE001
            pass

    def touch(self) -> None:
        """Part of the answer reached the user. A retry would now duplicate it."""
        self.any = True
        self.last_activity = time.monotonic()
        if self.first_text_at is None:
            self.first_text_at = self.last_activity
        if self.first_sign_at is None:
            self.first_sign_at = self.last_activity

    def stir(self) -> None:
        """The stream is alive, and none of the answer has been shown yet."""
        self.last_activity = time.monotonic()
        if self.first_sign_at is None:
            self.first_sign_at = self.last_activity


#: Hermes Desktop does not show every wait notice it receives. The renderer
#: runs each ``thinking.delta`` through ``providerWaitText``
#: (``apps/desktop/src/store/provider-wait.ts``), which keeps the text only if
#: it matches
#:
#:     /^(?:⏳|⚠|↻)\s*(?:waiting on|no (?:output|response)|model returned)/i
#:
#: and — this is the part that cost v1.0.9 its status line — sets the row to
#: the empty string for anything else. So a line that does not match is not
#: merely ignored: it *erases* whatever the core had put there, and the user is
#: left with the bare elapsed-seconds timer that started this whole complaint.
#: The core's own notice (``agent/chat_completion_helpers.py:1631``) reads
#: ``⏳ waiting on <model> — <n>s with no response yet (…)``. KAME says its
#: piece in the same shape, for the same row, so the two can take turns without
#: one blanking the other.
STATUS_SYMBOLS = ("⏳", "⚠", "↻")
STATUS_OPENERS = ("waiting on", "no output", "no response", "model returned")

#: A structured code or type that names a moderation refusal (1.8.1.4). Field
#: values only -- prose such as "blocked by" also names ordinary key denials.
_CONTENT_POLICY_FIELD = re.compile(r"content[\s_-]*(?:policy|filter)", re.I)


def _names_the_request(structured: Any) -> bool:
    """A structured field that certainly names the REQUEST as the fault (the catalog's TERMINAL rows)."""
    from .core import catalog
    reading = catalog.look_up(*structured)
    return reading is not None and reading.family == catalog.TERMINAL and bool(getattr(reading, "certain", False))


_STATUS_GATE = re.compile(
    r"^(?:⏳|⚠|↻)\s*(?:waiting on|no (?:output|response)|model returned)",
    re.IGNORECASE,
)


def passes_desktop_status_gate(text: str) -> bool:
    """Would Hermes Desktop show this line, or silently blank the row?

    A copy of the host's own test rather than a paraphrase of it, so the
    tripwire in ``tools/host_assumptions.py`` can check the two against each
    other and say so the day the host's regex moves.
    """
    return bool(_STATUS_GATE.match(text or ""))


def model_label(identity: str) -> str:
    """``google:gemini-2.5-pro`` reads as ``gemini-2.5-pro`` on the status row.

    The provider is already visible in Hermes' own chrome, and the row is one
    line shared with an elapsed timer; the model is the half that tells the
    user which wait this is.
    """
    if not identity:
        return "the provider"
    return identity.split(":", 1)[1] if ":" in identity else identity


_POOL_SUFFIX = re.compile(r":(global|[a-z]+(?:-[a-z]+)*\d+(?:-[a-z])?)$")


def _bare_label(identity: str) -> str:
    """:func:`model_label` without the pool suffix (``:global``, a region): what a person reads in a notice.

    1.9.0.6 (decisions/0037 C4). Never raises."""
    try:
        label = model_label(identity)
        return _POOL_SUFFIX.sub("", label) or label
    except Exception:  # pragma: no cover - a label must never cost a reply
        return str(identity or "the provider")


def _inflight_start(call: Any) -> None:
    """1.8.2.6: register a running call for the panel's "still waiting" line."""
    try:
        from .core.events import INFLIGHT as _inflight
        _inflight.start(call)
    except Exception:
        pass
    try:
        if getattr(call, "channel", "main") == "main":
            from . import state

            state.note_reply_start()         # 1.9.0.6 (decisions/0037 C21): the running time counts from here
    except Exception:  # pragma: no cover - a readout must never cost a reply
        pass


def _inflight_end(call: Any) -> None:
    try:
        from .core.events import INFLIGHT as _inflight
        _inflight.end(call)
    except Exception:
        pass
    try:
        if getattr(call, "channel", "main") == "main":
            from . import state

            # 1.9.0.6 (decisions/0037 C11, C21): this chat's reply is over - cleared at once when it answered, the
            # end line (for ten seconds) when it ended without an answer
            state.note_reply_end(str(getattr(call, "_kame_end_reason", "") or ""))
    except Exception:  # pragma: no cover - a readout must never cost a reply
        pass


def _end_reason(call: Any, error: Optional[BaseException]) -> str:
    """1.9.0.6 (decisions/0037 C21): a short, key-free reason a reply ended without an answer. Never raises.

    ``""`` for a hand-over: the reply is NOT over - Hermes asks the next model of the list at once and that call's
    live line takes over; "✕ no answer" there would be false (review, 2026-11-23)."""
    try:
        try:
            stopped = bool(call.cancelled())
        except Exception:
            stopped = False
        if stopped or error is None or isinstance(error, (InterruptedError, GeneratorExit)):
            return "stopped"
        if isinstance(error, KamePoolResting):
            return ""
        if isinstance(error, KameAuxStopped) or "max_total_wait_seconds" in str(error):
            return "stopped waiting"
        if isinstance(error, TimeoutError):
            return "it timed out"
        code = getattr(error, "status_code", None)
        if isinstance(code, int):
            return "the provider failed" if code >= 500 else "the provider refused it"
        return "an error"
    except Exception:  # pragma: no cover
        return "an error"


def _emit(call: Any, kind: str, **fields: Any) -> Dict[str, Any]:
    """Record one event in the buffer this call belongs to.

    1.8.2.3: a call knows its channel (``_FacadeCall.channel`` — "main"
    for the chat model, "secondary" for auxiliary work), and the panel
    shows the two in separate tabs so a burst of title/vision traffic
    never buries the conversation's own rotations. Falls back to Main
    whenever the channel is absent, which is any caller that does not
    future path that forgets — a missed split degrades, it never throws.
    """
    if kind == "quarantine" and getattr(call, "_kame_asked_again", False):
        return {}       # 1.9.1.5: a key already shown as used up was asked once more and still is (``Walk.refused``)
    if fields.get("reason"):        # 1.9.1.9: a sentence for a person names the model, not KAME's pool of it
        fields["reason"] = str(fields["reason"]).replace(":global", "")
    chat_line.note(call, kind, str(fields.get("reason") or ""), fields)  # 1.9.0.5 (C2): never raises, never blocks
    try:
        from .core.events import INFLIGHT as _inflight
        _inflight.note(call, kind, str(fields.get("reason") or ""),
                       identity=str(fields.get("identity") or ""), fingerprint=str(fields.get("key") or ""))
    except Exception:
        pass
    try:
        if getattr(call, "channel", "main") == "secondary":
            from .core.events import SECONDARY_EVENTS as _secondary
            # 1.8.2.6: the row carries its task, so the Background tab can
            # name the job and filter by it (1.8.2.3 built the column, but
            # nothing ever wrote it).
            return _secondary.add(kind, task=str(getattr(call, "task", "") or ""), **fields)
    except Exception:
        pass
    return EVENTS.add(kind, **fields)


def _publish(binding: Any, activity: Optional[Dict[str, Any]] = None) -> None:
    """Mirror the live state into the file the Desktop chip reads.

    Separate from ``_Spinner.update`` on purpose. The spinner belongs to a
    turn: it needs an ``agent`` to write through, it is throttled for a
    websocket, and it disappears the moment the turn ends. The chip is app
    chrome — it is on screen when no turn exists at all, which is exactly the
    moment the user asked to be able to tell "still working" from "frozen".

    Never raises: a status readout that can end a chat turn is not a status
    readout, it is a bug with a nice icon.
    """
    try:
        from . import state

        # 1.8.2.9 (decisions/0031, step 0): a note for the heartbeat thread, not a snapshot
        # built and written on this thread while a model is being waited for.
        state.request_publish(binding, activity=activity)
    except Exception:  # pragma: no cover - a readout must not be able to throw
        logger.debug("kame: could not publish the desktop snapshot", exc_info=True)


def _show(binding: Any, call: Any, activity: Optional[Dict[str, Any]]) -> None:
    """``_publish`` for ``call``. 1.9.1.6: a background job leaves the line of the reply it runs beside alone. Hermes names
    a new chat while its first reply is awaited, and the end of that job cleared the line: the page said "Ready"."""
    if getattr(call, "channel", "main") == "secondary":
        from . import state

        if state.reply_on_its_way():
            return
        activity = dict(activity, background=True) if activity else None
    _publish(binding, activity)


def status_line(
    healthy: int,
    total: int,
    tail: str = "",
    *,
    subject: str = "the provider",
    symbol: str = "⏳",
    opener: str = "waiting on",
) -> str:
    """The one sentence KAME says about itself, in one place.

    Shaped to pass :func:`passes_desktop_status_gate` — see the note above the
    gate for what happens to a line that does not. Within that constraint it
    keeps what Agent Zero's spinner says, ``API Rotation`` and ``X/Y keys ready``, because
    two ports of one plugin that describe themselves differently are two
    plugins to the person reading the screen.

    1.9.0.3 (C4): the words were ``KAME`` and ``keys healthy``; the screen names the product "API Rotation"
    and says "ready", the word the panel already uses. Agent Zero's spinner takes the same words in its own
    release (parity ledger).
    """
    head = f"{symbol} {opener} {subject}".rstrip()
    line = f"{head} — API Rotation {healthy}/{total} keys ready"
    return f"{line}, {tail}" if tail else line


#: 1.9.0.3 (C2): while a main-channel reply has no first word on any leg, the status row is redrawn this often.
#: Hermes Desktop erases the provider-wait row on every delta it receives, and `_Spinner` will not repeat the same
#: text inside `_REFRESH_S`, so the line KAME drew once at the start of an attempt was often gone (a reply silent
#: for 85-218 s showed only Hermes' own clock). The text changes every time (it carries the seconds).
_SILENT_LINE_EVERY_S = 5.0
#: 1.9.0.3 (C10): a background request of the same task on another model this soon after an unanswered one is
#: Hermes' auxiliary fallback hop (its own timeout is 30 s), which "Never" does not send.
_AUX_HOP_WINDOW_S = 120.0
#: 1.9.0.7 (H10): an important background job may use a model of the chat's own quota buckets only while that
#: bucket has at least this share of its learned day left (or nothing is known of it).
AUX_CHAT_SPARE = 0.5
#: 1.9.0.7 (H11): the core's wait reasons that mean "nothing of the list can be asked now".
_BLOCKED_WHYS = frozenset({"lock", "busy", "day", "rests", "blocked"})


def silent_wait_line(healthy: int, total: int, subject: str, seconds: float, extras: Sequence[str] = ()) -> str:
    """1.9.0.3 (C2): the row while the model has said nothing yet - shaped to pass the Desktop's gate.

    ``extras`` are the other things asked for this reply and still running ("a backup key is asking too",
    "<model> is asking too"); ``seconds`` count from the reply's first attempt."""
    tail = f"no first word yet ({max(0, int(seconds))}s)" + "".join(f"; {extra}" for extra in extras)
    return status_line(healthy, total, tail, subject=subject)


def recovery_clock(eta: Optional[float]) -> str:
    """``01:23 (around 14:32:07)`` — the wait, and when it ends by the wall clock.

    Ported from Agent Zero, which learned it the same way: a duration answers
    "how long" and a clock time answers "can I go and do something else", and
    during a daily quota the second question is the one being asked.
    """
    if eta is None:
        return "unknown"
    label = format_duration(eta)
    if eta < 60.0:
        return label
    return f"{label} (around {time.strftime('%H:%M:%S', time.localtime(time.time() + eta))})"


_NOTIFY: Any = None


def _turn_status(kind: str, message: str) -> bool:
    """Hand ``message`` to the status rail of the turn this call belongs to.

    Hermes' ``agent.status_output.notify_turn_status`` (upstream #133474): the
    seam that lets a provider-supplied client say what it is doing, on the same
    surfaces 1.8.1.8 reached through ``agent._emit_status`` and
    ``agent._emit_wait_notice``. ``kind="activity"`` is the transient spinner
    line, ``"lifecycle"`` a status line. ``False`` on a Hermes without the seam
    or outside a turn; never raises.
    """
    global _NOTIFY
    if not _NOTIFY:
        # Looked up again while absent (1.8.2.0): the seam can appear after
        # KAME loads — the optional hermes-kame-bridge installs it at its own
        # registration — and an attribute read on an imported module is cheap.
        try:
            import agent.status_output as status_output

            _NOTIFY = getattr(status_output, "notify_turn_status", None) or False
        except Exception:
            _NOTIFY = False
    if not _NOTIFY:
        return False
    try:
        return bool(_NOTIFY(message, kind=kind))
    except Exception:  # pragma: no cover - documented never to raise
        logger.debug("kame: could not hand a line to the status rail", exc_info=True)
        return False


def status_rail_available() -> bool:
    """Whether this Hermes offers ``notify_turn_status`` (the spinner line is Hermes')."""
    _turn_status("lifecycle", "")  # resolves the import once; an empty line is never shown
    return bool(_NOTIFY)


class _Spinner:
    """Live status on the spinner line, throttled exactly as 1.8.1.8's.

    1.8.1.8 wrote this line through ``agent._emit_wait_notice``; a client has
    no agent, so it goes through :func:`_turn_status` with ``kind="activity"``,
    which the host routes to that same ``_emit_wait_notice``. The line is a
    transient ``thinking.delta``: it never becomes a message, so it cannot
    disturb message ordinals (rewind, edit, resend).

    The guards are 1.8.1.8's, unchanged:

    * **Diff** — the same text twice in a row is not re-sent, except after
      :attr:`_REFRESH_S`, because Hermes writes its own activity into the same
      spinner and a strict diff gate would never put KAME's line back.
    * **Interval** — at least ``interval`` seconds between updates, chosen by
      :meth:`cadence_for` from the countdown being drawn; a *changed* line only
      waits :attr:`_CHANGED_FLOOR_S`, so a finished countdown never stays on
      screen after a new wait began.

    Kept per conversation: the key is the client making the call (one per
    agent), so one chat's throttle cannot swallow another chat's line.
    """

    _DEFAULT_INTERVAL_S = 10.0
    _REFRESH_S = 30.0
    _MAX_TRACKED = 64
    _CHANGED_FLOOR_S = 1.0

    _lock = threading.Lock()
    _state: "OrderedDict[str, tuple]" = OrderedDict()

    @staticmethod
    def cadence_for(eta: Optional[float]) -> float:
        """How often a countdown showing ``eta`` deserves to be redrawn."""
        if eta is None:
            return _Spinner._DEFAULT_INTERVAL_S
        if eta <= 10.0:
            return 1.0
        if eta <= 60.0:
            return 5.0
        return 30.0

    @classmethod
    def reset(cls, owner: Optional[str] = None) -> None:
        """Forget what ``owner`` was last shown; everything, when it is not known here.

        A session reset names a session, and the throttle is normally kept per
        client: a name it does not hold clears every line, which costs at most
        one extra redraw elsewhere and never holds a line back.
        """
        with cls._lock:
            if owner is not None and str(owner) in cls._state:
                cls._state.pop(str(owner), None)
            else:
                cls._state.clear()

    @classmethod
    def update(cls, owner: str, text: str, *, interval: Optional[float] = None, force: bool = False) -> None:
        """1.9.0.3 (C1): ``force`` skips the same-text dedupe and the changed-text floor (the live-status switch
        is still respected and the state is still recorded). Used once: the refused-request line, which must not
        be swallowed because it came back less than a second after the attempt line."""
        chat_line.note_status(owner, text)  # 1.9.0.5 (C2): the chat line says the same words; never raises
        if settings.is_on(settings.LIVE_STATUS_DISABLED):
            return
        every = cls._DEFAULT_INTERVAL_S if interval is None else interval
        now = time.monotonic()
        key = str(owner)
        with cls._lock:
            last_say, last_text = cls._state.get(key, (0.0, ""))
            if not force:
                if text == last_text and now - last_say < cls._REFRESH_S:
                    return
                gate = cls._CHANGED_FLOOR_S if text != last_text else every
                if now - last_say < gate:
                    return
            cls._state[key] = (now, text)
            cls._state.move_to_end(key)
            while len(cls._state) > cls._MAX_TRACKED:
                cls._state.popitem(last=False)
        # Outside the lock: the host's callback is foreign code.
        _turn_status("activity", text)


class _Vigil:
    """Tells the user a long wait is a wait, not a freeze.

    Agent Zero's carousel waits without a ceiling and without a word; ADR 0002
    records the consequence honestly — *"the user typically restarts A0 in that
    scenario"*. Restarting is not a decision the user made, it is one the
    silence made for them. A pool that hits its daily cap at 14:00 does not
    recover until the daily quota rolls over, and hours of a spinner is
    indistinguishable from a hang no matter how correct the waiting is.

    So the wait stays unbounded and stops being silent. 1.8.1.8 spoke through
    ``agent._emit_status``; a client has no agent to speak through, so the
    notice goes through :func:`_turn_status` (``kind="lifecycle"``), which the
    host routes to that same status rail. On a Hermes without that seam it
    goes to the log, and the wait itself is on the Desktop chip through
    ``_publish`` for as long as it lasts.
    """

    __slots__ = ("label", "started", "_next", "notices")

    def __init__(self, label: str) -> None:
        self.label = label
        self.started = time.monotonic()
        self._next = VIGIL_FIRST_S
        self.notices = 0

    @property
    def waited(self) -> float:
        return time.monotonic() - self.started

    def maybe_speak(self, healthy: int, total: int, eta: Optional[float]) -> None:
        """Emit a notice if this wait has now been going on long enough."""
        waited = self.waited
        if waited < self._next:
            return
        self._next = waited + VIGIL_REPEAT_S
        self.notices += 1
        if eta is None:
            when = "waiting for the next opening"
        else:
            when = f"next key in {format_duration(eta)}"
        resting = max(total - healthy, 0)
        self._emit(
            f"API Rotation: {self.label} — {resting} of {total} key(s) resting, {when}. "   # 1.9.0.3 (C4)
            f"Waiting {format_duration(waited)} so far; no requests are being "
            f"sent. Press stop to cancel."
        )

    def done(self) -> None:
        """Close the loop, but only if the user was told it was open."""
        if not self.notices:
            return
        self._emit(
            f"API Rotation: {self.label} — back up after {format_duration(self.waited)}."   # 1.9.0.3 (C4)
        )

    def _emit(self, message: str) -> None:
        if not _turn_status("lifecycle", message):
            logger.info("kame: %s", message)


# 1.8.2.8: what Hermes is told about the primary's return after a hand-over,
# so its fallback lasts one reply (the next reply restores the primary).
_HANDOVER_HOST_BACK_S = 2.0
#: 1.8.3.0 (decisions/0033 D1): after KAME hands a reply to Hermes, a call that arrives on one of the
#: entries it was handed to, within this long, is the same reply walking down the list. Hermes
#: rebuilds the message at once; a minute and a half covers its retries.
#: 1.8.3.1 (decisions/0034 D1): the permit carries the reply's ORIGIN, so the walk goes on down the
#: ladder of the model the reply started on, whichever model that was.
_WALK_PERMIT_S = 90.0


def _session_id() -> str:
    """1.9.0.7 (H8b): the conversation this call belongs to (``state.session_id``, Hermes' public reader)."""
    from .state import session_id

    return session_id()


def _pkey(entry: str) -> Any:
    """The key of a walk permit (1.9.0.6, decisions/0037 C15): ``(conversation, entry)`` for a conversation KAME can
    name, the plain ``entry`` otherwise. A permit written for one chat never changes another chat's origin."""
    conv = _session_id()
    return (conv, entry) if conv else entry


def _permit_origin(position: str, *tables: Dict[Any, Tuple[float, str]]) -> Optional[str]:
    """The origin of the live walk permit that covers ``position``, or ``None``. The first table wins.

    1.9.0.6 (C15): only this conversation's permits and the shared ones (key ``""``) count."""
    from .core.fallback_chain import _same

    now = time.time()
    mine = _session_id()
    for table in tables:
        for key, (until, origin) in list(table.items()):
            owner, entry = (key if isinstance(key, tuple) else ("", key))
            if owner and owner != mine:
                continue
            if until > now and _same(position, entry):
                return origin
    return None


def _stood_in_for(call: Any, identity: str, by: Any) -> str:
    """", for X" in an answer's event. 1.9.1.9: X is the account the chat is on, as the reply's own row says, before the
    model Hermes asked in its place; else the model asked, when another one answered (``by``)."""
    account = chats.CHATS.handed_from(self_view._chat())[0] if getattr(call, "channel", "main") == "main" else ""
    home = account or (getattr(call, "identity", identity) if by else "")
    return f", for {model_label(home)}" if home else ""


def _turn_origin(call: Any, position: str) -> str:
    """1.9.1.9: where the chat's turn began, by what Hermes said of it: on the account that refused it (Hermes then goes to
    its list, and the settings' main is the first fallback, owner point 421), or on this very model, picked by hand while the
    permit of an older message was still alive. ``""``: Hermes said nothing of it, or the call is a background job."""
    if getattr(call, "channel", "main") != "main":
        return ""
    from .core.fallback_chain import _same

    chat = _session_id()
    began, left = chats.CHATS.began_on(chat), chats.CHATS.handed_from(chat)[0]
    if left and chats.CHATS.again(chat):        # from the second message on, the button and the menu show the model Hermes asks
        return position
    return left or (position if began and _same(position, began) else "")


def _is_main_model(identity: str) -> bool:
    """Is ``identity`` the profile's main model (``model.default``)? (1.8.3.1, review R1/R2)"""
    try:
        from .core import fallback_chain

        main = fallback_chain.primary_identity()
        return bool(main) and fallback_chain._same(str(identity or "").strip().lower(), main)
    except Exception:
        return False


#: 1.8.3.1 (review R8): Hermes retries a failed reply up to ``agent.api_max_retries`` times, each a new call;
#: failures of the same conversation on the same model within this long are one failed reply, one row.
_FAILED_ROW_WINDOW_S = 90.0


#: 1.8.3.1 (D3): a reply that waited at least this long for a key says so in the popover's Last replies.
_REPLY_WAITED_NOTE_S = 5.0


def _short_why(why: str) -> str:
    """``busy`` / ``slow`` / ``resting`` / ``""``: the one word the Last replies sentence puts in brackets."""
    text = str(why or "").lower()
    if "slow" in text:
        return "slow"
    if "busy" in text:
        return "busy"
    if "resting" in text:
        return "resting"
    return ""


#: 1.8.2.8 (D11): "Automatic" slow-model watch, ``(floor, ceiling, cold)`` in
#: seconds, per class (plain, thinking).
_SLOW_S = {False: (20.0, 45.0, 30.0), True: (25.0, 60.0, 45.0)}
#: 1.8.2.8 (D12): when the next model of the list joins a silent reply.
_CROSS_MIN_S = 8.0
_CROSS_COLD_S = 12.0
_CROSS_STEP_S = 6.0
#: 1.9.0.4 (R3): the earliest a raced model joins on ITS OWN usual first word in Balanced (Faster: 1 s).
_CROSS_FAST_MIN_S = 2.0

#: How long a busy provider is left alone after a switch: 30 s, doubling while
#: the storm repeats, at most 5 minutes; an answer on it ends it at once.
_BUSY_FIRST_S = 30.0
_BUSY_MAX_S = 300.0
# 1.8.2.8 (D11, owner's live test): a SLOW model stays slow for minutes, and every
# re-check costs the user its whole slow bound (26 s live) - so its window is
# longer: 2 minutes, doubling while it stays slow, at most 10.
_SLOW_FIRST_S = 120.0
_SLOW_MAX_S = 600.0
#: "Automatic" model switch: about three times the model's usual first word,
#: within these bounds; the cold number before anything is learned.
_AUTO_SWITCH_MIN_S = 6.0
_AUTO_SWITCH_MAX_S = 20.0
_AUTO_SWITCH_COLD_S = 10.0
#: 1.8.2.9 (decisions/0030): when the model in use is busy and nothing after Hermes' position
#: is free, the call circles back through the user's list. It is the half-open interval of a
#: circuit breaker: a model KAME knows busy, or one the call just left, is looked at again at
#: most this often by a circle. Between circles the model in use still rotates its own keys
#: (D2, unchanged), so this bounds the circle, not the request rate on that model.
_PROBE_EVERY_S = 20.0
#: 1.8.4.2 (S1e): a start-probe leg that lost the race is heard to its first chunk, its end, its error or
#: this long, then cut; ``_PROBE_JUDGE_STEP_S`` is how often its judge looks.
_PROBE_JUDGE_S = 30.0
_PROBE_JUDGE_STEP_S = 0.2
#: Columns of the cost readout (``KameTransport._speed``): replies, then the extra requests by kind.
_SPEED_REPLIES, _SPEED_BACKUP, _SPEED_RACE, _SPEED_BURST, _SPEED_CIRCLE = 0, 1, 2, 3, 4
#: 1.8.4.3 (H2): the extra request of a rescue leg (a reply that went quiet mid-thought, asked again).
_SPEED_RESCUE = 5
#: 1.8.4.3 (L7): how many of those rescue legs answered first. Not an extra request: it is the readout of
#: how many were worth asking, so it is not part of ``extra_pct``.
_SPEED_RESCUE_WON = 6
_SPEED_COLUMNS = 7
#: 1.8.2.9 (decisions/0031 J3): the refusals that say a model's quota is spent or near it, and so
#: step the bounded Faster back to Balanced on that model. A 503 / timeout is not one of them.
_HEDGE_QUOTA_KINDS = frozenset({"per_minute", "rate_limit", "daily", "insufficient_quota"})


def _short_secs(seconds: float) -> str:
    """``0.8 s``, ``4.2 s``, ``1 min 05 s`` for the reply notice."""
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, rest = divmod(int(round(seconds)), 60)
    return f"{minutes} min {rest:02d} s"


_NOTICE: Any = None


def _turn_notice(message: str) -> bool:
    """A short on-screen notice for this turn (the bridge's ``notify_turn_notice``).

    Desktop / TUI only - the bridge says no where a notice would become a chat
    message. ``False`` without the bridge; never raises.
    """
    global _NOTICE
    if not _NOTICE:
        try:
            import agent.status_output as status_output

            _NOTICE = getattr(status_output, "notify_turn_notice", None) or False
        except Exception:
            _NOTICE = False
    if not _NOTICE:
        return False
    try:
        return bool(_NOTICE(message))
    except Exception:  # pragma: no cover - documented never to raise
        return False


def _result_is_empty(result: Any) -> bool:
    """Whether the host's answer carried no content at all.

    A squeezed free-tier key returns 200 and nothing rather than refusing. The
    first such answer from a key is treated as a provider hiccup and costs the
    key nothing; the rule for the second one lives in the carousel loop.
    """
    if result is None:
        return True
    try:
        choices = getattr(result, "choices", None)
        if choices:
            message = getattr(choices[0], "message", None)
            content = getattr(message, "content", None) if message is not None else None
            tool_calls = getattr(message, "tool_calls", None) if message is not None else None
            if tool_calls:
                return False
            return not str(content or "").strip()
        content = getattr(result, "content", None)
        if isinstance(content, str):
            return not content.strip()
        if isinstance(content, list):
            return not any(
                str(getattr(part, "text", "") or "").strip() for part in content
            )
    except Exception:
        return False
    return False


# --- continuing an answer that was cut in half ------------------------------

#: The id Hermes stamps on the response it builds when a stream ends without a
#: ``finish_reason`` after delivering something (``hermes_constants.py``). It
#: is a *return value*, not an exception, which is why every version before
#: 1.1.1 saw a mid-stream drop as a successful call: the ``except`` branch this
#: module watches was never entered.
PARTIAL_STUB_ID = "partial-stream-stub"

#: How long the key that dropped rests before it is eligible again. Short,
#: because a dropped stream is weak evidence — one bad connection, not a spent
#: quota — and long enough that the very next attempt goes to a different key,
#: which is the entire point of resting it.
DROP_REST_S = 30.0

#: The same rest, for a pool with barely anything in it.
#:
#: 1.1.3 exempted a pool of **one** key, on the reasoning that a rest whose
#: only job is to route the next request elsewhere buys nothing when there is
#: nowhere else. That reasoning does not stop at one. On a pool of two, the
#: full rest takes **half the pool** out for half a minute over a dropped
#: connection, and the owner's NVIDIA pool is exactly two:
#:
#:     kame: nvidia:moonshotai/kimi-k3 key:b65dd9 cut the answer after 568
#:           character(s) — resting it 30s and continuing on another key (1/10)
#:
#: The answer itself was fine — it continued on the other key and was
#: delivered whole. What is not fine is the half-minute afterwards, in which
#: one refusal on the surviving key leaves the pool with nothing usable and
#: the carousel waits. A dropped stream is the weakest evidence this module
#: acts on; it should not be able to do that.
#:
#: Five seconds is chosen against the sentence above: the rest exists so that
#: *the very next attempt* picks a different key, and the next attempt is
#: immediate. Five is already an eternity at that scale and still enough that
#: a genuinely flapping connection is not re-selected in a tight loop. Pools
#: of three or more keep the full thirty, because there the cost is a third of
#: the capacity rather than a half, and the extra caution is affordable.
DROP_REST_SMALL_POOL_S = 5.0

#: Below this many healthy keys, a dropped stream gets the short rest above.
#: Two, not three: at three the pool can lose one and still rotate.
DROP_SMALL_POOL_BELOW = 3


def _rest_unless_it_is_the_only_one(
    engine: Any,
    identity: str,
    keys: Sequence[str],
    key: str,
    seconds: float,
    kind: str,
) -> float:
    """Rest a key only while there is another key to send the next request to.

    KAME's cooldowns come in two kinds and 1.1.3 is the version that stopped
    treating them alike. Some are the provider's own words — a ``Retry-After``,
    a daily quota, an auth refusal — and those bind whatever else is in the
    pool: sending again immediately would only collect the same refusal. The
    others exist for exactly one reason, which is to make the *next* selection
    pick a different key.

    A cooldown of the second kind is meaningless when this is the only key that
    is well. There is nowhere to route to, and the carousel's answer to a pool
    with nothing usable in it is to wait for one — so a single-key pool sat out
    :data:`DROP_REST_S` seconds before continuing an answer it could have
    continued at once. That is a rest that buys nothing and costs half a
    minute, on the install least able to afford it.

    The failure is still recorded either way: ``failures``, ``last_sick_at``
    and ``kind`` are written on both paths, so the key's history is the same
    and only the sentence is dropped. Returns the cooldown actually applied,
    which is ``0.0`` when this was the last key standing.

    **1.6.0.2 extends the same reasoning one step.** The exemption was written
    for a pool of one, and the argument it rests on — a rest that only exists
    to route the next request elsewhere should not cost more than that — does
    not stop at one. On a pool of two, thirty seconds is half the capacity
    withdrawn over a dropped connection, and one refusal on the survivor then
    leaves the carousel with nothing to pick. So a small pool gets
    :data:`DROP_REST_SMALL_POOL_S` instead: still long enough that the next
    attempt goes elsewhere, which the docstring above says is the entire
    point, and short enough that the pool is whole again before the next turn.
    A pool of three or more is unchanged.

    Only cooldowns of the *second* kind reach this function at all — a
    ``Retry-After`` or a daily quota is applied directly, because those bind
    whatever else is in the pool.
    """
    healthy = engine.healthy_count(identity, keys)
    if healthy <= 1:
        engine.mark(identity, key, False, 0.0, kind)
        return 0.0
    if healthy < DROP_SMALL_POOL_BELOW:
        seconds = min(seconds, DROP_REST_SMALL_POOL_S)
    return engine.mark(identity, key, False, seconds, kind)


def _partial_text(result: Any) -> Optional[str]:
    """The text a mid-stream drop delivered, or ``None`` if this is not one.

    ``None`` for anything that can not be honestly continued: a normal
    response, and — the case worth naming — a drop that happened while a tool
    call's arguments were still being written. Hermes tags that one with
    ``_dropped_tool_names``, and half-written JSON arguments are not something
    a second model call can be asked to finish.
    """
    if getattr(result, "id", "") != PARTIAL_STUB_ID:
        return None
    if getattr(result, "_dropped_tool_names", None):
        return None
    try:
        choices = getattr(result, "choices", None) or []
        message = getattr(choices[0], "message", None) if choices else None
        if message is None or getattr(message, "tool_calls", None):
            return None
        return str(getattr(message, "content", "") or "")
    except Exception:  # pragma: no cover — a response shape nobody has seen
        return None


def _with_content(result: Any, text: str) -> Any:
    """The same response, carrying the whole answer instead of half of it.

    Written in place when the object allows it, which it does for the
    ``SimpleNamespace`` Hermes builds for streaming responses. A provider SDK
    model that refuses the assignment is rebuilt into the shape the rest of the
    loop reads, rather than returned with the wrong text in it.
    """
    try:
        choices = getattr(result, "choices", None) or []
        message = getattr(choices[0], "message", None) if choices else None
        if message is None:
            return result
        try:
            message.content = text
            return result
        except Exception:
            from types import SimpleNamespace

            rebuilt_message = SimpleNamespace(
                role=getattr(message, "role", "assistant"),
                content=text,
                tool_calls=getattr(message, "tool_calls", None),
                reasoning_content=getattr(message, "reasoning_content", None),
            )
            rebuilt_choice = SimpleNamespace(
                index=getattr(choices[0], "index", 0),
                message=rebuilt_message,
                finish_reason=getattr(choices[0], "finish_reason", "stop"),
            )
            return SimpleNamespace(
                id=getattr(result, "id", ""),
                model=getattr(result, "model", ""),
                choices=[rebuilt_choice],
                usage=getattr(result, "usage", None),
            )
    except Exception:  # pragma: no cover — a response shape nobody has seen
        return result


class _ReplayStitcher:
    """An ORIGINAL-request tool replay can repeat even a tiny exact preamble.

    General continuation overlap stays conservative. Only an exact prefix of
    the known displayed preamble is removed here; changed text falls through
    to the existing stitcher without guessed edits.
    """
    def __init__(self, seen: str) -> None:
        self._seen = seen
        self._buffer = ""
        self._resolved = False
        self._delegate = stitch.Stitcher(seen)

    def feed(self, text: str) -> str:
        if self._resolved:
            return self._delegate.feed(text)
        self._buffer += text
        if self._seen.startswith(self._buffer):
            return ""
        buffered, self._buffer = self._buffer, ""
        self._resolved = True
        if buffered.startswith(self._seen):
            self._delegate = stitch.Stitcher("")
            return buffered[len(self._seen):]
        return self._delegate.feed(buffered)

    def flush(self, *, cut: bool = False) -> str:
        if not self._resolved:
            buffered, self._buffer = self._buffer, ""
            self._resolved = True
            if self._seen.startswith(buffered):
                return ""
            return self._delegate.feed(buffered) + self._delegate.flush(cut=cut)
        return self._delegate.flush(cut=cut)


#: Identities whose provider refused a request ending in an assistant turn.
#: Learned from the refusal itself and kept across restarts (1.9.1.8), so the
#:400 is paid once rather than on every cut answer.
_NO_PREFILL: set = learned.Learned("no_prefill.json")

def _prefill_refused(identity: str) -> bool:
    """Whether this provider needs the continuation to end in a user turn.

    Answered from what a provider has actually said, never from its name. A
    list of "providers that refuse prefills" would be wrong the first time a
    gateway put a different provider behind the same name, and wrong again the
    day one of them starts accepting it — and this plugin has been down that
    road once already, with the provider allowlist 0.0.3 took back out.
    """
    return identity in _NO_PREFILL


def _resume_kwargs(api_kwargs: Any, seen: str, trailing_user: bool = False) -> Optional[Dict[str, Any]]:
    """The same request, asking the model to continue the answer it lost.

    Always built from the *original* request rather than from the previous
    resume, so a third attempt carries one trailing assistant message and not
    three.
    """
    messages = stitch.resumable(api_kwargs)
    if messages is None:
        return None
    resumed = dict(api_kwargs)
    resumed["messages"] = list(messages) + stitch.continuation(
        seen, trailing_user=trailing_user
    )
    return resumed


def _looks_local(base_url: Any) -> bool:
    """Whether this endpoint is a model running on the same machine.

    Only asked in one place — the stream-silence timeout — and only to stay out
    of the way. Hermes raises the read timeout for local endpoints because a
    large context can take minutes to prefill before the first token, and a
    silence timeout that fires during that would make a local model unusable.
    """
    base = str(base_url or "").lower()
    return any(mark in base for mark in ("localhost", "127.0.0.1", "0.0.0.0", "[::1]", "host.docker.internal"))


def attempt_read_timeout(base_url: Any, attempt: int, *, identity: str = "", kwargs: Any = None,
                         streaming: bool = False) -> Optional[float]:
    """The per-attempt stream read timeout, or ``None`` to leave Hermes' own.

    1.8.2.8: ``first_token_wait`` decides. ``off`` = Hermes' own; ``timed`` =
    the 1.8.1.8 rules below on ``stream_silence_timeout_seconds``; ``auto``
    (the default) = :func:`auto_first_token_wait`, for streams only, halved
    from the third attempt on but never under its floor.

    1.8.1.8's ``_SilenceTimeout`` rules, unchanged: only when the user set
    ``stream_silence_timeout_seconds``, never over an explicit
    ``HERMES_STREAM_READ_TIMEOUT``, never for a local endpoint, and a quarter
    of the value from the third attempt on (1.2.5: the provider is proven slow,
    so the remaining keys get a shorter leash). 1.8.1.8 scoped it through a
    ContextVar read by a wrapped host reader; the client applies it directly to
    the request it owns.
    """
    # 1.9.0.7 (H6, H8): a non-streaming request is no longer cut at Hermes' budget (``nonstream_guard`` is gone):
    # each leg of the walk reads up to KAME's leg ceiling, and Hermes' own timer decides through ``cancel()``.
    mode = settings.first_token_mode()
    if mode == "off" or _looks_local(base_url):
        return None
    if os.environ.get("HERMES_STREAM_READ_TIMEOUT") is not None:
        return None
    if mode == "auto":
        # 1.9.0.7 (PLAN L7, H8): no lone cut. A silent leg is never cut while no leg has won - its request is paid;
        # the walk ends it only as a dead connection past its ceiling (``decide.leg_ceiling_s``).
        return None
    seconds = settings.number(settings.STREAM_SILENCE_TIMEOUT, 0.0)
    if seconds <= 0:
        return None
    if attempt >= 3:
        seconds = max(5.0, seconds * 0.25)
    return float(seconds)


def _backup_keys(call: "Call", keys: Sequence[str], all_keys: Optional[Sequence[str]] = None) -> List[str]:
    """``keys`` without the ones that must never be raced as a backup (1.8.4.0).

    Two reasons, both on the credential and never on the provider: the call says a
    subscription credential is not raced (E3, ``Call.may_back_up``), and the user
    listed the key as a reserve (E4, ``key_reserve``). When EVERY key of the model
    is a reserve the setting is read as not set, the same as in ``select``.
    """
    try:
        from .core.pacing import PACER as _pacer
        every = list(all_keys) if all_keys is not None else list(keys)
        spend_reserve = bool(every) and all(_pacer.is_reserve(k) for k in every)
    except Exception:
        _pacer, spend_reserve = None, True
    out: List[str] = []
    for key in keys:
        try:
            ok = bool(call.may_back_up(key))
        except Exception:
            ok = True   # a failing question never shrinks the pool
        if ok and _pacer is not None and not spend_reserve:
            try:
                ok = not _pacer.is_reserve(key)
            except Exception:
                ok = True
        if ok:
            out.append(key)
    return out


class Call:
    """What one request needs from the client that is making it.

    The transport decides; the call knows the host. Kept as an explicit
    interface rather than a bag of callables so a test can build one in five
    lines and the facade cannot quietly grow a dependency the transport did
    not ask for.
    """

    identity: str = ""
    provider: str = ""
    kwargs: Dict[str, Any] = {}
    #: The wire this call speaks (``wires``); Chat Completions unless the client says otherwise.
    wire: Any = wires.CHAT
    #: 1.8.2.9: true when the host NAMED the background task (see ``_FacadeCall``); a guess is not.
    task_known: bool = False

    def attach_response(self, response: Any) -> None:
        """The HTTP response of the attempt now streaming, for a client that exposes it."""

    def status_owner(self) -> str:
        """Whose spinner line this call draws on (the throttle is kept per owner)."""
        return f"call:{id(self):x}"

    def keys(self) -> List[str]:  # pragma: no cover - interface
        raise NotImplementedError

    def entry(self, key: str) -> Any:  # pragma: no cover - interface
        return None

    def entry_id(self, key: str) -> str:
        entry = self.entry(key)
        return str(getattr(entry, "id", "") or "") if entry is not None else ""

    def may_back_up(self, key: str) -> bool:
        """Whether ``key`` may be asked as a BACKUP of a request already going out.

        1.8.4.0 (E3): a subscription credential is never raced - a second request on
        it spends the user's plan for nothing. The primary key of a call is never
        asked about this: a subscription still answers its own reply.
        """
        return True

    def client_for(self, key: str, attempt: int) -> Any:  # pragma: no cover - interface
        raise NotImplementedError

    def cancelled(self) -> bool:
        return False

    def cancel_error(self) -> BaseException:
        return InterruptedError("the request was cancelled")

    def cut(self, error: Optional[BaseException]) -> BaseException:
        """What to raise once part of an answer is on screen and the call cannot go on.

        Hermes turns an exception that arrives after visible text into its own
        partial-stream stub and continues from there, which is what 1.8.1.8's
        ``answer_so_far`` handed it too.
        """
        if error is not None:
            return host_text.take_off_the_advice(error)
        return ConnectionError("kame: the answer could not be continued on any key")


# --- the transport ----------------------------------------------------------


class KameTransport:
    """Installs, owns, and can fully remove the per-call carousel."""

    def __init__(
        self,
        *,
        engine: Optional[Carousel] = None,
        sleep: Optional[Callable[[float], None]] = None,
        jitter: Optional[Callable[[], float]] = None,
    ) -> None:
        # ``sleep`` is injectable for one reason: since 1.0.1 a wait can last
        # hours, and a test that proves an hour-long wait behaves must not take
        # an hour. Nothing in the shipped path passes it.
        self._sleep = sleep or time.sleep
        # ``jitter`` adds a small random delay to each recovery wait to avoid
        # anti-bot detection and multi-client sync collisions (Agent Zero
        # parity). Injectable so tests can pin it; ``None`` means no jitter,
        # which is the safe default — the carousel's correctness never
        # depends on it.
        self._jitter = jitter or (lambda: 0.0)
        self._module: Any = None
        self._originals: Dict[str, Callable] = {}
        self._timeout_reader_original: Optional[Callable] = None
        self.installed = False
        self.reason = "not installed"
        self.engine = engine or ENGINE
        # 1.9.0.7 (H2): the decision core's ledger. The shipped transport (the process's carousel) keeps the one in
        # ledger.json; any other transport (a test's, a tool's) its own, in memory, on this module's clock.
        from .core.ledger_store import STORE as _STORE, LedgerStore as _LedgerStore
        self.ledger_store = _STORE if self.engine is ENGINE else _LedgerStore(
            memory=True, clock=lambda: time.monotonic(), wall=lambda: time.time())
        # 1.8.2.4: hedge legs that lost the race, waiting to be accounted for
        # on the thread that drives calls (``_drain_hedge_losers``). A deque:
        # ``append`` from a worker thread and ``popleft`` here are atomic.
        self._hedge_losers: "deque[Tuple[Any, ...]]" = deque()
        # 1.8.4.2 (S1e): the verdicts of probe legs that lost the race and were heard to their end, waiting
        # to be accounted for on the thread that drives calls (``_drain_probe_verdicts``).
        self._walk_token = next(_WALK_TOKENS)       # not id(self): a freed transport's id can come back
        self._probe_verdicts: "deque[Tuple[Any, ...]]" = deque()
        # 1.8.2.5: models whose stream trigger was seeded from calls.jsonl,
        # and that file's first-word history, read once.
        self._race_seeded: set = set()
        self._first_word_history: Optional[Dict[str, List[float]]] = None
        self._quiet_history: Optional[Dict[str, List[float]]] = None
        # For ``/kame-quota``: an install that has never rotated and one that
        # is silently inert are otherwise indistinguishable.
        self.calls = 0
        # 1.6.0.2. Wall clock of the last call this binding saw, or 0.0.
        #
        # The Events tab records failures and rotations, which means a healthy
        # stretch draws an empty screen — and an empty screen is exactly what a
        # broken one draws. The owner read one as the other and reported the
        # panel as frozen; it was not, it was quiet, and nothing on it could
        # tell the two apart. A count with no timestamp cannot either: 53 calls
        # is the same number whether the last one was a second ago or before
        # lunch. This is the one fact that separates them.
        self.last_call_at = 0.0
        self.rotations = 0
        self.recovered = 0
        self.surfaced = 0
        #: 1.8.2.7. Calls handed to Hermes' fallback chain instead of waiting (1.9.0.7 H7: only to an entry KAME
        #: cannot serve, ``_foreign_hand_over_check``).
        self.handed_over = 0
        #: 1.9.0.6 (decisions/0037 C2): hand-overs KAME did not raise because Hermes' switches for this
        #: conversation were spent (``core/switch_budget``); the reply stayed in KAME instead.
        self.budget_held = 0
        #: 1.8.2.9 (decisions/0031 J5b): minute -> [replies, backup, race, burst, circle]; the totals
        #: since this process started. Integer adds only; read by the publisher thread.
        self._speed: Dict[int, List[int]] = {}
        self._speed_total: List[int] = [0] * _SPEED_COLUMNS
        self.wrapped = 0          # 1.8.2.9's circle count, read by the panel (1.9.0.7: the walk has no circle)
        #: 1.8.2.9 (decisions/0032 A): (identity, job class) -> until when a background job that
        #: was stopped is answered "stopped" without a request, and how many jobs of each task
        #: were stopped early. Dict writes on the stop path only.
        self._aux_memo: Dict[Tuple[str, str], float] = {}
        self._aux_stopped: Dict[str, int] = {}
        #: 1.9.0.3 (C10): task -> (identity, monotonic) of its latest request not yet answered.
        self._aux_recent: Dict[str, Tuple[str, float]] = {}
        #: 1.8.2.9 (decisions/0032 A7): hour -> identity -> [chat requests, background requests], and
        #: hour -> (identity, task) -> background requests. An integer add where a request starts;
        #: 24 hourly buckets. Read by the publisher thread (``quota_use_view``).
        self._requests: Dict[int, Dict[str, List[int]]] = {}
        self._request_tasks: Dict[int, Dict[Tuple[str, str], int]] = {}
        self._requests_since = time.time()
        #: 1.8.2.8: the last replies of the conversation - which model wrote
        #: each and how long it took - for the panel.
        self.replies: "deque[Dict[str, Any]]" = deque(maxlen=30)
        #: 1.8.3.0 (decisions/0033 D1): chain entry -> until when a call arriving on it is the walk of a
        #: reply that started on the main model (set where a main reply is handed to Hermes).
        self._walk_permits: Dict[Any, Tuple[float, str]] = {}
        #: 1.8.3.1 (review R4): origin identity -> the model string Hermes sent for the first call of a reply
        #: that started there, as the user wrote it (the pill goes back to this, never to a lower-cased guess).
        self._origin_written: Dict[str, str] = {}
        #: 1.8.3.1 (review R8): ``conversation|model -> (when, row)`` of the failed-reply row written last.
        self._failed_rows: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        #: 1.9.1.4 (owner, 2026-12-17): the background jobs' own last answers, for the menu's "Last replies" while
        #: its switch is on Auxiliary. Kept apart from ``replies``: the reply line, the lifetime and the speed
        #: ledger stay the conversation's only.
        self.aux_replies: "deque[Dict[str, Any]]" = deque(maxlen=30)
        self._aux_failed_rows: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        #: Probe bursts started (decisions/0027).
        self.probe_bursts = 0
        #: ``(identity, key) -> when the provider said this key is back`` for the
        #: last refusal that came with the provider's own number. The rest KAME
        #: applies is capped (``max_hold_seconds``, the owner's one hour); this
        #: remembers what the provider actually said, so a key whose rest ran out
        #: before that moment is known to be most likely still spent
        #: (:meth:`_known_dry`). Decides only how many keys are asked at once.
        self._stated_back: Dict[Tuple[str, str], float] = {}
        #: 1.8.1.2. ``(identity, key)`` whose latest refusal was a billing
        #: refusal that no clock fixes (see :func:`_no_clock_fixes`).
        self._no_clock_fix: Dict[Tuple[str, str], bool] = {}
        # Since 1.0.1 the carousel can wait for hours, so how much of a turn
        # was spent waiting is the number that explains a slow session.
        self.waited_s = 0.0
        self.waits = 0
        #: 1.9.0.5 (E1): re-tests sent while every key rested (decisions/0036).
        self.retests = 0
        # Since 1.0.9. Every one of these makes Hermes append a synthetic
        # continuation row the client never renders, which is what makes the
        # client's ordinal disagree with the server's and makes rewind and
        # edit refuse later in the same session. KAME cannot fix that
        # arithmetic -- it is the host's -- but it is the only thing in the
        # process that can see the cause happen, so it counts them and
        # ``/kame`` says so.
        self.mid_stream_cuts = 0
        # Since 1.1.1, and the three numbers that describe the feature above:
        # how many answers were cut, how many continuations were sent, and how
        # many answers were finished and joined. ``mid_stream_cuts`` keeps its
        # old meaning — a cut that reached the user as one — so a rising
        # ``stream_drops`` with a flat ``mid_stream_cuts`` is the whole story.
        self.stream_drops = 0
        self.resumes = 0
        self.stitched = 0
        # Since 1.1.3. The drops that arrive in the one shape nothing can
        # continue — the stream stopped while a tool call's arguments were
        # being written. Counted apart from ``mid_stream_cuts`` because the two
        # ask for different things: a cut answer is a provider being flaky,
        # while a pool that keeps losing tool calls is usually one key that
        # cannot hold a long stream, and the only way anyone finds that out is
        # by seeing the number climb.
        self.tool_call_cuts = 0
        # 1.6.0.0. The same event, caught one step earlier: a tool call the
        # stream dropped before anything reached the screen, asked for again
        # on another key. Counted separately from ``tool_call_cuts`` because
        # they now mean opposite things — this one is a cut the user never
        # saw, and the other is one that got through to Hermes.
        self.tool_call_retries = 0
        # 1.6.0.1. Per identity, the keys the carousel is using that the
        # credential pool has never heard of. ``candidates()`` adds the key the
        # agent is already carrying when the pool does not know it, on purpose
        # — it is a working credential and dropping it would narrow what the
        # host would have sent. What was missing is anybody being told.
        #
        # It is worth telling. On this machine the pool held one NVIDIA row
        # pointing at an environment variable with two keys in it, both of
        # which the provider answered 401; the key that actually authenticated
        # was a third one, resolved from somewhere else entirely, and nothing
        # on any screen said it existed. Fingerprints and counts only.
        self.keys_outside_the_pool: Dict[str, List[str]] = {}
        # Since 1.0.2. It lives on the binding rather than on a call because an
        # outage does not end when a turn does: the provider is still down on
        # the next message, and a filter that reset per call would print its
        # loud opening lines again every turn and never reach the collapse.
        self._storm = StormFilter()
        self.suppressed = 0


    @staticmethod
    def _pool_agrees_it_is_the_request(
        verdicts: Dict[str, Tuple[str, Optional[int]]],
        keys: Sequence[str],
        kind: str,
        status: Optional[int],
    ) -> bool:
        """Whether the pool has proved the request is at fault, not the keys.

        Agent Zero rotates without a ceiling and so does this, and neither has
        an attempt limit -- a number like "give up after ten" is the thing ADR
        0002 rejects, because whatever it is set to, some real quota wait is
        longer. This is not that. It asks for proof, and the proof is unanimity:

        * every key in the pool has been tried at least once this run, and
        * every one of them failed the same way, and
        * not one of them succeeded, and
        * the way they failed is not something that passes on its own.

        With fifteen keys that takes fifteen identical refusals. With one key it
        takes one, which is correct and not aggressive: a single-key pool that
        got a 418 has already asked everyone there is to ask.

        The last condition is what keeps the eternal carousel eternal, and it
        now runs off ``vocabulary.may_end_turn`` rather than a list of failures
        that may not. The old list leaked by default: three of its nine entries
        were produced by nothing, and three words that *are* produced --
        ``other``, ``auth_permanent``, ``billing`` -- were missing from it and
        so ended turns. Reversing it is what stops a fourth word doing the same.

        The allowlist is empty on purpose. A request no key could answer never
        reaches this function: ``carousel.is_terminal`` stops those upstream, on
        the request-shaped statuses and the content-policy refusals. Anything
        arriving here already passed that judgment, and overruling it later on
        weaker evidence is how six turns died with a quota error on screen.
        """
        if not vocabulary.may_end_turn(kind):
            return False
        pool = [k for k in keys if k]
        if len(pool) < 1 or len(verdicts) < len(pool):
            return False
        return all(verdicts.get(k) == (kind, status) for k in pool)

    # -- the two decisions -----------------------------------------------

    def _on_failure(
        self,
        identity: str,
        key: str,
        exc: BaseException,
        label: str,
        attempt: int,
        streamed: bool,
        can_stitch: bool = False,
        credential_id: str = "",
        call: Any = None,
    ) -> Tuple[str, str, Optional[int]]:
        """``(verdict, kind, status)`` — and the key's rest recorded either way.

        ``verdict`` is ``"rotate"``, ``"stitch"`` or ``"raise"``. The ``(kind, status)`` pair
        comes back with it because the caller counts how many *different*
        answers the pool gave: fifteen keys refusing fifteen different ways is
        a bad afternoon, and fifteen keys refusing the same way is a bad
        request. Only the caller can tell those apart, and only if it is told
        what each key said.

        A failure is always *learned from*, even when it is re-raised — a
        terminal error still tells us nothing bad about the key, and a
        mid-stream drop still does.
        """
        if call is not None:
            # 1.9.0.3 (C1): set below only when THIS failure is a refused request; cleared on every attempt.
            try:
                setattr(call, "_kame_refused_request", False)
            except Exception:  # pragma: no cover - a test double without attributes
                pass
        # 1.4.0: read the failure for everything it is willing to say, before
        # anything decides anything.
        #
        # What was here until now was one line — `getattr(exc, "message", "")` —
        # and it was the most expensive line in the plugin. The host's
        # `GeminiAPIError` passes its text to `Exception.__init__` and defines
        # no `message` attribute, so that read returned the empty string on
        # every Gemini failure there has ever been. An empty message means the
        # footer strip below it had nothing to strip, the classifier had no
        # prose to match, and the sizing cascade in `quota` had nothing to size
        # from. Nine days of the user's own telemetry, 276 recorded blocks:
        # `reset_at` set 0 times, `sized_by: dropped` 184 times, and the header
        # source never firing once.
        #
        # Everything the cascade wanted was on the exception the whole time —
        # `status_code`, `code`, `retry_after`, `details`, and the response
        # carrying the body and headers. `core.evidence` reads all of it,
        # guarded field by field, and takes Hermes' own appended guidance back
        # off the message so the classifier is never matching the host's
        # handwriting.
        ev = evidence.harvest(
            exc,
            message=str(exc),
            guidance_blocks=host_text.guidance_blocks(),
        )
        message = ev.message
        exc_str = ev.raw_message


        # Write down what the provider actually sent, before anything reads it.
        #
        # 1.7.0.0 put this call in the classification hook only, and the
        # owner's first real session showed what that misses: 79 refusals in
        # the quota journal over the same eighteen minutes, and **one** line in
        # `refusals.jsonl`. Hermes fires `transform_api_error_classification`
        # for a fraction of what fails; the rest is refused here, inside a
        # turn, where the pool rotates without the host's hook running at all.
        #
        # So the instrument was reading one lane of two, and the quieter one.
        # The corpus this plugin is measured against was built from logs with
        # the same blind spot, which is part of why it has thirteen thousand
        # refusals and not one `quotaId`.
        #
        # `recorder.record` never raises and never decides anything. Deleting
        # the module changes no behaviour — which is the point of it existing.
        recorder.record(
            provider=identity.split(":", 1)[0] if ":" in identity else identity,
            model=identity,
            status_code=ev.status_code,
            # The raw message, not `ev.message`: the cleaned copy has Hermes'
            # own appended paragraph taken off, and a recording that has
            # already been edited cannot answer a question about the edit.
            error_message=exc_str,
            error_body=ev.body,
            error=exc,
            error_type=type(exc).__name__,
        )
        # 1.8.4.0 (E6): the daily limit a refusal states is kept for the ring's detail line.
        # Display only: nothing in selection, rest or wait reads it.
        LIFETIME.note_limit(identity, ev.body)

        # 1.9.0.6 (failures/0034, the owner's test of 2026-11-24): "the QPS limit for identical or near-identical
        # request payloads" refuses the REQUEST on every key and every model of the account. No key is at fault: none
        # rests, nothing goes in a model's record, and the reply holds this payload (2 s, 4, 8 ... 30 s) before it asks
        # again - the drive waits, it does not rotate into the same refusal.
        if kinds.is_identical_refusal(f"{exc_str} {message}"):
            # 1.9.0.7: the decision core's lock ledger holds this conversation on the domain (``identical_lock``)
            logger.warning("kame: %s the provider limits repeated identical requests - this conversation waits "
                           "its hold on that provider (no key rests)", label)
            return "rotate", "payload_repeat", (ev.status_code or 429)

        if ev.status_code == 421:
            from .core.provider_rules import api_surface
            if api_surface(exc) == "xiaomi_chat":
                # https://mimo.mi.com/docs/en-US/api/guidance/error-codes
                # Preserve the observation above without penalizing a key for
                # a request rejected by this endpoint's content filter.
                return "raise", "content_filter", ev.status_code

        # A relayed failure belongs to the upstream provider, not this key.
        # Core deferral alone is insufficient here: the legacy fallback below
        # would reread the upstream auth/quota prose and bench or retire the
        # aggregator credential. Preserve the original exception for Hermes'
        # model/provider fallback without changing this credential's health.
        body = resolve_evidence_body(ev.body, exc)
        envelope = body.get("error") if isinstance(body, dict) else None
        metadata = envelope.get("metadata") if isinstance(envelope, dict) else None
        if isinstance(metadata, dict) and (
            "flagged_input" in metadata or "reasons" in metadata
            or metadata.get("error_type") == "content_policy_violation"
        ):
            return "raise", "content_filter", ev.status_code
        # 1.8.1.4: the same fact in the provider's own code/type field, not only
        # in OpenRouter's metadata. OpenAI files a moderation refusal as
        # ``code: "content_policy_violation"``, Azure as ``code:
        # "content_filter"`` -- and on a 403, ``is_terminal`` reads auth first,
        # so the legacy table below called it ``auth``: the key rested 20s and
        # the flagged prompt was sent again on every other key in the pool.
        # ``classify`` already declined it (test_v1_8_0_0_same_code:
        # "surfaces as request fault"); the request, not the key, is the fault.
        from .core.classify import structured_error_values
        structured = structured_error_values(body, exc, None)
        if any(_CONTENT_POLICY_FIELD.search(str(value)) for value in structured):
            return "raise", "content_filter", ev.status_code
        # 1.8.1.4: a field that certainly names the REQUEST as the fault --
        # ``context_length_exceeded``, ``model_not_found`` and the other certain
        # TERMINAL rows -- ends the turn before any prose is weighed. ``classify``
        # already declines these; what followed it (the legacy table and
        # ``is_terminal``) still read the words, and a stray "quota" or "429" in
        # them made an oversized prompt rotate every key. The Agent Zero port
        # has checked this first since 1.8.1.0 (``kame_evidence.catalog_terminal``).
        # 1.9.1.6: unless the words say this account may not use it (ModelNotOpen, NVIDIA's function): another key may
        if (structured and _names_the_request(structured)
                and provider_quirks.reinterpret(ev.status_code, "other", message, body) != "denied"):
            return "raise", "other", ev.status_code
        if looks_like_upstream_wrapper(body):
            return "raise", "upstream_error", ev.status_code

        verdict = classify(
            # The provider's real name, from the identity this call is on.
            # Until 1.2.9 this was the literal "gemini" for every provider on
            # earth, which meant NVIDIA's refusals were sized with Google's
            # rules. `identity` is `provider:model`, and the model half can
            # itself contain colons (`nvidia:z-ai/glm-5.2`), so the split is
            # bounded to one.
            provider=identity.split(":", 1)[0] if ":" in identity else identity,
            model=identity,
            status_code=ev.status_code,
            error_message=message,
            error_body=ev.body,
            headers=ev.headers,
            error=exc,
            now_epoch=time.time(),
        )

        try:
            aws_response = getattr(exc, "response", None)
        except Exception:
            aws_response = None
        aws_error = aws_response.get("Error") if isinstance(aws_response, dict) else None
        model_not_ready = (type(exc).__name__ == "ModelNotReadyException" or
            (isinstance(aws_error, dict) and aws_error.get("Code") == "ModelNotReadyException"))
        if verdict is None and ev.status_code == 429 and model_not_ready:
            # Bedrock uses429 for model readiness as well as throttling.
            # Keep SDK/host retry ownership; another credential does not make
            # this model ready. Do not manufacture per-minute quota below.
            return "raise", "model_not_ready", ev.status_code
        if (provider_quirks.names_maintenance(ev.status_code, message, ev.body)
                and not self._chain_would_switch(identity)
                and getattr(call, "channel", "main") == "main"):
            # 1.8.2.7: a 503 whose code is `maintenance` is a closed door for
            # every key of this model; walking the pool only multiplies the wait.
            return "raise", "model_not_ready", ev.status_code

        _missing = model_missing.detect(ev.status_code, message, ev.body)
        if _missing is not None:
            # 1.9.0.6 (decisions/0037 C13): the provider does not know this MODEL - a fact about the list, not the
            # keys. It is marked missing (6 h, or until config.yaml changes); no picker goes to it again. The log
            # names the model and says what to do (it used to say "the request itself was refused").
            model_missing.mark(identity, written=_missing["written"], suggestion=_missing["suggestion"])
            _row = {"written": _missing["written"] or identity.split(":", 1)[-1],
                    "provider": identity.split(":", 1)[0], "suggestion": _missing["suggestion"]}
            logger.warning("kame: %s - %s", label, model_missing.line(_row))
            if call is not None:
                try:
                    setattr(call, "_kame_refused_request", True)
                except Exception:  # pragma: no cover - a test double without attributes
                    pass
            return "raise", "model_missing", ev.status_code

        if verdict is None and ev.status_code == 401:
            from .core.provider_rules import api_surface, reading
            from .core.catalog import AUTH_REFRESH, look_up
            from .core.classify import structured_error_values
            resolved = resolve_evidence_body(ev.body, exc)
            owner = reading(api_surface(exc), resolved) or look_up(*structured_error_values(resolved, exc, None))
            if owner is not None and owner.family == AUTH_REFRESH:
                # Let Hermes/its adapter refresh authentication before spending
                # or retiring any credential. Core deferral must survive fallback.
                return "raise", "auth_refresh", ev.status_code

        window_number_declined = False
        if verdict is not None:
            delay = max(0.0, verdict.reset_at - time.time()) if verdict.reset_at else 0.0
            kind = verdict.reason
            if kind == "billing":
                kind = "insufficient_quota"
                delay = self.engine.daily_cooldown_s
                self._no_clock_fix[(identity, key)] = _no_clock_fixes(resolve_evidence_body(ev.body, exc), message)
            elif kind == "auth_permanent":
                # ``revoked``, not ``auth``, and the difference is the whole
                # of what this branch is for. ``classify`` reaches
                # ``auth_permanent`` only when the provider used the words —
                # "API key not valid", "invalid api key" — and until 1.6.0.1
                # that finding was flattened into the same kind as a bare 401
                # one line later, which threw away the only evidence strong
                # enough to act on. A bare 401 needs three in a row; this one
                # leaves rotation immediately, because there is nothing
                # ambiguous left to gather evidence about.
                kind = "revoked"
                delay = REJECTED_REST_S
            elif getattr(verdict, "kind", "") == "denied":
                # A 403 that named a *model*, not the key. It reaches here as
                # ``auth`` because that is the only word Hermes has for it —
                # ``reason`` is coerced to a ``FailoverReason`` member on the
                # host side and an unknown one drops the whole classification
                # — so the distinction rides on ``Verdict.kind`` instead.
                #
                # Keeping them apart is the point. ``auth`` is in
                # ``RETIRING_KINDS``; ``denied`` is deliberately not. Three
                # refusals from one model the key was never entitled to must
                # not cost a credential that works everywhere else, and until
                # 1.6.0.1 it did.
                kind = "denied"
                delay = DENIED_REST_S
            elif kind == "auth":
                # A bare refusal. Short rest, offered last, and out only after
                # ``REFUSALS_BEFORE_RETIRING`` of them in a row — the shape
                # that keeps an expired OAuth token, a proxy or a provider
                # incident from retiring a working credential, which is
                # exactly what cost 1.4.0 twenty-one healthy keys.
                delay = REJECTED_REST_S
            elif getattr(verdict, "quota_window", "") == "per_day":
                # 1.7.0.0. **A day is not a minute, and the provider will not
                # tell you which one you are in unless you ask the right
                # field.** Google reports its per-minute and its per-day
                # free-tier quotas under the *identical* metric name, and both
                # arrive as a 429 whose prose is word-for-word the same. Only
                # ``quotaId`` separates them, and its retry hint does not:
                # measured on the owner's own keys, 04/09/2026, a genuine
                # ``GenerateRequestsPerDayPerProjectPerModel-FreeTier`` — the
                # day's twenty requests gone until midnight Pacific — came
                # back carrying ``retryDelay: "29s"``.
                #
                # Until now nothing read that field here. The verdict said
                # ``per_day``, this cascade had no branch for it, and the
                # refusal fell through as an ordinary ``rate_limit`` sized by
                # the provider's twenty-nine seconds. So fourteen keys that
                # were out of requests for the rest of the day were re-probed
                # every twenty seconds all night, each probe spending a request
                # against a quota that had none left to spend.
                #
                # The rest is the daily cooldown, and the stated delay is
                # discarded on purpose — that is the whole reason
                # ``daily_quota_cooldown_seconds`` exists and says so in its
                # own help text. A deadline the provider genuinely stated for
                # the *day* is still honoured when it is longer, because that
                # one is a real number about a real reset.
                #
                # 1.7.0.2 stops this line from being the whole decision. The
                # `max()` below said "an hour, unless the provider named
                # longer", and it fired on every one of the owner's 114 daily
                # refusals on 2026-09-06 — with `verdict.source == "window"`
                # every time, which is `quota`'s own word for *this number is
                # KAME's default, not something anybody stated*. So an invented
                # 3600 arrived at `mark` wearing `stated=True`, and every
                # sizing rule downstream, including the probe 1.7.0.1 had just
                # added, was handed a number it could only agree with.
                #
                # Measured consequence: keys benched for the hour answered
                # again 6 to 36 minutes later, twenty-one times, and the owner
                # had to reset the pool by hand to get them back.
                #
                # So when the number is ours, hand the carousel what the
                # provider actually said — usually a small retry hint, often
                # nothing — and let it decide, because it is the only place
                # that can see whether the rest of the pool is still
                # answering. When the number is the provider's (OpenRouter
                # states a real nine-hour reset) nothing here touches it.
                kind = "daily"
                if getattr(verdict, "source", "") == "window":
                    try:
                        from .core.carousel import extract_delay as _stated

                        delay = float(_stated(exc, message, ev.headers) or 0.0)
                    except Exception:
                        delay = 0.0
                    # And say so. `verdict.source` would still read "window",
                    # which is `quota`'s word for the default this branch just
                    # discarded — a log that names a source the number did not
                    # come from is the same small lie `mark` refuses to tell
                    # when it returns what was stored rather than what was
                    # asked for.
                    window_number_declined = True
            status = ev.status_code
            sized_by = (
                "reprobe" if window_number_declined else (verdict.source or "verdict")
            )
        else:
            # The evidence-first classifier declined, which is the common and
            # the safe case: it answers only when the payload carries something
            # Hermes' own classifier does not read. The table-driven reading
            # below is the fallback, and it now gets the same evidence — the
            # status the exception did not put where it was looked for, the
            # headers, and a message with the host's guidance already off it.
            from .core.carousel import classify as legacy_classify
            delay, kind, status = legacy_classify(
                exc,
                message,
                status_code=ev.status_code,
                headers=ev.headers,
                daily_cooldown_s=self.engine.daily_cooldown_s,
            )
            sized_by = "table"
        # 1.8.2.7: the few places where a provider keeps its meaning in the
        # status and says nothing in the body (see core/provider_quirks.py).
        _quirk = provider_quirks.reinterpret(ev.status_code, kind, message, ev.body)
        if _quirk in ("billing", "per_minute", "server") and ev.status_code == 429:
            # A number the provider STATED outranks a number a text rule would invent.
            try:
                from .core.carousel import extract_delay as _xd
                if _xd(exc, message, ev.headers):
                    _quirk = None
            except Exception:
                pass
        if _quirk == "request_fault":
            # A 5xx whose structured code says the REQUEST is invalid: no key helps.
            return "raise", "other", ev.status_code
        if _quirk == "denied":
            kind, delay, status = "denied", DENIED_REST_S, (status or ev.status_code)
            sized_by = "table"
        elif _quirk == "auth":
            kind, delay, status = "auth", REJECTED_REST_S, (status or ev.status_code)
            sized_by = "table"
        elif _quirk == "billing":
            kind, delay, status = "insufficient_quota", self.engine.daily_cooldown_s, (status or ev.status_code)
            sized_by = "table"
        elif _quirk == "per_minute":
            # A "quota" error that names a per-minute / concurrency counter:
            # a throttle (the unsized-throttle rest), not an empty balance.
            kind, delay, status = "per_minute", settings.number(settings.UNSIZED_THROTTLE_REST, 30.0), (status or ev.status_code)
            sized_by = "table"
        elif _quirk == "server":
            from .core.carousel import SERVER_BASE_S as _SERVER_BASE_S, extract_delay as _stated_for_quirk
            try:
                _stated_s = float(_stated_for_quirk(exc, message, ev.headers) or 0.0)
            except Exception:
                _stated_s = 0.0
            kind, delay, status = "server", (_stated_s if _stated_s > 0 else _SERVER_BASE_S), (status or ev.status_code)
            sized_by = "table"
        if kind == "host_breaker":
            # Hermes' own cross-turn breaker. It raises before touching the
            # network, so rotating into it is free and useless in equal
            # measure: the counter it trips on lives on the agent, not on the
            # key. KAME clears that counter on every rotation for exactly this
            # reason, so reaching here means the clearing did not help and
            # every key really is wedged. Hermes' message already says what to
            # do, so it is passed through rather than dressed up.
            logger.error(
                "kame: %s Hermes stopped this call itself — %d consecutive "
                "silent streams across the pool. Rotating cannot help: the "
                "counter is per session, not per key. Switch model or start a "
                "new session.",
                label,
                _HOST_BREAKER_THRESHOLD,
            )
            return "raise", kind, status
        # A proven billing verdict is a credential problem even on HTTP 400.
        # Do not let the weaker status-only fallback discard that evidence.
        # 1.9.1.6: nor a throttle filed under 400 (Bedrock's ServiceQuotaExceededException ended the turn).
        if (is_terminal(exc, message) and _quirk not in ("denied", "per_minute")
                and not (verdict is not None and kind == "insufficient_quota")):
            logger.info(
                "kame: %s %s — the request itself was refused, not the key", label, type(exc).__name__
            )
            if call is not None:
                # 1.9.0.3 (C1): the surfaced row says "request" (not "other") and the rail says so.
                try:
                    setattr(call, "_kame_refused_request", True)
                except Exception:  # pragma: no cover - a test double without attributes
                    pass
            return "raise", kind, status
        # 1.7.0.0. Captured here because ``verdict`` is rebound to the storm
        # filter's verdict a few lines below, and this is the last point where
        # the classifier's own answer is still in scope.
        quota_window = getattr(verdict, "quota_window", "") if verdict is not None else ""
        # Did the provider name this number, or did we? The ladders need to
        # know, and the answer is one cheap read of the same evidence the
        # classifier already saw.
        try:
            from .core.carousel import extract_delay as _stated_delay
            stated = bool(_stated_delay(exc, message, ev.headers))
        except Exception:
            stated = False
        # 1.8.1.2. The classifier already read this refusal with the one
        # canonical cascade (``core.quota``, R16), and its ``source`` says
        # where its number came from (``vocabulary.provider_timed`` is the one
        # function that answers this). When that source is the provider's own
        # answer — an SDK attribute, a header, a body field, the prose — the
        # number was stated, whatever the narrower legacy reader above could
        # parse. 1.8.1.1 asked only the legacy reader, which needs the word
        # "retry": "Please try again in 7s" and Codex's
        # ``resets_in_seconds: 12660`` were both treated as unsized and rested
        # 30s (R12). A number KAME derived itself (``window``) stays unstated.
        if not stated and verdict is not None and getattr(verdict, "reset_at", None):
            stated = vocabulary.provider_timed(getattr(verdict, "source", ""))
        calendar_reset =(verdict is not None and getattr(verdict, "window_scoped_reset", False) and delay > 0)
        # ``verdict.quota_scope`` is ``core.classify.classify()``'s own ``detect_quota_scope`` reading of THIS
        # refusal; a refused pairing's ("denied") says nothing about a limit. 1.9.1.6: ``quota_reach`` then reads
        # the words for the ``kind`` settled above. Before, money found by the legacy table or a quirk lost its
        # reach here (xAI, Baidu, Novita: out of credit on a 403, one model rested, the others asked for nothing).
        # R01: never from the provider's name.
        said = QuotaScope.UNKNOWN if getattr(verdict, "kind", "") == "denied" else getattr(
            verdict, "quota_scope", QuotaScope.UNKNOWN)
        account_scope = provider_quirks.quota_reach(kind, said, message, ev.body)
        # 1.8.1.0. The doubling experiment applies to one payload only, and
        # what makes it that payload is judged here, from the evidence this
        # refusal carried — never from the provider's name (R01).
        bare = is_bare_resource_exhausted(ev, stated=stated)
        if (kind in ("rate_limit", "per_minute") and not stated and not calendar_reset
                and quota_window in ("", "unknown")):
            # This number was a classifier default, not a provider deadline.
            # Let the engine apply learned timing, the bare-Gemini ladder or
            # the configured unsized dial instead of laundering default 20s.
            delay = 0.0
        # 1.8.2.3: a per-minute refusal is the one event that teaches the
        # pacer this scope's real RPM. Learned here, never raised later — see
        # Pacer.on_minute_429. This runs before the bench so the not_before
        # the pacer sets and the rest the carousel holds agree on which
        # window just refused.
        if kind in ("rate_limit", "per_minute"):
            try:
                from .core.pacing import PACER as _pacer_429
                _pacer_429.on_minute_429(identity, key)
            except Exception:
                pass
        named = provider_quirks.account_named(message, ev.body)
        if calendar_reset:
            applied = self.engine.mark(identity, key, False, delay, kind,
                                       stated=True, calendar_reset=True, scope=account_scope, account=named)
        else:
            applied = self.engine.mark(identity, key, False, delay, kind, stated=stated, scope=account_scope,
                                       bare_resource_exhausted=bare, account=named)
        try:  # decisions/0027: what the provider said, uncapped, for _known_dry
            if (stated or calendar_reset) and delay > 0:
                self._stated_back[(identity, key)] = time.time() + float(delay)
            else:
                self._stated_back.pop((identity, key), None)
            # 1.9.0.2 (H4, audit F5): which keys of this model refused THIS call without naming any
            # time, so the status line can say so instead of only "trying the next key".
            if call is not None:
                unsized = getattr(call, "_kame_unsized", None)
                if unsized is None:
                    unsized = {}
                    setattr(call, "_kame_unsized", unsized)
                if kind in ("rate_limit", "per_minute") and not stated and not calendar_reset:
                    unsized.setdefault(identity, set()).add(key)
                else:
                    unsized.get(identity, set()).discard(key)
        except Exception:  # pragma: no cover - a dict write
            pass
        retained = bool(getattr(applied, "retained", False))
        # 1.8.1.0. Read back off the engine after ``mark()``, the same way
        # ``rest_s`` is read back for ``timings.record`` below, rather than
        # threaded through as another return value: the streak this reports
        # is exactly what ``_escalate`` just incremented (or reset) for this
        # credential+model, so there is nothing to compute here, only to ask
        # for. Empty when the rest did not come from the ladder — the flag
        # is off, a stated number governed instead, this is not an unsized
        # throttle at all, or the prior hold was retained instead of a fresh
        # one being sized — and both ``sized_by`` and the log line below then
        # read exactly as they did before this release.
        backoff_label = "" if retained else self.engine.unsized_backoff_label(identity, key)
        if retained:
            sized_by = "retained"
        elif backoff_label:
            sized_by = backoff_label
        # 1.6.0.3. Write it down. This is the path almost every refusal takes
        # — the key is benched on the carousel and the turn moves to the next
        # credential without the host's pool being told — and until now the
        # journal never saw one of them: 74 rotations and 0 rows on the
        # owner's 1.6.0.2 build. What reads the journal is
        # ``escalate.stretch``, the only thing allowed to widen a bench on
        # measured evidence, so it could not fire where it was needed most.
        #
        # ``applied`` and not ``delay``: the carousel is what actually holds
        # the key, and a deadline the journal did not see applied is a
        # prediction measured against a bench that never happened.
        # Retaining a prior hold is not a new prediction. Keep the journal's
        # original episode rather than reattributing it to this shorter hint;
        # the event log still records this refusal and its actual remaining wait.
        if credential_id and not retained:
            provider_name = identity.split(":", 1)[0] if ":" in identity else identity
            now_epoch = time.time()
            runtime.record_rotation(
                credential_id=credential_id,
                provider=provider_name,
                model=identity,
                held_to=getattr(applied, "held_until", now_epoch + applied) if applied and applied > 0 else None,
                status_code=status,
                reason=kind,
                # A ``runtime.Judgement``, not the ``classify.Verdict`` above.
                # The journal's recorder reads ``window`` / ``source`` /
                # ``reset_at`` / ``stated`` off a Judgement, and the Verdict
                # spells the first of those ``quota_window``; handing it over
                # directly would have every row read "unknown" while looking
                # like it was recording something. They are different types
                # for a reason — one is what the classifier concluded, the
                # other is what the pool was told — so the translation is
                # explicit rather than duck-typed.
                judgement=runtime.Judgement(
                    provider=provider_name,
                    model=identity,
                    window=getattr(verdict, "quota_window", "unknown") if verdict is not None else "unknown",
                    source="retained" if retained else ((getattr(verdict, "source", "") if verdict is not None else "") or sized_by),
                    reset_at=None if retained else (getattr(verdict, "reset_at", None) if verdict is not None else None),
                    at=now_epoch,
                    scope=getattr(verdict, "quota_scope", "unknown") if verdict is not None else "unknown",
                    reason=kind,
                ) if verdict is not None else None,
            )
        # Never the error text: a provider's unredacted dump of a failed auth
        # call can carry the key that failed.
        #
        # Since 1.0.2 this goes past the storm filter first. During an outage
        # the same sentence repeats with nothing new in it, and 1.0.1 made that
        # worse rather than better: with the ceiling gone the carousel keeps
        # rotating for as long as the provider keeps refusing, so what used to
        # be ten minutes of repetition is now however long the outage lasts.
        # The filter is bypassed entirely when switched off, and it can only
        # ever decide what gets *written* — the rest, and the key, are already
        # decided above.
        if settings.is_on(settings.STORM_COLLAPSE_DISABLED):
            verdict = _ALWAYS_LOUD
        else:
            verdict = self._storm.observe(
                kind, status, fingerprint(key), time.monotonic()
            )
        if verdict.summary:
            logger.warning("kame: %s %s", label, verdict.summary)
        if verdict.speak_full:
            # 1.7.0.0 puts the quota's *period* on the line, which is the one
            # thing about a 429 that the sentence itself cannot tell you.
            # Google's per-minute and per-day free-tier refusals are the same
            # words with the same metric, and the whole cost of this release
            # was that nobody could see which one they were reading. The Agent
            # Zero engine printed the same tag from v1.0.6 and said why: so a
            # line that reads "daily" beside a tag reading "per_minute" is a
            # misclassification anyone can spot without turning on debug.
            window = _WINDOW_TAG.get(quota_window, "")
            # 1.8.1.0. The owner is going to read this line to decide whether
            # the doubling experiment is doing anything, and a 4s rest from
            # the ladder has to be told apart from a 4s rest that came from
            # anywhere else — a stated delay, a remembered ceiling, the flat
            # dial at 4. ``backoff_label`` is only ever non-empty when the
            # ladder itself produced ``applied``, so the tag names the exact
            # rung rather than restating the number already on the line.
            ladder_tag = f" [{backoff_label}]" if backoff_label else ""
            logger.warning(
                "kame: %s %s %s%s%s — resting %s%s, taking the next key (attempt %d)",
                label,
                fingerprint(key),
                kind,
                f" [{status}]" if status else "",
                window,
                format_duration(applied),
                ladder_tag,
                attempt,
            )
        else:
            self.suppressed += 1
        if kind == "denied":
            # A refusal of this *pairing*, and the sentence has to say so.
            #
            # This used to fall into the branch below, because the gate was
            # ``is_auth_failure`` — a fresh look at the text, which answers
            # yes for a 403 — rather than the verdict already decided above.
            # So a key that simply is not entitled to one model was announced
            # as "not a valid credential — replace it in Settings", which is
            # false twice over: nothing is wrong with the key, and replacing
            # it would change nothing. The owner's rule again: refusing a
            # model does not mean the API does not work.
            logger.warning(
                "kame: %s %s may not use this model — rested %s. "
                "The key is untouched everywhere else; another model or "
                "another key answers this turn.",
                label,
                fingerprint(key),
                format_duration(applied),
            )
            _emit(call, 
                "denied_model",
                identity=identity,
                key=fingerprint(key),
                reason="this key may not use this model — it still works elsewhere",
                code=status,
                seconds=applied,
            )
        elif kind in _CREDENTIAL_REFUSALS:
            # Actionable and permanent: this one is worth saying loudly, once
            # per occurrence, because no amount of rotation repairs it.
            #
            # Gated on the kind decided above rather than on a second reading
            # of the text. The two disagreed, and the disagreement is what
            # put the wrong sentence on a denial.
            #
            # 1.6.0.1 stopped saying "quarantined for N" here for the kind
            # that is not a quarantine. A key the provider named dead is out
            # of rotation until somebody replaces it, and telling the reader
            # a duration invites them to wait for a key that is not coming
            # back — which is the sentence the owner objected to after
            # watching four keys serve an hour and come round again.
            out_for_good = self.engine.is_retired(identity, key)
            logger.error(
                "kame: %s %s is not a valid credential — %s. "
                "Replace it in Settings; the remaining keys are carrying this turn.",
                label,
                fingerprint(key),
                "out of rotation until it is replaced"
                if out_for_good
                else f"rested {format_duration(applied)}",
            )
            _emit(call, 
                "invalid_key",
                identity=identity,
                key=fingerprint(key),
                reason=(
                    "out of rotation — replace this key, it is not a valid credential"
                    if out_for_good
                    else "the provider refused this key as a credential"
                ),
                code=status,
                seconds=applied,
            )
        if streamed:
            # The user has already seen part of an answer, so this cannot be a
            # plain retry: the same text would be printed twice.
            self.stream_drops += 1
            _emit(call, 
                "stream_drop",
                identity=identity,
                key=fingerprint(key),
                reason=f"{kind or 'the connection'} failed mid-answer",
                code=status,
                detail=host_text.without_advice(ev.raw_message),
                sized_by=sized_by,
            )
            if can_stitch:
                # Since 1.1.1: continue it on another key instead, prefilled
                # with what was shown, and trim whatever the model repeats.
                # Nothing reaches the screen twice, and Hermes never sees a
                # cut to paper over. The counter and the budget belong to the
                # caller, which is the only place that knows how many
                # continuations this one call has already spent.
                logger.info(
                    "kame: %s dropped mid-answer — continuing it on another key", label
                )
                _emit(call, 
                    "stitch",
                    identity=identity,
                    key=fingerprint(key),
                    reason="continuing the answer after a failed stream",
                )
                return "stitch", kind, status
            self.mid_stream_cuts += 1
            logger.info(
                "kame: %s dropped mid-answer and cannot be continued — handing "
                "it to Hermes rather than printing the reply twice",
                label,
            )
            return "raise", kind, status
        _emit(call, 
            "quarantine" if applied >= 60.0 else "rotation",
            identity=identity,
            key=fingerprint(key),
            reason=kind or "refused",
            code=status,
            seconds=applied,
            # Redacted inside `Events.add`, never here — the scrub belongs to
            # the store, so no caller can forget it. What *is* done here is
            # taking off the paragraph Hermes appends: this row is opened
            # under "What the provider actually sent", and the appended
            # paragraph is not something the provider sent.
            detail=host_text.without_advice(ev.raw_message),
            sized_by=sized_by,
        )
        return "rotate", kind, status

    installed = True
    reason = "active"

    #: Longest gap between two chunks Hermes sees while this transport is busy
    #: on its behalf — waiting for a key, or opening the next one. Hermes kills
    #: a stream that stays silent for its stale timeout (180 s by default,
    #: ``HERMES_STREAM_STALE_TIMEOUT``) and every chunk resets that clock, so a
    #: keep-alive this often keeps an hour-long quota wait from being read as a
    #: hung provider.
    KEEPALIVE_S = 15.0

    # -- one call ------------------------------------------------------------

    def _close_row(self, call: "Call", error: Optional[BaseException]) -> None:
        """One closing row in ``calls.jsonl`` for a call that ends without an answer.

        1.9.0.2 (H5, audit F6). Only ``rotate`` and ``answered`` rows existed, so a call that was
        stopped, handed over or given up on ended on a ``rotate`` row and read the same as one still
        running - the owner's Stop at 10:02:31 on 2026-11-15 could only be dated from the host log.
        ``outcome`` is ``cancelled``, ``handed_over``, ``gave_up`` or ``raised``; ``key`` is empty
        and ``kind`` names no failure class (``record_type`` is ``close``), so the readers that count
        a model's failures (``model_health``) or a key's (``expected_gate``) never count this row.
        At most one per call; nothing for a call that never reached a key.

        1.9.0.6 (decisions/0037 C21): whatever the outcome, the call also keeps the short reason its chat shows for
        ten seconds (``✕ no answer - <reason>``); ``_inflight_end`` publishes it, so the live line can never stay on
        the state the call was in when the turn died.
        """
        try:
            setattr(call, "_kame_end_reason", _end_reason(call, error))
        except Exception:  # pragma: no cover
            pass
        try:
            call_id = getattr(call, "_kame_call_id", "")
            # 1.9.0.8: check and set under one lock, so two threads ending one call write one row (STATE item 3)
            with _CLOSE_ROW_LOCK:
                if not call_id or getattr(call, "_kame_closed", False):
                    return
                setattr(call, "_kame_closed", True)
            try:
                stopped = bool(call.cancelled())
            except Exception:
                stopped = False
            if stopped or error is None or isinstance(error, (InterruptedError, GeneratorExit)):
                outcome = "cancelled"
            elif isinstance(error, KamePoolResting):
                outcome = "handed_over"
            elif isinstance(error, KameAuxStopped) or "max_total_wait_seconds" in str(error):
                outcome = "gave_up"
            else:
                outcome = "raised"
            timings.record(
                identity=str(getattr(call, "identity", "") or ""),
                outcome=outcome,
                call_id=call_id,
                record_type="close",
                channel=getattr(call, "channel", "main"),
                task=str(getattr(call, "task", "") or ""),
            )
        except Exception:  # pragma: no cover - a record must never break the way out
            logger.debug("kame: could not write the closing row", exc_info=True)

    def complete(self, call: "Call") -> Any:
        """A non-streaming request, on as many keys as it takes."""
        _inflight_start(call)
        try:
            for item in self._drive(call, stream=False):
                if isinstance(item, _Done):
                    return call.wire.result(item.value)
        except Exception as error:
            self._close_row(call, error)          # 1.9.0.2 (H5)
            self._note_failed(call, error)
            raise
        finally:
            _inflight_end(call)
        raise RuntimeError("kame: the transport ended without an answer")  # pragma: no cover

    def stream(self, call: "Call") -> Iterator[Any]:
        """A streaming request. Yields provider chunks, plus keep-alives while it waits.

        On the Messages and Responses wires the chunks are that wire's own
        events (``wires``): the carousel decides on views of them, and the wire
        hands Hermes what it expects.
        """
        return call.wire.emit(self._views(call))

    def _views(self, call: "Call") -> Iterator[Any]:
        _inflight_start(call)
        delivered = False
        try:
            for item in self._drive(call, stream=True):
                if isinstance(item, _Done):
                    return
                if item is _KEEPALIVE:
                    yield keepalive_chunk()
                    continue
                delivered = True
                yield item
        except GeneratorExit:
            # 1.9.0.2 (H5): Hermes stopped reading before anything reached the screen (Stop, a new
            # message) - a cancel. Once a chunk was delivered the reader had an answer; no row.
            if not delivered:
                self._close_row(call, None)
            raise
        except Exception as error:
            self._close_row(call, error)          # 1.9.0.2 (H5)
            self._note_failed(call, error)
            raise
        finally:
            _inflight_end(call)

    def _plain(self, call: "Call", stream: bool) -> Iterator[Any]:
        """No key to choose: the request goes out exactly as Hermes built it."""
        client = call.client_for("", 1)
        if not stream:
            yield _Done(call.wire.create(client, call.kwargs))
            return
        for chunk in call.wire.open(client, call.kwargs, call):
            yield chunk
        yield _Done(None)


    def _drive(self, call: "Call", *, stream: bool) -> Iterator[Any]:
        """One API call, decided by the core and walked inside KAME (1.9.0.7, H5/H6: ``_drive_walk``)."""
        yield from self._drive_walk(call, stream=stream)

    # -- 1.9.0.7 (H5, H6): the walk ------------------------------------------

    def _drive_walk(self, call: "Call", *, stream: bool) -> Iterator[Any]:
        """One API call, decided by the core (``core.decide``) and walked inside KAME (``core.walk``).

        What stays from ``_drive``: the keys and the setup, the call id, a background job's budget, the answer as
        the user has seen it and the stitch / resume loop for a stream that breaks after text, a tool call cut in
        flight, empty answers, the rows, events and the live line. What is new: which model and key each request
        goes to, the legs beside it, and what a refusal does are the core's; Hermes is never handed a reply to walk
        for an entry KAME serves."""
        from .core.walk import Walk, WalkRaise

        try:
            keys = call.keys()
        except Exception:
            logger.debug("kame: could not read the keys for this call", exc_info=True)
            keys = []
        self._origin_of(call)
        if not keys:
            yield from self._plain(call, stream)
            return

        identity = call.identity
        label = identity
        started = time.monotonic()
        call_id = f"{os.getpid()}-{time.time_ns()}"
        if getattr(call, "channel", "main") == "main":
            chats.CHATS.carried(identity)            # 1.9.1.8: KAME writes this one's rows, not Hermes' hooks
            try:
                _voice.note_user_text((call.kwargs or {}).get("messages"))      # H12: the language, never the text
            except Exception:  # pragma: no cover
                logger.debug("kame: could not note the chat's language", exc_info=True)
        try:
            setattr(call, "_kame_call_id", call_id)
            setattr(call, "_kame_started", started)
            if (call.kwargs or {}).get("model"):
                setattr(call, "_kame_home_model", (call.kwargs or {}).get("model"))
        except Exception:  # pragma: no cover - a test double without attributes
            pass
        self.calls += 1
        self.last_call_at = time.time()
        try:
            outside = sorted(fingerprint(key) for key in keys if not call.entry_id(key))
            if outside:
                self.keys_outside_the_pool[identity] = outside
            else:
                self.keys_outside_the_pool.pop(identity, None)
        except Exception:  # pragma: no cover
            logger.debug("kame: could not note the keys outside the pool", exc_info=True)

        attempt = 0
        empty_budget = EMPTY_RETRY_BUDGET
        empty_counts: Dict[str, int] = {}
        seen = ""
        resumes = 0
        resume_budget = self._resume_budget(call.kwargs, call.wire) if stream else 0
        budget_label = resume_budget if resume_budget is not None else "ongoing"
        stalled: set = set()
        tool_cut_keys: set = set()
        replay_tool_request = False
        try:
            from .core.pacing import PACER as _pacer
        except Exception:  # pragma: no cover
            _pacer = None  # type: ignore[assignment]

        # 1.8.2.9 (decisions/0032 A3/A4): a background job (channel "secondary") has a budget; the chat has none.
        aux: Optional[Any] = None
        if getattr(call, "channel", "main") != "main" and not aux_budget.unbounded():
            aux = aux_budget.budget_for(
                str(getattr(call, "task", "") or ""), bool(getattr(call, "task_known", False)),
                (call.kwargs or {}).get("timeout"), settings.total_wait_bound())
        walk: Any = None

        def aux_stop(why: str) -> BaseException:
            task = str(getattr(call, "task", "") or "")
            self._aux_memo[(identity, aux.klass)] = time.time() + aux_budget.MEMO_S
            self._aux_stopped[task or "?"] = self._aux_stopped.get(task or "?", 0) + 1
            _emit(call, "gave_up", identity=identity,
                  reason=f"background job {task or 'unnamed'} stopped: {why} - Hermes decides what is next")
            _show(self, call, None)
            try:
                _walk = _AUX_WALK.get()
                if (_walk is not None and _walk[0] == task and _walk[2] == self._walk_token
                        and 0.0 <= time.monotonic() - _walk[1] <= WALK_WINDOW_S):
                    return KameAuxStopped(aux_budget.lane_message(task, model_label(identity)))
                _AUX_WALK.set((task, time.monotonic(), self._walk_token))
            except Exception:  # pragma: no cover
                logger.debug("kame: could not read the host's walk", exc_info=True)
            return KameAuxTimeout(aux_budget.stop_message(
                task, model_label(identity), walk.requests if walk is not None else 0, time.monotonic() - started))

        if aux is not None and self._aux_hop_under_never(call, identity):
            _never_task = str(getattr(call, "task", "") or "")
            self._aux_stopped[_never_task or "?"] = self._aux_stopped.get(_never_task or "?", 0) + 1
            _emit(call, "gave_up", identity=identity,
                  reason=f"background job {_never_task or 'unnamed'} not sent to {model_label(identity)}: "
                         '"Never" keeps background jobs on your model')
            _show(self, call, None)
            raise KameAuxStopped(aux_budget.never_message(_never_task, model_label(identity)))
        if aux is not None and time.time() < self._aux_memo.get((identity, aux.klass), 0.0):
            raise aux_stop("it was stopped a moment ago")      # 1.8.2.9 A3: Hermes' own retry costs nothing
        _off_why = self._lane_stop_reason(call, identity, aux)
        if _off_why:
            _lane_task = str(getattr(call, "task", "") or "")
            self._aux_stopped[_lane_task or "?"] = self._aux_stopped.get(_lane_task or "?", 0) + 1
            _emit(call, "gave_up", identity=identity,
                  reason=f"background job {_lane_task or 'unnamed'} not sent to {model_label(identity)}: {_off_why}")
            _show(self, call, None)
            raise KameAuxStopped(aux_budget.lane_message(_lane_task, model_label(identity)))
        if aux is not None:
            self._note_aux_request(call, identity)

        total_cap = settings.total_wait_bound()
        bound = total_cap if total_cap > 0 else None
        if aux is not None:
            # H10: a background job's budget is the core's deadline too - a leg that hangs or a wait never runs past
            # it (1.8.2.9 A3/A4, unchanged)
            bound = min(bound, aux.total_s) if bound is not None else aux.total_s
        walk = Walk(self, call, stream=stream, identity=identity, keys=list(keys),
                    max_wait_s=bound,
                    aux=(aux.klass if aux is not None else None),
                    aux_filter=self._aux_filter(call, aux) if aux is not None else None)

        if aux is not None and not stream:
            # one attempt cannot outlive the job's total (1.8.2.9), nor a cosmetic try its share (1.9.0.2 H10): a NEW
            # dict, Hermes' own is never touched
            walk.request_bound = lambda e: self._aux_try_bound(call, aux, started, walk, e)

        def before_send() -> None:
            """A background job's own budget, checked before each request (H10 keeps it)."""
            if aux is None or seen:
                return
            if walk.requests >= aux.max_requests:
                raise aux_stop(f"it used its {aux.max_requests} requests")
            if time.monotonic() - started >= aux.total_s:
                raise aux_stop("it used its time")

        foreign = self._foreign_hand_over_check(call, walk)
        waited_until: List[Optional[float]] = [None]

        def hand_over() -> Optional[BaseException]:
            """Asked before the walk waits with nothing in flight: a background job never waits on a busy, resting or
            spent list when it is cosmetic, nor past its budget when it is important (1.8.2.9 A3/A4); a chat reply
            may go to an entry only Hermes can serve (H7)."""
            if getattr(walk, "wait_why", "") in _BLOCKED_WHYS and walk.wait_until != waited_until[0]:
                waited_until[0] = walk.wait_until
                self.waits += 1                     # 1.9.0.7: a wait for a blocked list is counted, as 1.9.0.6 did
            if aux is None and getattr(walk, "wait_why", "") in _BLOCKED_WHYS:
                try:
                    from . import state as _state

                    _state.note_blocking(walk.cands, walk.cs.conv, walk.ledger)    # H11: the panel says what holds it
                    _eta = max(0.0, walk.wait_until - walk.clock()) if walk.wait_until is not None else None
                    if walk.wait_why == "lock" and _eta is not None:                # H13: the live line says so too
                        _show(self, call, {"kind": "locked", "identity": identity, "model": model_label(identity),
                                           "eta_s": _eta, "started_at": time.time() - (time.monotonic() - started)})
                    elif walk.wait_why != "lock":
                        # 1.8.3.1 D2: nothing of the list can be asked now - the line says it waits, and how long
                        _show(self, call, {"kind": "waiting", "identity": identity,
                                           "model": model_label(identity), "eta_s": _eta,
                                           "started_at": time.time() - (time.monotonic() - started)})
                        self._say_blocked_wait(call, identity, list(keys), _eta)     # and Hermes' status row
                except Exception:  # pragma: no cover - a readout
                    logger.debug("kame: could not note what blocks the reply", exc_info=True)
            if aux is not None and not seen:
                why = str(getattr(walk, "wait_why", "") or "")
                until = getattr(walk, "wait_until", None)
                if not aux.may_wait and why not in ("copy_gap", "legs"):
                    return aux_stop("its models are busy or resting")
                if until is not None and until - started >= aux.total_s:
                    return aux_stop("the wait is longer than its time")
                return None
            return foreign() if foreign is not None else None

        last_error: Optional[BaseException] = None

        def host_timer() -> bool:
            """H6: the stop on a non-streaming call is Hermes' stale timer (its first cancel at the budget)."""
            try:
                return (not stream) and bool(call.host_stale_cancel(started))                     if hasattr(call, "host_stale_cancel") else False
            except Exception:
                return False

        while True:
            attempt += 1
            if call.cancelled() and not host_timer():
                if seen:
                    self.mid_stream_cuts += 1
                    raise call.cut(last_error)
                raise last_error if last_error is not None else call.cancel_error()

            progress = _Progress()
            attempt_started = time.monotonic()
            request = call.kwargs
            stitcher = others = None
            if seen:
                resumed = call.kwargs if replay_tool_request else _resume_kwargs(
                    call.kwargs, seen, _prefill_refused(identity))
                if not replay_tool_request:         # 1.9.1.9: another model goes on from a user turn, a shape each one takes
                    others = _resume_kwargs(call.kwargs, seen, True)
                if resumed is not None:
                    request = resumed
                    stitcher = _ReplayStitcher(seen) if replay_tool_request else stitch.Stitcher(seen)
            shown = ""
            held_tools: List[Any] = []
            saw_tools = False
            finished = False
            answered_with_text = False
            result: Any = None
            key = ""
            _call_started = attempt_started
            seen_entry = walk.won.entry if (seen and walk.won is not None) else None
            try:
                if not stream:
                    result, key, _call_started, won = self._walk_once(call, walk, request, attempt,
                                                                      hand_over=hand_over, before_send=before_send)
                    progress.meter(result)                        # 1.9.1.1 K4
                    if won.ident != identity:
                        identity = label = won.ident
                        call.kwargs = dict(call.kwargs, model=won.model)
                else:
                    raw, key, _call_started, won = yield from walk.race(
                        request, progress, attempt, seen_entry=seen_entry, hand_over=hand_over,
                        before_send=before_send, others_request=others)
                    if won.ident != identity:
                        identity = label = won.ident
                        call.kwargs = dict(call.kwargs, model=won.model)
                    try:
                        for chunk in raw:
                            if call.cancelled():
                                if seen or shown:
                                    self.mid_stream_cuts += 1
                                raise call.cancel_error()
                            choices = getattr(chunk, "choices", None) or []
                            progress.meter(chunk)                 # 1.9.1.1 K4
                            if not choices:
                                progress.stir()
                                yield chunk
                                continue
                            choice = choices[0]
                            delta = getattr(choice, "delta", None)
                            text = getattr(delta, "content", None) if delta is not None else None
                            tools = getattr(delta, "tool_calls", None) if delta is not None else None
                            reason = getattr(choice, "finish_reason", None)
                            if tools:
                                progress.stir()
                                saw_tools = True
                                held_tools.append(chunk)
                                if reason:
                                    finished = True
                                    tail = yield from self._flush(stitcher, held_tools, progress)
                                    shown += tail
                                continue
                            if isinstance(text, str) and text:
                                progress.touch()
                                answered_with_text = True
                                original = text
                                if stitcher is not None:
                                    text = stitcher.feed(text)
                                if reason and (held_tools or stitcher is not None):
                                    if text:
                                        shown += text
                                        yield _clone_chunk(chunk, content=text, finish=None)
                                    finished = True
                                    tail = yield from self._flush(stitcher, held_tools, progress)
                                    shown += tail
                                    yield _finish_only(chunk, reason)
                                    continue
                                if text:
                                    shown += text
                                    yield chunk if text == original else _clone_chunk(chunk, content=text)
                                elif reason:
                                    yield _clone_chunk(chunk, content="")
                                if reason:
                                    finished = True
                                continue
                            if reason:
                                finished = True
                                tail = yield from self._flush(stitcher, held_tools, progress)
                                shown += tail
                                yield chunk
                                continue
                            progress.stir()
                            yield chunk
                        if held_tools and not finished:
                            raise _ToolCallLeftOpen("the stream ended inside a tool call")
                    finally:
                        _close_quietly(raw)
            except _CONTROL_FLOW:
                raise
            except KamePoolResting:
                raise
            except (KameAuxStopped, KameAuxTimeout):
                raise
            except WalkRaise as ended:
                # the core ended the reply: every candidate refused the request itself, the user's stop, or the
                # user's own max_total_wait_seconds. Never a capacity refusal (those are waited or walked).
                if seen and stitcher is not None and ended.why not in ("user_stop", "max_wait"):
                    # 1.1.2: a provider that will not continue from a prefill refused the continuation's SHAPE, not
                    # the request: learn it once and ask again in a user turn (not counted as a resume)
                    said = f"{getattr(ended.error, 'message', '') or ''} {ended.error}"
                    if stitch.refuses_prefill(said) and identity not in _NO_PREFILL:
                        _NO_PREFILL.add(identity)
                        _emit(call, "stitch", identity=identity, key=fingerprint(key) if key else "",
                              reason="this provider will not continue from a prefill; asking in a user turn",
                              code=ended.status)
                        walk.forget_request_refusals()
                        continue
                if seen:
                    self.mid_stream_cuts += 1
                    raise call.cut(ended.error)
                if ended.why == "max_wait" and aux is not None:
                    raise aux_stop("it used its time")
                if ended.why == "max_wait":
                    self.surfaced += 1
                    self._surface(call, identity, "stopped waiting - past your Stop waiting time", exc=ended.error,
                                  code=ended.status)
                    raise ended.error
                if ended.why == "user_stop":
                    raise ended.error
                self.surfaced += 1
                _refused = bool(getattr(call, "_kame_refused_request", False))
                _emit(call, "surfaced", identity=ended.identity or identity, reason="request" if _refused else
                      (ended.kind or "refused"), code=ended.status,
                      detail=host_text.without_advice(str(ended.error)), error_type=type(ended.error).__name__)
                self._say_refused(call, ended, identity, _refused)
                raise ended.error
            except BaseException as exc:  # noqa: BLE001 - a failure after the win, while the answer is read
                last_error = exc
                if stitcher is not None:
                    try:
                        tail = stitcher.flush(cut=True)
                    except Exception:  # pragma: no cover
                        tail = ""
                    if tail:
                        shown += tail
                        yield _text_chunk(tail)
                seen += shown
                if held_tools:
                    first_time = key not in tool_cut_keys
                    tool_cut_keys.add(key)
                    unasked = any(k and k not in tool_cut_keys for k in keys)
                    if not unasked and len({k for k in keys if k}) == 1:
                        unasked = True      # 1.9.0.6 (C17): one key - asked once more
                    self.stream_drops += 1
                    rested = _rest_unless_it_is_the_only_one(self.engine, identity, keys, key, DROP_REST_S, "timeout")
                    # 1.9.0.9 (owner point 101): this attempt's calls.jsonl row, as every failure has one (without it
                    # his 51 s stalled tool call read as time with no request open)
                    self._failure_row(call, identity, key, attempt, ("rotate", "tool_call_cut", None), _call_started,
                                      progress, len(seen), call_id)
                    if first_time and unasked:
                        replay_tool_request = True
                        self.tool_call_retries += 1
                        _emit(call, "stream_drop", identity=identity, key=fingerprint(key),
                              reason="the stream stopped inside a tool call — retrying on another key",
                              seconds=rested or None)
                        self.rotations += 1
                        continue
                    self.tool_call_cuts += 1
                    named = ", ".join(_tool_names(held_tools)[:3])
                    _emit(call, "stream_drop", identity=identity, key=fingerprint(key),
                          reason=(f"the stream stopped inside a tool call ({named})" if named
                                  else "the stream stopped inside a tool call"), seconds=rested or None)
                    _show(self, call, None)
                    for chunk in held_tools:
                        yield chunk
                    held_tools.clear()
                    if isinstance(exc, _ToolCallLeftOpen):
                        yield _Done(None)
                        return
                    raise host_text.take_off_the_advice(exc)

                can_stitch = bool(seen) and (resume_budget is None or resumes < resume_budget)
                verdict, kind, status = self._on_failure(
                    identity, key, exc, label, attempt, progress.any or bool(seen), can_stitch, call=call,
                    credential_id=counted_as(call.entry(key), key))
                if not seen and walk.won is not None:
                    # nothing reached the screen: the core learns the refusal and the next step walks on
                    walk.refused(walk.won, key, exc, attempt, streamed=progress.any, first_byte=progress.any,
                                 started=_call_started, read=(verdict, kind, status))      # counts the rotation
                    continue
                # text is on screen: the walk saw no refusal, so the row of this attempt is written here (1.9.0.6
                # wrote one for every failure; turns_db reads the cut after text from it)
                self._failure_row(call, identity, key, attempt, (verdict, kind, status), _call_started, progress,
                                  len(seen), call_id)        # ``seen`` already holds this attempt's text
                if verdict == "raise" and stitcher is not None:
                    said = f"{getattr(exc, 'message', '') or ''} {exc}"
                    if stitch.refuses_prefill(said) and identity not in _NO_PREFILL:
                        _NO_PREFILL.add(identity)
                        _emit(call, "stitch", identity=identity, key=fingerprint(key),
                              reason="this provider will not continue from a prefill; asking in a user turn",
                              code=status)
                        continue
                if verdict == "raise" and seen:
                    self.mid_stream_cuts += 1
                    _show(self, call, None)
                    raise call.cut(exc)
                if verdict == "raise":
                    self.surfaced += 1
                    _emit(call, "surfaced", identity=identity, key=fingerprint(key), reason=kind or "refused",
                          code=status, detail=host_text.without_advice(str(exc)), error_type=type(exc).__name__)
                    raise host_text.take_off_the_advice(exc)
                if shown:
                    stalled.clear()
                elif key in stalled:
                    self.mid_stream_cuts += 1
                    _show(self, call, None)
                    raise call.cut(exc)
                else:
                    stalled.add(key)
                resumes += 1
                self.resumes += 1
                self.rotations += 1
                continue

            if stream and not finished:
                if stitcher is not None:
                    tail = stitcher.flush(cut=True)
                    if tail:
                        shown += tail
                        yield _text_chunk(tail)
                if not answered_with_text and not shown and not seen:
                    if empty_budget > 0:
                        empty_budget -= 1
                        empty_counts[key] = empty_counts.get(key, 0) + 1
                        if empty_counts[key] >= 2:
                            self.engine.mark(identity, key, False, EMPTY_REST_S, "other")
                        logger.info("kame: %s %s ended the stream with nothing (%d) — next model",
                                    label, fingerprint(key), empty_counts[key])
                        walk.empty(walk.won, key)          # 1.9.1.1 K1: the next model, this one held behind
                        self.rotations += 1
                        continue
                    self.engine.mark(identity, key, True)
                    self._learn_latency(call, identity, key, stream=True, started=_call_started, progress=progress,
                                        late=walk.won_late)
                    if _pacer:
                        _pacer.stamp(identity, key)
                    _show(self, call, None)
                    yield _Done(None)
                    return
                self.stream_drops += 1
                before = len(seen)
                seen += shown
                if len(seen) > before:
                    stalled.clear()
                    going_in_circles = False
                else:
                    going_in_circles = key in stalled
                    stalled.add(key)
                _emit(call, "stream_drop", identity=identity, key=fingerprint(key),
                      reason="the provider closed the stream mid-answer")
                if seen and not going_in_circles and (resume_budget is None or resumes < resume_budget):
                    resumes += 1
                    self.resumes += 1
                    _rest_unless_it_is_the_only_one(self.engine, identity, keys, key, DROP_REST_S, "timeout")
                    _emit(call, "stitch", identity=identity, key=fingerprint(key),
                          reason=f"continuing the answer on another key ({resumes}/{budget_label})")
                    _show(self, call, {"kind": "stitching", "identity": identity, "model": model_label(identity),
                                       "resume": resumes, "budget": resume_budget, "characters": len(seen)})
                    self.rotations += 1
                    continue
                self.mid_stream_cuts += 1
                self.engine.mark(identity, key, True)
                self._learn_latency(call, identity, key, stream=True, started=_call_started, progress=progress,
                                    late=walk.won_late)
                if seen:
                    self._note_reply_facts(call, walk.requests, resumes, 0.0, walk.copies)
                    self._after_answer(call, identity, progress)
                if _pacer:
                    _pacer.stamp(identity, key)
                _show(self, call, None)
                yield _Done(None)
                return

            if not stream and empty_budget > 0 and _result_is_empty(result):
                empty_budget -= 1
                empty_counts[key] = empty_counts.get(key, 0) + 1
                if empty_counts[key] >= 2:
                    self.engine.mark(identity, key, False, EMPTY_REST_S, "other")
                walk.empty(walk.won, key)                  # 1.9.1.1 K1
                self.rotations += 1
                continue
            if stream and not answered_with_text and not saw_tools and not shown and empty_budget > 0 and not seen:
                empty_budget -= 1
                empty_counts[key] = empty_counts.get(key, 0) + 1
                if empty_counts[key] >= 2:
                    self.engine.mark(identity, key, False, EMPTY_REST_S, "other")
                walk.empty(walk.won, key)                  # 1.9.1.1 K1
                self.rotations += 1
                continue

            if seen:
                self.stitched += 1
                _emit(call, "stitch", identity=identity, key=fingerprint(key),
                      reason="the cut answer was completed and joined")
            timings.record(
                identity=identity, key_fingerprint=fingerprint(key), attempt=attempt, outcome="answered",
                started_at=_call_started, ended_at=time.monotonic(), first_sign_at=progress.first_sign_at,
                first_text_at=progress.first_text_at, waited_before_s=_call_started - started,
                pool_waited_before_s=0.0, call_id=call_id, chars_seen=len(seen) + len(shown),
                channel=getattr(call, "channel", "main"), task=str(getattr(call, "task", "") or ""),
                usage=progress.usage, **walk.won_row_fields(fingerprint(key)))
            try:
                with _CLOSE_ROW_LOCK:
                    setattr(call, "_kame_closed", True)
            except Exception:  # pragma: no cover
                pass
            self.engine.mark(identity, key, True)
            self._learn_latency(call, identity, key, stream=stream, started=_call_started, progress=progress,
                                late=walk.won_late)
            if _pacer:
                _pacer.stamp(identity, key)
            carried = (bool(answered_with_text or saw_tools or shown or seen) if stream
                       else not _result_is_empty(result))
            if carried:
                if aux is not None:
                    self._aux_recent.pop(str(getattr(call, "task", "") or ""), None)
                self._note_reply_facts(call, walk.requests, resumes, 0.0, walk.copies)
                self._after_answer(call, identity, progress)
                try:
                    runtime.note_answered(call.provider, identity, counted_as(call.entry(key), key))
                except Exception:  # pragma: no cover
                    logger.debug("kame: could not record the answer in the journal", exc_info=True)
            recap = self._storm.ended(time.monotonic())
            if recap:
                logger.warning("kame: %s %s", label, recap)
            if walk.requests > 1:
                self.recovered += 1
                _emit(call, "recovery", identity=identity, key=fingerprint(key),
                      reason=f"answered on request {walk.requests}", seconds=time.monotonic() - started)
            else:
                first = progress.first_text_at or progress.first_sign_at
                _by = getattr(call, "_kame_answered_by", None)
                _emit(call, "answered", identity=_by or identity, key=fingerprint(key),
                      reason=(f"first word after {format_duration(first - _call_started)}"
                              if first else ("tool call" if saw_tools else "answered"))
                      + _stood_in_for(call, identity, _by),
                      seconds=time.monotonic() - started)
            _show(self, call, None)
            yield _Done(result)
            return

    def _walk_once(self, call: "Call", walk: Any, request: Any, attempt: int, *, hand_over: Any,
                   before_send: Any) -> Tuple[Any, str, float, Any]:
        """H6: a non-streaming call through the walk (``Walk.once``), inside the budget Hermes gave it.

        Hermes' stale timer aborts a non-streaming request by calling KAME's own ``cancel()``
        (``client_lifecycle._abort_request_slot_client``). The FIRST cancel at ``start + budget`` (plus or minus
        ``facade.STALE_CANCEL_SLACK_S``) is that timer: the legs keep running and the answer is returned when one
        lands - Hermes' inline path returns a response that completed after its timer fired
        (``chat_completion_helpers.direct_api_call``). Any other cancel is the user's stop. On Hermes' worker path
        the caller is gone after its 2 s join and Hermes asks the same request again: the paid legs of the first call
        are parked for ``ORPHAN_S`` and that retry adopts their answer instead of sending new requests. Each leg reads
        up to KAME's leg ceiling, never Hermes' budget (no lone cut, L7)."""
        from .core import decide as _decide

        started = float(getattr(call, "_kame_started", time.monotonic()) or time.monotonic())
        key = (walk.cs.conv, _payload_fp(request))
        adopted = _ORPHANS.adopt(key, call)
        if adopted is not None:
            return adopted
        parked: Dict[str, Any] = {}

        def host_cancel() -> bool:
            try:
                is_timer = bool(call.host_stale_cancel(started)) if hasattr(call, "host_stale_cancel") else False
            except Exception:
                is_timer = False
            if is_timer and not parked:
                parked["slot"] = _ORPHANS.park(key)
                _emit(call, "wait", identity=walk.home_ident,
                      reason="Hermes' own timer reached this request's budget - KAME keeps its requests and "
                             "answers when one lands")
            return is_timer

        legs_request = dict(request)
        legs_request["timeout"] = float(_decide.LEG_CEILING_MIN_S)
        try:
            got = walk.once(legs_request, attempt, create=lambda client, kwargs: call.wire.create(client, kwargs),
                            is_empty=_result_is_empty, host_cancel=host_cancel, hand_over=hand_over,
                            before_send=before_send)
        except BaseException:
            if parked:
                _ORPHANS.fail(key, parked["slot"])
            raise
        if parked:
            _ORPHANS.answer(key, parked["slot"], got)
        return got

    def _chat_buckets(self, ldg: Any) -> set:
        """1.9.0.7 (H10): the quota buckets of the chat's list (the main model and every fallback entry), as the
        decision core's ledger names them (a model that counts on another's day is in that model's bucket). 1.9.1.8: and
        the models picked in the chats in use, which the background jobs did not keep off."""
        from .core import fallback_chain

        primary, chain = fallback_chain.read()
        heads = {primary, *chats.CHATS.recent()}
        return {ldg.bucket_of(str(e).lower()) for e in (*heads, *(chain or ())) if e}

    def _aux_filter(self, call: "Call", aux: Any) -> Any:
        """1.9.0.7 (H10): the candidates of a background job, before the core ranks them. ``None``: every entry.

        * compression never changes model (0025 D6): its own model only;
        * a cosmetic job (titles) on a model off the chat's quota buckets: its own model plus entries whose bucket
          is not the chat's (the core may add one leg on another key of its own model);
        * a cosmetic job whose own model IS on a chat bucket keeps 1.9.0.6's walk (decisions/0037 C18: a free
          sibling answers it) - unless it is Hermes' own fallback hop, which ``_aux_off_lane`` stops before any
          request;
        * an important job (vision, memory, documents): its own model first, then entries off the chat's
          buckets, then chat-bucket entries whose day is at least ``AUX_CHAT_SPARE`` left (or unknown)."""
        try:
            from .core import fallback_chain

            task = str(getattr(call, "task", "") or "").strip().lower()
            own = str(getattr(call, "identity", "") or "").strip().lower()
            klass = str(getattr(aux, "klass", "important") or "important")
            ldg = self.ledger_store.ledger()
            chat = self._chat_buckets(ldg)
        except Exception:
            logger.debug("kame: could not read the chat's buckets", exc_info=True)
            return None

        def bucket(e: Any) -> str:
            return ldg.bucket_of(e.entry)

        def spare_ok(e: Any) -> bool:
            try:
                spare = ldg.spare(bucket(e), [fingerprint(k) for k in e.keys if k])
            except Exception:
                return False
            return spare is None or spare >= AUX_CHAT_SPARE

        def keep(entries: List[Any]) -> List[Any]:
            if not entries:
                return entries
            mine = next((e for e in entries if fallback_chain._same(own, e.entry)
                         or str(e.ident).lower() == own), entries[0])
            rest = [e for e in entries if e is not mine]
            if task == "compression":
                return [mine]
            off_chat = [e for e in rest if bucket(e) not in chat]
            if klass == "cosmetic":
                if bucket(mine) in chat:
                    return entries
                return [mine] + off_chat
            return [mine] + off_chat + [e for e in rest if bucket(e) in chat and spare_ok(e)]

        return keep

    def _aux_off_lane(self, call: "Call", identity: str, aux: Any) -> bool:
        """1.9.0.7 (H10): a cosmetic job that reached a model of the chat's quota buckets through Hermes' own
        auxiliary fallback - the task is pinned to another model in Hermes' config, or (not pinned) the previous
        request of the same task went to another model less than ``_AUX_HOP_WINDOW_S`` ago. It is stopped before
        any request (owner's log: 12 title timeouts and 32 refusals spent on the chat's models). False whenever
        anything is unknown (fail open)."""
        try:
            if getattr(aux, "klass", "") != "cosmetic":
                return False
            from .core import fallback_chain

            task = str(getattr(call, "task", "") or "").strip()
            if not task:
                return False
            ident = str(identity or "").strip().lower()
            from . import lanes

            if lanes.lane_of(task) and any(fallback_chain._same(ident, e) for e in lanes.secondary_list(task)):
                return False        # 1.9.0.9: the user wrote this model in the job's own list
            ldg = self.ledger_store.ledger()
            if ldg.bucket_of(ident) not in self._chat_buckets(ldg):
                return False
            pin = fallback_chain.auxiliary_model(task)
            if pin is None:
                return False
            if pin:
                return not lanes.is_pin(ident, pin)      # 1.9.0.9: the pin names a model, the identity adds a region
            earlier = self._aux_recent.get(task)
            if not earlier or time.monotonic() - earlier[1] >= _AUX_HOP_WINDOW_S:
                return False
            return not fallback_chain._same(ident, earlier[0])
        except Exception:
            return False

    def _lane_stop_reason(self, call: "Call", identity: str, aux: Any) -> str:
        """Why a background call must not be sent to ``identity`` ("" = it may): H10's chat buckets (1.9.0.7), or
        1.9.0.9 (RULES P17) a task with a model of its own that Hermes' own auxiliary fallback moved outside its lane
        (the main model, the main list) - stopped before any request, for any job."""
        if aux is not None and self._aux_off_lane(call, identity, aux):
            return "its keys are kept for your chat"
        if getattr(call, "channel", "main") != "main" and self._off_own_lane(call, identity):
            return "it is not in this job's own fallback list"
        return ""

    def _off_own_lane(self, call: "Call", identity: str) -> bool:
        """1.9.0.9 (RULES P17): a background task that has a model of its own (``auxiliary.<task>``) asked on a model
        that is neither that model nor in its own list. False whenever anything is unknown (fail open)."""
        try:
            from . import lanes

            task = str(getattr(call, "task", "") or "").strip()
            if not task or not lanes.lane_of(task):
                return False
            return not lanes.in_lane(task, identity)
        except Exception:
            return False

    def _foreign_hand_over_check(self, call: "Call", walk: Any) -> Any:
        """1.9.0.7 (H7): the hand-over to an entry only Hermes can serve - the only one left.

        Returns a function the walk asks while it waits with no leg open; it gives a ``KamePoolResting`` to raise
        (Hermes then switches to that entry and posts its own notice, as the catalog reviewer asked), or ``None``.
        All must hold: no entry KAME serves is usable before ``now + FOREIGN_HANDOVER_S`` (``decide.blocking``); an
        entry KAME cannot serve (``foreign``: OAuth, an external process, a local model, another wire) comes after
        Hermes' position; nothing is on the screen; and Hermes' switches for this answer are not spent
        (``switch_budget``, one process-wide key, at most the configured limit minus one). A background job is
        never handed over (its own budget rules it)."""
        if getattr(call, "channel", "main") != "main":
            return None
        position = str(getattr(call, "identity", "") or "")

        def check() -> Optional[BaseException]:
            try:
                from .core import decide as _decide

                if walk.cs.seen:
                    return None
                foreign = [e for e in self._hermes_later(call, position)
                           if e not in walk.entries or not walk.entries[e].servable]
                if not foreign:
                    return None
                now = walk.clock()
                block = _decide.blocking(walk.cands, walk.ledger, walk.cs.conv, now)
                if block is None:
                    walk._kame_blocked_since = None
                    return None
                # STATE 73: busy models are asked again within RETRY_CAP_S, so "nothing usable for the next 60 s" no longer
                # happens in a storm; the hand-over goes after FOREIGN_HANDOVER_S of being blocked (retries included)
                since = getattr(walk, "_kame_blocked_since", None)
                if since is None:
                    walk._kame_blocked_since = since = now
                ahead = min(FOREIGN_HANDOVER_S, float(getattr(_decide, "RETRY_CAP_S", FOREIGN_HANDOVER_S)))
                # a retry due AT the cap is the retry schedule, not a long block: every model refused in the same
                # instant (decisions/0003 lets the walk hop with no gap) put the soonest retry at exactly now + cap
                if block.until <= now + ahead and now - since < FOREIGN_HANDOVER_S:
                    return None
                if not switch_budget.may_hand_over(""):
                    return None
                switch_budget.note_switch("")
                self.handed_over += 1
                target = foreign[0]
                try:    # the call Hermes makes on that entry is the same reply (its origin stays this one's)
                    origin = self._origin_of(call, position)
                    for entry in foreign:
                        self._walk_permits[_pkey(entry)] = (time.time() + _WALK_PERMIT_S, origin)
                except Exception:
                    pass
                eta = max(0.0, block.until - now)
                why = {"lock": "Google is refusing repeated copies of this conversation",
                       "busy": "every model KAME can ask is overloaded",
                       "day": "today's free quota is used", "rests": "every key is resting"}.get(block.kind,
                                                                                            "nothing can answer")
                _emit(call, "handover", identity=walk.home_ident,
                      reason=f"{why} (back in {format_duration(eta)}) -> Hermes answers with {target}", seconds=eta)
                return KamePoolResting(f"KAME: {why} (back in {format_duration(eta)})", time.time() + eta)
            except Exception:  # a readout must never break a call
                logger.debug("kame: could not decide on a hand-over", exc_info=True)
                return None
        return check

    # -- 1.8.2.4: latency learning ------------------------------------------

    def _learn_latency(self, call: "Call", identity: str, key: str, stream: bool, *,
                       started: float, progress: "_Progress", late: float = 0.0) -> None:
        """Teach the latency tracker and the hedge thresholds one answered call.

        What is measured is what each consumer means by latency:

        * a **stream** is timed to its first sign of an answer (first text, or
          the first chunk at all) — how long the user waited to see it start.
          1.8.2.3 recorded the whole stream under the "first token" bucket,
          so a key that served a long answer looked slow in the tiebreak;
        * a **non-stream** call is timed whole, because the whole answer is
          the first thing the caller sees.

        A stream that never showed a sign teaches nothing — there is no first
        token to time.

        ``late`` (1.9.1.5): the winner was a copy sent this long after the request it copies. The
        key is judged by its own time, the model by the wait the reply had: a copy sent at 8 s that
        speaks at 9 is not a model with a 1 s first word.
        """
        if not started:
            return
        try:
            from .core.hedging import HEDGE_TRACKER as _hedge, reasoning_model as _is_reasoning
            from .core.latency import LATENCY as _lat
        except Exception:  # pragma: no cover — the modules ship with the plugin
            return
        if stream:
            first = progress.first_text_at or progress.first_sign_at
            if not first:
                return
            sample = first - started
        else:
            sample = time.monotonic() - started
        try:
            reasoning = _is_reasoning(str(call.kwargs.get("model") or ""), call.kwargs)
        except Exception:
            reasoning = False
        _lat.record(identity, fingerprint(key), sample)
        if stream and getattr(call, "_kame_race_learned", False):
            # 1.8.2.5: the race already taught the trigger its own measure.
            setattr(call, "_kame_race_learned", False)
            return
        _hedge.record_latency(identity, sample + late, stream=stream, reasoning=reasoning)
        if stream:
            self._remember_first_word(call, identity, reasoning, sample + late)      # 1.9.0.4 (R1)

    @staticmethod
    def _remember_first_word(call: Any, identity: str, reasoning: bool, seconds: float) -> None:
        """1.9.0.4 (R1): keep this winner's first word on disk (``core/model_health``). Never a background job."""
        try:
            if getattr(call, "channel", "main") != "main":
                return
            HEALTH.note_first_word(identity, bool(reasoning), float(seconds))
        except Exception:
            logger.debug("kame: could not remember a first word", exc_info=True)

    # -- 1.8.2.4: the hedge race ------------------------------------------


    # -- 1.8.2.5: the stream race -------------------------------------------


    def _quiet_bound(self, identity: str, reasoning: bool) -> Optional[float]:
        """Seconds a provisional winner may stay quiet before a rescue leg, or ``None`` - the guard is off.

        1.8.4.3 (H2). ``KAME_THOUGHT_QUIET_S``: 0 turns the guard off, a number is the bound, unset is
        learned per model (``HedgeTracker.quiet_bound``). A failing read turns the guard off: 1.8.4.2."""
        try:
            value = settings.number(settings.THOUGHT_QUIET_S, -1.0)
            if value == 0.0:
                return None
            if value > 0.0:
                return float(value)
            from .core.hedging import HEDGE_TRACKER as _hedge

            return float(_hedge.quiet_bound(identity, reasoning))
        except Exception:
            logger.debug("kame: could not read the quiet bound", exc_info=True)
            return None

    def _answer_quiet_s(self, call: "Call") -> float:
        """Seconds an answer that has begun may stay silent before KAME cuts it, or ``0`` - no watch.

        1.9.0.1 (H4). ``KAME_ANSWER_QUIET_S``: 45 by default, 0 turns it off. Never for a model running on
        this machine (a long prefill or a slow CPU is not a stall). A failing read turns the watch off."""
        try:
            if _looks_local(getattr(call, "base_url", "")):
                return 0.0
            default = settings.ALL_NUMBERS.get(settings.ANSWER_QUIET_S, 45.0)
            return max(0.0, float(settings.number(settings.ANSWER_QUIET_S, default)))
        except Exception:
            logger.debug("kame: could not read the answer quiet limit", exc_info=True)
            return 0.0


    def _flush(self, stitcher: Any, held_tools: List[Any], progress: "_Progress") -> Iterator[Any]:
        """At the end of an attempt: release held text, then the held tool calls."""
        tail = ""
        if stitcher is not None:
            tail = stitcher.flush()
            if tail:
                progress.touch()
                yield _text_chunk(tail)
        for chunk in held_tools:
            yield chunk
        held_tools.clear()
        return tail

    @staticmethod
    def _resume_budget(api_kwargs: Any, wire: Any = None) -> Optional[int]:
        """How many times this call may continue a cut answer. Zero disables it.

        1.8.1.8 also refused when the host had no delivery funnel to watch.
        At the client there is nothing to watch: every character Hermes shows
        passed through this transport's own iterator first.
        """
        if settings.is_on(settings.STREAM_STITCH_DISABLED):
            return 0
        if not (wire or wires.CHAT).resumable(api_kwargs):
            return 0
        fallback = settings.ALL_NUMBERS.get(settings.STREAM_RESUME_LIMIT, -1.0)
        try:
            value = int(settings.number(settings.STREAM_RESUME_LIMIT, fallback))
            return None if value < 0 else value
        except Exception:  # pragma: no cover — settings clamps before this
            return None if fallback < 0 else int(fallback)


    #: 1.9.0.2 (H4): how long a call rotates through keys that all refused with no time before the
    #: status line says so. Wording only - nothing waits or stops on this number.
    NO_TIME_AFTER_S = 60.0


    def _origin_of(self, call: "Call", identity: str = "") -> str:
        """The model this reply STARTED on (lower case): the root of its ladder. (1.8.3.1, decisions/0034 D1)

        The position of the first call of the reply: ``call.identity``, the model Hermes asked for - the
        main model, a list model picked by hand, anything. A call on an entry that a hand-over (or Hermes'
        own walk, noted by the classification hook) just moved a reply to is the SAME reply walking down
        the list: a live permit names the model it started on. Decided once per call and kept on it; a
        call that cannot hold the attribute (a test double) is decided again, which gives the same answer.
        """
        cached = getattr(call, "_kame_origin", None)
        if isinstance(cached, str) and cached:
            return cached
        position = str(getattr(call, "identity", "") or identity or "").lower()
        origin = position
        try:
            # 1.8.3.1 (review R1): a call that IS on the main model is a fresh reply - Hermes never walks
            # TO the main model, so no permit can name a reply that "arrived" there.
            if not _is_main_model(position):
                origin = _turn_origin(call, position) or _permit_origin(position, self._walk_permits) or position
        except Exception:
            logger.debug("kame: could not tell where this reply started", exc_info=True)
        try:
            # 1.8.3.1 (review R4): the model string Hermes sent for the FIRST call of a reply is how the user
            # wrote its origin; keep it (also for the calls Hermes rebuilds on other entries of the walk).
            if origin == position:
                sent = str(getattr(call, "_kame_home_model", None) or (getattr(call, "kwargs", None) or {}).get("model") or "")
                if sent:
                    self._origin_written[origin] = sent
                    while len(self._origin_written) > 32:
                        self._origin_written.pop(next(iter(self._origin_written)))
        except Exception:  # pragma: no cover - a test double
            pass
        try:
            setattr(call, "_kame_origin", origin)
        except Exception:  # pragma: no cover - a test double without attributes
            pass
        return origin

    def _ladder(self, call: "Call", identity: str = "") -> List[str]:
        """``ladder(origin)``: the models this reply may use, in order (``fallback_chain.ladder``)."""
        from .core import fallback_chain

        return fallback_chain.ladder(self._origin_of(call, identity), lane=self._lane(call))

    def _lane(self, call: "Call") -> str:
        """1.9.0.9 (RULES P17): the call's lane - ``""`` for the chat (and a background task left on "auto", which
        follows it), else the background task that has a model of its own. Read once per call."""
        cached = getattr(call, "_kame_lane", None)
        if isinstance(cached, str):
            return cached
        lane = ""
        try:
            if getattr(call, "channel", "main") != "main":
                from . import lanes

                lane = lanes.lane_of(str(getattr(call, "task", "") or ""))
        except Exception:  # pragma: no cover
            lane = ""
        try:
            setattr(call, "_kame_lane", lane)
        except Exception:  # pragma: no cover - a test double without attributes
            pass
        return lane

    def _later(self, call: "Call", identity: str = "", *, local: bool = False) -> List[str]:
        """The ladder entries after the CURRENT position (1.8.3.1, decisions/0034 D1).

        The position is the one Hermes is on (``call.identity``): Hermes' chain only goes down inside a
        reply, and a circle or a race win moves KAME's own model in place, so what Hermes can be handed
        is decided from where Hermes is (1.8.2.9 review H1). ``local`` reads from the model KAME itself
        is using instead (the legs KAME races beside it)."""
        from .core import fallback_chain

        position = (identity if local else (getattr(call, "identity", "") or identity))
        return fallback_chain.after(self._origin_of(call, identity), position, lane=self._lane(call))

    def _hermes_later(self, call: "Call", identity: str = "") -> List[str]:
        """What HERMES can be handed after the current position (1.8.3.1, review R2).

        ``_later`` without the main model unless it is the reply's origin: Hermes' walk is its own list
        (``fallback_providers``) and never goes TO the main model, so the main model is a candidate for
        KAME's own uses (stand-in, race, widen, circle back) but never for a hand-over. (When the main model
        IS the origin the ladder does not hold it after the origin, so nothing is dropped.)"""
        return [entry for entry in self._later(call, identity) if not _is_main_model(entry)]

    def _entry_usable(self, identity: str) -> bool:
        """Could a call on this chain entry be answered now, as far as KAME knows?

        1.9.0.6 (decisions/0037 C13): never a model the provider said it does not know (``core.model_missing``).

        An entry KAME has never seen is assumed usable (it may not be a pool at
        all); one it manages is usable if any of its keys is not resting.
        """
        try:
            if model_missing.is_missing(identity):
                return False
            name, pool = self._pool_of(identity)
            if not pool:
                return True
            return self.engine.healthy_count(name, list(pool)) > 0
        except Exception:
            return True

    def _pool_of(self, identity: str):
        """``(engine identity, pool)`` for a chain entry, matched the way KAME names pools
        (lower case, optional ``:global`` style suffix)."""
        wanted = identity.lower()
        for name, pool in list(self.engine._pools.items()):
            if name == wanted or name.startswith(wanted + ":"):
                return name, pool
        return wanted, None

    def _chain_would_switch(self, identity: str) -> bool:
        """True when handing a failure to Hermes could make it switch model by itself
        although the user asked KAME to ignore the fallback list (the flag is ON)."""
        try:
            from .core import fallback_chain

            from . import lanes

            return ((settings.switching_off() or lanes.pinned(identity))      # 1.9.0.9: the per-model switch too
                    and bool(fallback_chain.ladder(identity)[1:]))      # 1.8.3.1: Hermes walks its list from any model
        except Exception:
            return False


    # -- 1.8.2.8 (decisions/0028) ----------------------------------------------


    @staticmethod
    def _call_id_of(call: Any) -> Optional[str]:
        """The id the recorder writes for this call (``calls.jsonl``), or ``None``."""
        try:
            return getattr(call, "_kame_call_id", None) if call is not None else None
        except Exception:  # pragma: no cover - a test double that refuses attributes
            return None


    def _surface(self, call: "Call", identity: str, reason: str, *, exc: Optional[BaseException] = None,
                 code: Optional[int] = None, key: str = "") -> None:
        """1.9.0.3 (C1): the one ``surfaced`` event of an error that goes back to Hermes. The text is the
        provider's own without Hermes' appended advice (``Events.add`` redacts it); never raises."""
        try:
            _emit(call, "surfaced", identity=identity, key=fingerprint(key) if key else "", reason=reason,
                  code=code, detail=host_text.without_advice(str(exc)) if exc is not None else "",
                  error_type=type(exc).__name__ if exc is not None else "")
        except Exception:  # pragma: no cover - a readout must not end a turn
            logger.debug("kame: could not record the surfaced error", exc_info=True)

    def _say_silent_wait(self, call: "Call", identity: str, keys: Sequence[str], since: float,
                         extras: Sequence[str] = ()) -> None:
        """1.9.0.3 (C2): one silent-wait line on the status row (never raises; a courtesy)."""
        try:
            line = silent_wait_line(self.engine.healthy_count(identity, keys), len(keys),
                                    model_label(identity), time.monotonic() - since, extras)
            _Spinner.update(call.status_owner(), line, interval=0.0)
        except Exception:  # pragma: no cover - the status line is a courtesy
            logger.debug("kame: could not say the silent wait on the status line", exc_info=True)

    # 1.9.0.7: the walk (H5) replaced the loop that wrote these three to Hermes' status row; the plan deleted none of
    # them (found by test_transport_1819 and test_1_9_0_3_surfaced_rows). The words are 1.8.1.8's and 1.9.0.6's.
    def _say_attempt(self, call: "Call", identity: str, keys: Sequence[str], attempt: int) -> None:
        """At every request the walk sends: the pool's health, and a word when it is not the first plain try. A long
        wait that ends here says so ("back up after"), but not with every key still out: a day called over that is asked
        again is a try, nothing is back (1.9.1.7). Never raises."""
        try:
            vigil = getattr(call, "_kame_vigil", None)
            healthy = self.engine.healthy_count(identity, keys)
            if vigil is not None:
                setattr(call, "_kame_vigil", None)
                if healthy:
                    vigil.done()
            resting = attempt > 1 or healthy < len(keys)
            _Spinner.update(call.status_owner(), status_line(
                healthy, len(keys), "trying the next key" if resting else "", subject=model_label(identity),
                symbol="↻" if resting else "⏳"))
        except Exception:  # pragma: no cover - the status line is a courtesy
            logger.debug("kame: could not say the attempt on the status line", exc_info=True)

    def _say_blocked_wait(self, call: "Call", identity: str, keys: Sequence[str], eta: Optional[float]) -> None:
        """While nothing of the list can be asked: the countdown on the status row, the ``wait`` row (said again when
        the usable count changes or every 30 s, 1.9.0.6 r3) and, past ``VIGIL_FIRST_S``, the long-wait notice."""
        try:
            healthy, total = self.engine.healthy_count(identity, keys), len(keys)
            vigil = getattr(call, "_kame_vigil", None) or _Vigil(model_label(identity))
            setattr(call, "_kame_vigil", vigil)
            vigil.maybe_speak(healthy, total, eta)
            said, now = getattr(call, "_kame_wait_said", None), time.monotonic()
            if not (isinstance(said, tuple) and said[0] == (identity, healthy, total) and now - said[1] < 30.0):
                setattr(call, "_kame_wait_said", ((identity, healthy, total), now))
                _emit(call, "wait", identity=identity, reason=f"every key resting — {healthy} of {total} usable",
                      seconds=eta)
            tail = f"next key in {recovery_clock(eta)}" if eta is not None else ""
            _Spinner.update(call.status_owner(), status_line(healthy, total, tail, subject="a key to come back"),
                            interval=_Spinner.cadence_for(eta))
        except Exception:  # pragma: no cover - the status line is a courtesy
            logger.debug("kame: could not say the wait on the status line", exc_info=True)

    def _failure_row(self, call: "Call", identity: str, key: str, attempt: int, read: Tuple[str, str, Any],
                     started: float, progress: Any, chars: int, call_id: str) -> None:
        """The ``calls.jsonl`` row of a failure after text was shown (a cut answer, a drop): 1.9.0.6's fields."""
        verdict, kind, status = read
        try:
            timings.record(
                identity=identity, key_fingerprint=fingerprint(key), attempt=attempt, outcome=verdict, kind=kind,
                status_code=status, started_at=started, ended_at=time.monotonic(),
                first_sign_at=progress.first_sign_at, first_text_at=progress.first_text_at, call_id=call_id,
                chars_seen=chars, rest_s=self.engine.next_recovery_seconds(identity, [key]),
                rest_source=self.engine.unsized_backoff_label(identity, key) or None,
                channel=getattr(call, "channel", "main"), task=str(getattr(call, "task", "") or ""))
        except Exception:  # pragma: no cover - a row must never cost a reply
            logger.debug("kame: could not write the failure row", exc_info=True)

    def _say_refused(self, call: "Call", ended: Any, identity: str, refused: bool) -> None:
        """A refused request going back to Hermes (1.9.0.3 C1): one line on the status row. Never raises."""
        if not refused:
            return
        try:
            identity, status = getattr(ended, "identity", None) or identity, getattr(ended, "status", None)
            _Spinner.update(call.status_owner(),
                            f"⚠ model returned {'HTTP ' + str(status) if status else 'an error'} for "
                            f"{model_label(identity)} — the request itself was refused, not a key; "
                            "Hermes decides what happens next", interval=0.0, force=True)
        except Exception:  # pragma: no cover - a courtesy line
            logger.debug("kame: could not say the refused request on the rail", exc_info=True)

    def _aux_hop_under_never(self, call: "Call", identity: str) -> bool:
        """1.9.0.3 (C10): true when "Never" is in force, the task is `auto` or unset in Hermes' config, and the
        previous request of the same task went to ANOTHER model less than ``_AUX_HOP_WINDOW_S`` ago and has not
        answered - Hermes' own auxiliary fallback hop. False whenever anything is unknown (no task name, a config
        that cannot be read, no earlier request): then the job is sent as before (fail open).

        Design review 2026-11-18: the first version compared the request with the main model of config.yaml, which
        would have stopped legitimate first requests (a conversation on another model, a provider's fast model
        for titles). Only a hop is stopped now."""
        try:
            if not settings.switching_off():
                return False
            task = str(getattr(call, "task", "") or "").strip()
            if not task:
                return False
            earlier = self._aux_recent.get(task)
            if not earlier or time.monotonic() - earlier[1] >= _AUX_HOP_WINDOW_S:
                return False
            from .core import fallback_chain

            if fallback_chain.auxiliary_model(task) != "":      # None: unreadable; text: the user chose a model
                return False
            return not fallback_chain._same(str(identity or "").strip().lower(), earlier[0])
        except Exception:
            return False

    def _note_aux_request(self, call: "Call", identity: str) -> None:
        """1.9.0.3 (C10): remember the model a background job was sent to, so a hop can be told from a start."""
        try:
            task = str(getattr(call, "task", "") or "").strip()
            if task:
                self._aux_recent[task] = (str(identity or "").strip().lower(), time.monotonic())
                while len(self._aux_recent) > 64:
                    self._aux_recent.pop(next(iter(self._aux_recent)))
        except Exception:  # pragma: no cover - bookkeeping must never cost a job
            pass

    def _aux_try_bound(self, call: "Call", aux: Any, started: float, walk: Any, e: Any) -> float:
        """The longest one request of a background job may wait (``Walk.request_bound``): never past the job's
        total (1.8.2.9), and for a cosmetic try that is not the job's last, ``aux_budget.try_cap`` of the model's
        own first word (1.9.0.2 H10: one silent key must not spend a title's whole 30 s). The walk lost the
        second part in 1.9.0.7 (test_1_9_0_2_title_try); ``walk.requests`` counts the requests already sent."""
        left = max(aux_budget.FLOOR_S, aux.total_s - (time.monotonic() - started))
        cap = aux_budget.try_cap(aux.klass, walk.requests + 1, aux.max_requests,
                                 self._first_word_median(call, str(getattr(e, "ident", "") or "")))
        return left if cap is None else min(left, cap)

    def _first_word_median(self, call: "Call", identity: str) -> Optional[float]:
        """This model's median first word (memory, else what the disk remembers: ``first_word_stats``), or
        ``None`` while it has too few samples. The chat may have been timed in the other class (it asked for
        thinking, the title does not): a thinking first word is the slower one, so falling back to it only makes
        the share longer (1.9.0.2)."""
        try:
            from .core.hedging import HEDGE_TRACKER as _hedge, reasoning_model

            reasoning = reasoning_model(str((call.kwargs or {}).get("model") or ""), call.kwargs or {})
            for klass in (reasoning, not reasoning):
                stats = _hedge.first_word_stats(identity, reasoning=klass)
                if stats:
                    return float(stats[0])
            return None
        except Exception:  # noqa: BLE001 - no history is the answer, never an error
            logger.debug("kame: could not read a model's first-word time", exc_info=True)
            return None

    def _siblings(self, identity: str, *, include_self: bool = False,
                  origin: Optional[str] = None, lane: str = "") -> Optional[List[Tuple[str, str, str]]]:
        """``[(entry, model as written, suffix), ...]``: the models of the user's list this
        call could be asked on - same provider, same endpoint (only the model name
        changes), in the list's own order, best first; the model in use too when
        ``include_self``. ``None`` without a list.

        1.8.2.9. The list is Hermes' own (``fallback_providers``); KAME only reads it, as
        the cross-model race of 1.8.2.8 does. An entry on another provider or another
        ``base_url`` is Hermes' to switch to, never KAME's. Review H3: an entry that names
        no ``base_url`` uses the provider's own endpoint, which is also where an entry that
        names one points in the owner's configuration, so an unnamed endpoint matches in
        BOTH directions (the draft excluded a primary that names one from a fallback that
        does not).

        1.8.3.1 (decisions/0034 D1): with ``origin`` the order is ``ladder(origin)`` - the model the
        reply started on first, then the main model and the list - instead of the list's own order."""
        try:
            from .core import fallback_chain

            primary, chain = fallback_chain.read()
            order = fallback_chain.ladder(origin, lane=lane)   # 1.9.0.6: a local main model is never a stand-in
            mine = next((e for e in order if fallback_chain._same(identity, e)), None)
            if mine is None or len(order) < 2:
                return None
            mine_src = fallback_chain.entry_source(mine)
            if mine_src is None:
                return None
            suffix = identity[len(mine):]
            provider = mine.split(":", 1)[0]
            primary_src = fallback_chain.entry_source(primary) if primary else None

            def endpoint(entry: str, src: Tuple[str, str]) -> str:
                # An entry that names no base_url uses the provider's own endpoint - the one
                # the primary (what the user actually runs) points at; one that names its own
                # is "elsewhere" unless it is the same URL.
                if src[1]:
                    return src[1]
                return primary_src[1] if primary_src and primary and primary.split(":", 1)[0] == provider else ""

            mine_url = endpoint(mine, mine_src)
            out: List[Tuple[str, str, str]] = []
            for entry in order:
                if entry.split(":", 1)[0] != provider:
                    continue
                if entry == mine:
                    if include_self:
                        out.append((entry, mine_src[0], suffix))
                    continue
                src = fallback_chain.entry_source(entry)
                if src is None or endpoint(entry, src) != mine_url:
                    continue
                out.append((entry, src[0], suffix))
            return out
        except Exception:
            logger.debug("kame: could not read the models around this one", exc_info=True)
            return None


    def _windows(self) -> List[Tuple[str, str, float]]:
        """1.9.0.7 (H8): the open busy and slow windows of the decision core's ledger, as
        ``(entry, "busy" | "slow", until_wall)``. A busy model's window is its next probe; a slow main's is its R1a
        window. Never raises."""
        out: List[Tuple[str, str, float]] = []
        try:
            ldg = self.ledger_store.ledger()
            now = ldg.clock()
            for entry in list(getattr(ldg, "_models", {}) or {}):
                state = ldg.model_state(entry)
                if state.get("state") == "busy":
                    due = state.get("probe_due") or now
                    out.append((entry, "busy", ldg._to_wall(max(float(due), now))))
            for entry in list(getattr(ldg, "_slow", {}) or {}):
                slow = ldg.slow_state(entry, now)
                if slow and slow[0]:
                    out.append((entry, "slow", ldg._to_wall(float(slow[2]))))
        except Exception:  # pragma: no cover - a readout
            logger.debug("kame: could not read the open windows", exc_info=True)
        return out

    def open_windows(self) -> int:
        """1.9.0.5 (E3): how many busy / slow windows are open right now (counted, never listed). 1.9.0.7 (H8): the
        decision core's ledger holds them."""
        return len(self._windows())

    def forget_busy(self, entry: str) -> int:
        """The panel's *Try this model now*: drop one model's busy / slow window, so the next reply asks it first.
        1.9.0.7 (H8): an answer noted on the ledger ends both (``Ledger.answered``). Returns how many windows were
        dropped."""
        from .core.fallback_chain import _same

        dropped = 0
        try:
            ldg = self.ledger_store.ledger()
            for name, _kind, _until in self._windows():
                if _same(name, entry):
                    ldg.answered(name, "", "", "")
                    dropped += 1
            if dropped:
                self.ledger_store.changed()
        except Exception:  # pragma: no cover - a panel action must never raise
            logger.debug("kame: could not forget a busy window", exc_info=True)
        HEALTH.forget(lambda ident: _same(ident, entry))     # 1.8.4.2 (S1b): the remembered trouble too
        return dropped

    def _tally(self, index: int) -> None:
        """One integer add where a reply ends or an extra request starts (the cost readout)."""
        try:
            minute = int(time.time() // 60)
            row = self._speed.get(minute)
            if row is None:
                row = self._speed[minute] = [0] * _SPEED_COLUMNS
                for old in [m for m in self._speed if m < minute - 60]:
                    self._speed.pop(old, None)
            while len(row) <= index:
                row.append(0)
            while len(self._speed_total) <= index:
                self._speed_total.append(0)
            row[index] += 1
            self._speed_total[index] += 1
        except Exception:  # pragma: no cover - a counter must never cost a reply
            pass

    def _count_request(self, call: "Call", identity: str) -> None:
        """One integer add at every request start: the chat's or a background job's (decisions/0032 A7)."""
        LIFETIME.sent(identity)     # 1.8.4.0 (E6): the same request, counted per hour for the last 24 hours
        try:
            hour = int(time.time() // 3600)
            bucket = self._requests.get(hour)
            if bucket is None:
                bucket = self._requests[hour] = {}
                self._request_tasks[hour] = {}
                for old in [h for h in list(self._requests) if h < hour - 23]:
                    self._requests.pop(old, None)
                    self._request_tasks.pop(old, None)
            row = bucket.get(identity)
            if row is None:
                row = bucket[identity] = [0, 0]
            if getattr(call, "channel", "main") == "main":
                row[0] += 1
            else:
                row[1] += 1
                key = (identity, str(getattr(call, "task", "") or "?")[:40])
                tasks = self._request_tasks[hour]
                tasks[key] = tasks.get(key, 0) + 1
        except Exception:  # pragma: no cover - a counter must never cost a reply
            pass

    def quota_use_view(self) -> Dict[str, Any]:
        """The last day of requests per model, split chat / background, and the jobs stopped early.

        ``since`` moves once an hour (the oldest bucket), never continuously, so two snapshots with
        no request between them are identical and the publisher writes nothing."""
        hour = int(time.time() // 3600)
        models: Dict[str, Dict[str, Any]] = {}
        for h in sorted(list(self._requests)):
            if h < hour - 23:
                continue
            for identity, (main, side) in list(self._requests.get(h, {}).items()):
                row = models.setdefault(identity, {"main": 0, "side": 0, "tasks": {}})
                row["main"] += main
                row["side"] += side
            for (identity, task), count in list(self._request_tasks.get(h, {}).items()):
                row = models.setdefault(identity, {"main": 0, "side": 0, "tasks": {}})
                row["tasks"][task] = row["tasks"].get(task, 0) + count
        return {"since": max(self._requests_since, (hour - 23) * 3600.0), "models": models,
                "stopped": dict(self._aux_stopped)}

    def speed_view(self) -> Dict[str, Any]:
        """Extra requests as a share of replies, the last hour and since this process started."""
        minute = int(time.time() // 60)
        rows = [list(r) for m, r in list(self._speed.items()) if m > minute - 60]
        hour = [sum(col) for col in zip(*rows)] if rows else [0] * _SPEED_COLUMNS

        def pack(v: List[int]) -> Dict[str, Any]:
            replies, backup, race, burst, circle, rescue, rescue_won = (
                list(v) + [0] * _SPEED_COLUMNS)[:_SPEED_COLUMNS]
            extra = backup + race + burst + rescue
            # 1.9.0.7: the walk tallies every request it sends beside a reply (``Walk._note_send``): ``race`` on
            # another model of the list, ``backup`` on the reply's own model; burst, circle and rescue are no
            # longer sent. The panel shows ``extra_pct``; ``limited`` stays for older readers of the snapshot.
            limited = backup
            return {"replies": replies, "backup": backup, "race": race, "burst": burst, "circle": circle,
                    "rescue": rescue, "rescue_won": rescue_won,
                    "extra_pct": round(100.0 * extra / replies, 1) if replies else None,
                    "limited": limited,
                    "limited_pct": round(100.0 * limited / replies, 1) if replies else None}

        return {"hour": pack(hour), "since_start": pack(list(self._speed_total))}

    def note_chat_cands(self, cands: Any, stats: Any, ledger: Any) -> None:
        """1.9.1.0 defect E: a chat call's candidates, kept for ``next_model_view``."""
        self._chat_cands = (list(cands), stats, ledger)

    def next_model_view(self) -> Optional[str]:
        """1.9.1.0 defect E: the entry the decision core would start the next chat reply on (``decide.next_lead`` over
        the last chat call's candidates); ``None`` before the first chat call or when no model is usable. Never
        raises."""
        try:
            held = getattr(self, "_chat_cands", None)
            if not held:
                return None
            from .core import decide

            cands, stats, ldg = held
            return decide.next_lead(cands, ldg, stats, ldg.clock())
        except Exception:
            logger.debug("kame: could not read the next model", exc_info=True)
            return None

    def busy_view(self, entry: str) -> Dict[str, Any]:
        """What the panel says about one chain entry's busy state (1.8.2.9, decisions/0031 2.6).

        ``busy_until``: epoch the model is left alone until (``None`` when it is not known busy);
        ``busy_kind``: ``"busy"`` (the provider said overloaded) or ``"slow"`` (beaten clearly, R1a);
        ``probe_at``: epoch a probe may ask it again. 1.9.0.7 (H8): read from the decision core's ledger, in the
        publisher thread."""
        try:
            from .core.fallback_chain import _same

            mine = [(kind, until) for name, kind, until in self._windows() if _same(name, entry)]
            if not mine:
                return {"busy_until": None, "busy_kind": None, "probe_at": None}
            until = max(u for _k, u in mine)
            busy = [u for k, u in mine if k == "busy"]
            # 1.9.1.0 defect E: ``marked`` while the core still holds the model busy, its probe due or not (a due
            # probe's window ends at the publish time, and the panel then read the model as ready)
            return {"busy_until": until, "busy_kind": ("slow" if any(k == "slow" for k, _u in mine) else "busy"),
                    "probe_at": (min(busy) if busy else None), "marked": bool(busy)}
        except Exception:
            return {"busy_until": None, "busy_kind": None, "probe_at": None}


    def _note_reply_facts(self, call: "Call", requests: int, resumes: int, waited: float, copies: int = 0) -> None:
        """What this call went through before it answered, for the reply row (1.8.3.1, D3). ``sent`` (1.9.1.6): its
        copies too, what the agent is told it cost."""
        try:
            setattr(call, "_kame_facts", {"attempts": int(requests), "resumes": int(resumes), "waited_s": float(waited),
                                          "sent": int(requests) + int(copies)})
        except Exception:  # pragma: no cover - a test double without attributes
            pass

    @staticmethod
    def _failed_reason(error: BaseException) -> Optional[str]:
        """Why a reply ended without an answer, in one of a few fixed sentences; ``None`` for a hand-over
        (``KamePoolResting`` is a plan, not a failure) and for a stop."""
        if isinstance(error, KamePoolResting):
            return None
        status = getattr(error, "status_code", None)
        name = type(error).__name__.lower()
        if isinstance(status, int) and not isinstance(status, bool):
            return f"the provider answered {status}"
        if "timeout" in name or "timed out" in str(error).lower():
            return "it timed out"
        if "cancel" in name or "interrupt" in name:
            return None
        return "the request failed"

    def _note_failed(self, call: "Call", error: BaseException) -> None:
        """A reply that ended without an answer gets a row too (1.8.3.1, D3: ``no answer: <reason>``).

        Only a conversation's reply, and not a hand-over (``KamePoolResting`` is a plan, not a failure).
        The reason is one of a few fixed sentences - never the provider's own text, which can carry anything."""
        try:
            reason = self._failed_reason(error)
            if reason is None:
                return
            background = getattr(call, "channel", "main") != "main"
            # review R8: Hermes retries a failed reply (agent.api_max_retries), each retry a new call - one reply,
            # one row. The same conversation failing on the same model again within the window refreshes the row.
            now = time.time()
            if background:
                # 1.9.1.4: a background job's, under its task; one row per job and model within the window
                key = f"{getattr(call, 'identity', '')}|{getattr(call, 'task', '') or ''}"
                rows, held_rows = self.aux_replies, self._aux_failed_rows
            else:
                try:
                    owner = call.status_owner()
                except Exception:
                    owner = ""
                key = f"{getattr(call, 'identity', '')}|{owner if isinstance(owner, str) else id(owner)}"
                rows, held_rows = self.replies, self._failed_rows
            held = held_rows.get(key)
            if held is not None and now - held[0] < _FAILED_ROW_WINDOW_S:
                held[1].update({"at": now, "reason": reason})
                held_rows[key] = (now, held[1])
                return
            row = {"at": now, "model": model_label(str(getattr(call, "identity", "") or "")),
                   "for": "", "first_s": None, "total_s": None, "failed": True, "reason": reason}
            if background:
                row["task"] = str(getattr(call, "task", "") or "")
            rows.append(row)
            held_rows[key] = (now, row)
            for old in [k for k, (at, _row) in held_rows.items() if now - at >= _FAILED_ROW_WINDOW_S]:
                held_rows.pop(old, None)
        except Exception:  # pragma: no cover - a readout must never cost a reply
            logger.debug("kame: could not note a failed reply", exc_info=True)

    def _note_aux_reply(self, call: "Call", identity: str, progress: "_Progress") -> None:
        """1.9.1.4 (owner, 2026-12-17): a background job answered - one row for the Auxiliary switch's "Last
        replies": the model, the model it stood in for (the job's own list), the task and its time. Display only."""
        try:
            from .core import fallback_chain

            started = getattr(call, "_kame_started", None)
            total = (time.monotonic() - started) if isinstance(started, (int, float)) else None
            first = progress.first_text_at or progress.first_sign_at
            first_s = (first - started) if (first and isinstance(started, (int, float))) else None
            # the model the job was asked of; never ``_origin_of`` (the chat's walk permits and written names)
            origin = str(getattr(call, "identity", "") or "").lower()
            stand_in = bool(origin) and not fallback_chain._same(identity, origin)
            self.aux_replies.append({"at": time.time(), "model": model_label(identity),
                                     "for": model_label(origin) if stand_in else "",
                                     "first_s": first_s, "total_s": total,
                                     "task": str(getattr(call, "task", "") or "")})
        except Exception:  # pragma: no cover - a readout must never cost a reply
            logger.debug("kame: could not note a background reply", exc_info=True)

    @staticmethod
    def _with_facts(row: Dict[str, Any], call: "Call", facts: Dict[str, Any]) -> Dict[str, Any]:
        """1.8.3.1 (D3): what the popover's "Last replies" tells besides the model and the time."""
        if int(facts.get("attempts") or 0) > 1:
            row["attempts"] = int(facts["attempts"])        # answered on the Nth request of this call
        if int(facts.get("resumes") or 0) > 0:
            row["cut"] = True                                # the answer was cut off and finished on another key
        if float(facts.get("waited_s") or 0.0) >= _REPLY_WAITED_NOTE_S:
            row["waited_s"] = round(float(facts["waited_s"]), 1)
        if getattr(call, "_kame_backup_won", False):
            row["backup"] = True                             # a backup key of the same model answered first
        return row

    def _after_answer(self, call: "Call", identity: str, progress: "_Progress") -> None:
        """An answer: the provider is not busy any more, and the reply is named."""
        identity = getattr(call, "_kame_answered_by", None) or identity
        # 1.8.4.2 (S1b): an answer is evidence, a background job's too - before the channel check.
        HEALTH.note(identity, True, call_id=self._call_id_of(call))
        if getattr(call, "channel", "main") != "main":
            self._note_aux_reply(call, identity, progress)   # 1.9.1.4: the Auxiliary switch's last replies
            return
        self_view.answered(call, progress, identity)         # 1.9.1.6: where the reply's time went, and by which model
        # 1.9.0.6 (decisions/0037 C2): a response arrived - Hermes zeroes its restart count, so does KAME's.
        switch_budget.note_answer("")
        self._tally(_SPEED_REPLIES)
        try:
            from .core import fallback_chain

            started = getattr(call, "_kame_started", None)
            now = time.monotonic()
            total = (now - started) if isinstance(started, (int, float)) else None
            first = progress.first_text_at or progress.first_sign_at
            first_s = (first - started) if (first and isinstance(started, (int, float))) else None
            # 1.8.3.1 (D1): a reply is a stand-in when it was answered by a model other than the one it
            # STARTED on - the main model or a pick of the user's, whichever.
            origin = self._origin_of(call, identity)
            # 1.9.1.8: a reply Hermes brought here from an account that refused it began on that account
            chat = self_view._chat()
            account, refused = chats.CHATS.handed_from(chat)
            origin = account or origin
            stand_in = bool(origin) and not fallback_chain._same(identity, origin)
            row = {"at": time.time(), "model": model_label(identity),
                   "for": model_label(origin) if stand_in else "",
                   "first_s": first_s, "total_s": total, "chat": chat}
            if account:
                row["why"] = refused
            elif stand_in:
                # 1.8.3.1 (D1): which model the selector should show again, as the user wrote it - the
                # model the session was on, never "the main model" - and whether Hermes itself moved off
                # it (a hand-over to another provider). A sibling that answered inside KAME left Hermes
                # where it was: nothing to put back. ``main`` is the alias of 1.8.3.0, kept for one version.
                # review R4: the entry as the config wrote it (unsuffixed), else the string Hermes sent for the
                # reply's first call; with neither, no back_to - a lower-cased guess could name another model.
                steps = fallback_chain.ladder(origin)
                written = fallback_chain.entry_source(steps[0] if steps else origin)
                name = written[0] if written else self._origin_written.get(origin)
                if name:
                    back_to = {"provider": origin.split(":", 1)[0], "model": name}
                    row["back_to"] = back_to
                    row["main"] = dict(back_to)
                position = str(getattr(call, "identity", "") or "").lower()
                row["switched"] = bool(position) and not fallback_chain._same(position, origin)
                why = str(getattr(call, "_kame_standin_why", "") or "")
                if why:
                    row["why"] = why
            facts = getattr(call, "_kame_facts", None) or {}
            self.replies.append(self._with_facts(row, call, facts))
            # 1.8.4.0 (E5): the lifetime line. "Saved" = a chat reply answered after at least one failed
            # attempt in this call (another key, a stand-in model, or a cut finished elsewhere) - the
            # same definition as audit probes/time_lost.py. A race the next model won by being faster
            # is a stand-in, but nothing failed, and the line says "provider error". Display only.
            attempts = int(facts.get("attempts") or 0)
            failed_over = stand_in and str(getattr(call, "_kame_standin_why", "") or "") not in ("slow", "faster")
            LIFETIME.reply(saved=attempts > 1 or failed_over or int(facts.get("resumes") or 0) > 0,
                           key_switches=max(0, attempts - 1), model_switches=1 if stand_in else 0)
            mode = settings.reply_notice_mode()
            if mode == "never" or (mode == "switches" and not stand_in):
                return
            parts = []
            if first_s is not None and first_s >= 0:
                parts.append(f"first word {_short_secs(first_s)}")
            if total is not None:
                parts.append(f"{_short_secs(total)} total")
            text = row["model"] + (f" answered for {row['for']}" if stand_in else " answered")
            _turn_notice(text + (" · " + " · ".join(parts) if parts else ""))
        except Exception:  # a notice must never cost the answer
            logger.debug("kame: could not name the reply", exc_info=True)


class _ToolCallLeftOpen(ConnectionError):
    """A stream that ended cleanly with a tool call still half written."""


def _tool_names(chunks: Sequence[Any]) -> List[str]:
    names: List[str] = []
    for chunk in chunks:
        for choice in getattr(chunk, "choices", None) or []:
            for call in getattr(getattr(choice, "delta", None), "tool_calls", None) or []:
                name = getattr(getattr(call, "function", None), "name", None)
                if isinstance(name, str) and name and name not in names:
                    names.append(name)
    return names


class _Done:
    """The end of a drive, carrying the non-streaming answer (or ``None``)."""

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value


#: Marker a drive yields when Hermes should be shown a sign of life.
_KEEPALIVE = object()

#: 1.9.0.7 (H6): how long the paid legs of a non-streaming call cut by Hermes' stale timer wait to be adopted.
ORPHAN_S = 120.0
#: 1.9.0.7 (H7): a reply goes to an entry only Hermes can serve when nothing KAME serves can answer for this long.
FOREIGN_HANDOVER_S = 60.0


def _payload_fp(request: Any) -> str:
    """The request's payload (messages, tools, system), never its routing (model, key, timeout, stream)."""
    import hashlib

    try:
        part = {k: (request or {}).get(k) for k in ("messages", "contents", "input", "system", "tools", "tool_choice")}
        return hashlib.sha1(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()
    except Exception:
        return ""


class _Orphans:
    """1.9.0.7 (H6): non-streaming answers Hermes' worker path could not take (its join gave up at the stale
    budget), kept for the same request asked again. Keyed by (conversation, payload); one slot per parked call."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._slots: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def _prune(self, now: float) -> None:
        for k, slot in list(self._slots.items()):
            if now >= slot["until"] or slot.get("taken"):
                self._slots.pop(k, None)

    def park(self, key: Tuple[str, str]) -> Dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            self._prune(now)
            slot = {"until": now + ORPHAN_S, "event": threading.Event(), "result": None, "ok": False,
                    "taken": False}
            self._slots[key] = slot
            return slot

    def answer(self, key: Tuple[str, str], slot: Dict[str, Any], result: Any) -> None:
        slot["result"], slot["ok"] = result, True
        slot["event"].set()

    def fail(self, key: Tuple[str, str], slot: Dict[str, Any]) -> None:
        with self._lock:
            if self._slots.get(key) is slot:
                self._slots.pop(key, None)
        slot["event"].set()

    def adopt(self, key: Tuple[str, str], call: Any) -> Any:
        """The parked answer of the same request (waiting for it while its legs run), or ``None``."""
        with self._lock:
            now = time.monotonic()
            self._prune(now)
            slot = self._slots.get(key)
            if slot is None or slot.get("taken"):
                return None
            slot["taken"] = True        # one retry adopts it
        while not slot["event"].wait(0.5):
            if time.monotonic() >= slot["until"]:
                return None
            try:
                if call.cancelled():
                    return None
            except Exception:
                return None
        return slot["result"] if slot["ok"] else None


_ORPHANS = _Orphans()

#: The "leave this field alone" default for :func:`_clone_chunk`.
_KEEP = object()


def keepalive_chunk() -> Any:
    """A chunk with no choices: Hermes counts it as liveness and reads nothing from it."""
    return SimpleNamespace(id=None, model=None, object="chat.completion.chunk", created=int(time.time()),
                           choices=[], usage=None)


def _text_chunk(text: str) -> Any:
    """A plain text delta, for words the stitcher released at the end of an attempt."""
    delta = SimpleNamespace(role=None, content=text, tool_calls=None)
    choice = SimpleNamespace(index=0, delta=delta, finish_reason=None, logprobs=None)
    return SimpleNamespace(id=None, model=None, object="chat.completion.chunk", created=int(time.time()),
                           choices=[choice], usage=None)


def _finish_only(chunk: Any, reason: Any) -> Any:
    """The finish of ``chunk``, without any of its payload.

    A view of another wire's event keeps that event (``wires``): on the
    Messages wire the finish *is* an event of its own, and dropping it would
    lose the end of the message.
    """
    delta = SimpleNamespace(role=None, content=None, tool_calls=None)
    choice = SimpleNamespace(index=0, delta=delta, finish_reason=reason, logprobs=None)
    finish = SimpleNamespace(id=getattr(chunk, "id", None), model=getattr(chunk, "model", None),
                             object="chat.completion.chunk", created=getattr(chunk, "created", int(time.time())),
                             choices=[choice], usage=getattr(chunk, "usage", None))
    for name in (wires.NATIVE, wires.ATTEMPT):
        if hasattr(chunk, name):
            setattr(finish, name, getattr(chunk, name))
    return finish


def _set(target: Any, name: str, value: Any) -> None:
    try:
        setattr(target, name, value)
    except Exception:
        object.__setattr__(target, name, value)


def _clone_chunk(chunk: Any, *, content: Any = _KEEP, finish: Any = _KEEP) -> Any:
    """``chunk`` with its first choice's text and/or finish replaced; the original is untouched."""
    import copy

    clone = copy.copy(chunk)
    choices = list(getattr(chunk, "choices", None) or [])
    if not choices:
        return clone
    choice = copy.copy(choices[0])
    delta = getattr(choice, "delta", None)
    if delta is not None:
        delta = copy.copy(delta)
        if content is not _KEEP:
            _set(delta, "content", content)
        _set(choice, "delta", delta)
    if finish is not _KEEP:
        _set(choice, "finish_reason", finish)
    choices[0] = choice
    _set(clone, "choices", choices)
    return clone


#: 1.8.2.5. Delta fields through which providers stream a thinking model's
#: reasoning before its answer (OpenAI-compatible servers, DeepSeek, NIM).
_REASONING_FIELDS = ("reasoning_content", "reasoning")


def _carries_answer(chunk: Any) -> bool:
    """1.8.2.5: whether a chunk is the model *working* — text, a tool call, or
    streamed reasoning.

    The stream race is decided on this. A role chunk or an empty delta says
    nothing about how soon the answer comes, so it never counts. Streamed
    reasoning does: live on the owner's NVIDIA GLM-5.3 pool (2026-10-12) a
    text-only rule started backups on replies that were already thinking,
    doubling the load on two keys and making the replies slower. A backup is
    for a request that is stuck — silent — not for one that is working.
    """
    if _native_is_thinking(getattr(chunk, wires.NATIVE, None)):
        return True
    choices = getattr(chunk, "choices", None) or []
    if not choices:
        return False
    delta = getattr(choices[0], "delta", None)
    if delta is None:
        return False
    text = getattr(delta, "content", None)
    if isinstance(text, str) and text:
        return True
    if getattr(delta, "tool_calls", None):
        return True
    for name in _REASONING_FIELDS:
        value = getattr(delta, name, None)
        if isinstance(value, str) and value:
            return True
    return False


#: 1.8.4.3 (H1). Native events that put something the user can see (text) or act on (a tool call) on the wire.
_MESSAGES_VISIBLE_DELTAS = ("text_delta", "input_json_delta")
_MESSAGES_VISIBLE_BLOCKS = ("text", "tool_use", "server_tool_use", "mcp_tool_use")
#: 1.9.0.1 (H4, F2). Tools the PROVIDER runs inside the same stream: Messages blocks (open until a block whose type
#: ends in ``_tool_result`` starts) and Responses items (open until that item's ``output_item.done``). Such a tool
#: can run past the answer quiet limit with no event; cutting the stream would run it again.
_MESSAGES_SERVER_TOOL_BLOCKS = ("server_tool_use", "mcp_tool_use")
_MESSAGES_TOOL_RESULT_SUFFIX = "_tool_result"
_RESPONSES_SERVER_TOOL_ITEMS = ("web_search_call", "file_search_call", "code_interpreter_call", "computer_call",
                                "mcp_call", "image_generation_call")
_RESPONSES_VISIBLE = ("response.output_text.delta", "response.refusal.delta",
                      "response.function_call_arguments.delta")


def _carries_visible(chunk: Any) -> bool:
    """1.8.4.3 (H1): whether a chunk is something the user can SEE - text or a tool call.

    ``_carries_answer`` (1.8.2.5) also counts streamed reasoning, which is right for deciding that a reply is
    working and needs no backup. It is not enough to call a race won: a leg can think once and then hang
    (live 2026-11-12, 109 s of silence behind a reasoning chunk). A role chunk, an empty delta, reasoning and
    native thinking events are not visible."""
    if _native_is_visible(getattr(chunk, wires.NATIVE, None)):
        return True
    choices = getattr(chunk, "choices", None) or []
    if not choices:
        return False
    delta = getattr(choices[0], "delta", None)
    if delta is None:
        return False
    text = getattr(delta, "content", None)
    if isinstance(text, str) and text:
        return True
    return bool(getattr(delta, "tool_calls", None))


def _native_is_visible(native: Any) -> bool:
    """Whether a Messages or Responses event (carried on a view) is text or a tool call (1.8.4.3, H1)."""
    if native is None:
        return False

    def field(obj: Any, name: str) -> Any:
        return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)

    kind = str(field(native, "type") or "")
    if kind == "content_block_delta":
        return str(field(field(native, "delta"), "type") or "") in _MESSAGES_VISIBLE_DELTAS
    if kind == "content_block_start":
        return str(field(field(native, "content_block"), "type") or "") in _MESSAGES_VISIBLE_BLOCKS
    if kind in _RESPONSES_VISIBLE:
        return True
    if kind == "response.output_item.added":
        return str(field(field(native, "item"), "type") or "") == "function_call"
    return False


#: 1.8.2.5. Native Anthropic Messages block/delta types that are thinking.
_MESSAGES_THINKING = ("thinking", "redacted_thinking", "thinking_delta", "signature_delta")


def _native_is_thinking(native: Any) -> bool:
    """Whether a Messages or Responses event (carried on a view) is reasoning.

    The Messages wire hands the transport its thinking events as views with
    no text (``wires._view``), so the chat-shaped check alone would read a
    Anthropic Messages reply that is thinking as silent and start a backup on it.
    """
    if native is None:
        return False

    def field(obj: Any, name: str) -> Any:
        return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)

    kind = str(field(native, "type") or "")
    if "reasoning" in kind:  # Responses: response.reasoning_*.delta and friends
        return True
    if kind == "content_block_delta":
        return str(field(field(native, "delta"), "type") or "") in _MESSAGES_THINKING
    if kind == "content_block_start":
        return str(field(field(native, "content_block"), "type") or "") in _MESSAGES_THINKING
    return False


class _StreamLeg:
    """1.8.2.5: one leg of a stream race — opened and read on its own thread.

    Everything it reads goes into the race's one queue as ``(leg, kind,
    payload)``: ``"chunk"``, then ``"end"`` or ``"error"``. It also stands in
    for the call when the wire wants to attach the HTTP response, so a losing
    leg never overwrites the winner's.
    """

    def __init__(self, race_q: "queue.Queue[Tuple[_StreamLeg, str, Any]]", key: str,
                 client: Any, *, is_hedge: bool) -> None:
        self.q = race_q
        self.key = key
        self.client = client
        self.is_hedge = is_hedge
        #: 1.8.4.0 round 2 (F4): ``"cross"``, ``"probe"`` or ``"widen"`` for a leg that asks another
        #: model of the list; ``None`` for the reply's own legs. Read by ``tools/race_chaos.py``.
        self.race_kind: Optional[str] = None
        self.started = time.monotonic()
        self.buffer: List[Any] = []
        self.done = False
        self.error: Optional[BaseException] = None
        self.response: Any = None
        self.stream: Any = None
        self.stop = threading.Event()
        #: 1.8.4.2 (S1e): when the first chunk was read, when the stream ended normally, and what it
        #: failed with (monotonic; failure only when the leg was not stopped). Read by ``_judge_probe``.
        self.first_at: Optional[float] = None
        self.ended_at: Optional[float] = None
        self.failed: Optional[BaseException] = None
        #: 1.8.4.2 (S1e, review): when the first WORKING chunk was read (``_carries_answer``: text, a tool
        #: call or reasoning). A role chunk or an empty delta is not a model serving again - the race
        #: itself never counts one - so the judge waits for this, not for ``first_at``.
        self.word_at: Optional[float] = None
        #: 1.8.4.3 (H2): when this leg's last WORKING chunk was processed by the race, and the longest gap
        #: between two of them (``None`` until a second one). Read by the quiet watch and the learning.
        self.last_work: Optional[float] = None
        self.max_gap: Optional[float] = None
        #: 1.9.0.7 (H5): the entry this leg asks (a leg is spaced by the decision core's lock ledger).
        self.entry_name = ""

    def attach_response(self, response: Any) -> None:
        self.response = response

    def start(self, wire: Any, request: Any) -> None:
        # The leg runs in a copy of the caller's context, so whatever the host
        # keeps in context variables travels with the request.
        context = contextvars.copy_context()
        threading.Thread(target=context.run, args=(self._pump, wire, request),
                         name="kame-stream-race", daemon=True).start()

    def _pump(self, wire: Any, request: Any) -> None:
        stream = None
        try:
            # 1.9.0.7: no hold here - the decision core decides when a copy of the conversation may leave
            stream = wire.open(self.client, request, self)
            self.stream = stream
            for chunk in stream:
                if self.first_at is None:
                    self.first_at = time.monotonic()
                if self.word_at is None and _carries_answer(chunk):
                    self.word_at = time.monotonic()
                if self.stop.is_set():
                    return
                self.q.put((self, "chunk", chunk))
            self.ended_at = time.monotonic()
            self.q.put((self, "end", None))
        except BaseException as exc:  # noqa: BLE001 — handed to the race, judged there
            if not self.stop.is_set():
                self.failed = exc
                self.q.put((self, "error", exc))
        finally:
            if stream is not None:
                _close_quietly(stream)

    def abort(self) -> None:
        """Stop this leg now: its HTTP response is closed under the reader."""
        self.stop.set()
        for holder in (self.stream, self.response):
            response = getattr(holder, "response", holder) if holder is self.stream else holder
            close = getattr(response, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # pragma: no cover - closing a finished response
                    logger.debug("kame: could not close a race leg", exc_info=True)


class _RaceStream:
    """1.8.2.5: the winning leg, read like any provider stream.

    Its word-less chunks held during the race come first, then the rest as the
    leg's thread reads them. ``close`` aborts the leg, as closing a provider
    stream would.
    """

    def __init__(self, leg: _StreamLeg, race_q: "queue.Queue[Tuple[_StreamLeg, str, Any]]",
                 quiet_s: float = 0.0) -> None:
        self.leg = leg
        self.q = race_q
        #: 1.9.0.1 (H4): seconds of silence, after the first visible chunk, that cut the answer; 0 = no watch.
        self.quiet_s = float(quiet_s or 0.0)

    def __iter__(self) -> Iterator[Any]:
        watch = _AnswerWatch(self.quiet_s)
        held, self.leg.buffer = self.leg.buffer, []
        for chunk in held:
            watch.saw(chunk)
            yield chunk
            watch.resume(chunk)
        if self.leg.done:
            if self.leg.error is not None:
                raise self.leg.error
            return
        while True:
            try:
                leg, kind, payload = self.q.get(timeout=watch.timeout())
            except queue.Empty:
                self.leg.abort()
                raise watch.error()
            if leg is not self.leg:
                continue
            if kind == "chunk":
                watch.saw(payload)
                yield payload
                watch.resume(payload)
            elif kind == "end":
                return
            else:
                raise payload

    def close(self) -> None:
        self.leg.abort()


class _AnswerQuiet(ConnectionError):
    """1.9.0.1 (H4): KAME cut an answer that had shown text and then said nothing for the quiet limit.

    A ``ConnectionError`` on purpose: it is classified, recorded and continued exactly as a connection the
    provider dropped mid-answer (the stitch path, a tool call in flight asked again whole)."""


class _AnswerWatch:
    """1.9.0.1 (H4): the clock behind the mid-answer watch, shared by both stream readers.

    Armed by the first VISIBLE chunk (text or a tool call); every WORKING chunk (text, a tool-call delta,
    reasoning) stamps it. KAME's own keep-alives never reach a reader, so they never stamp. The time a
    consumer spends holding a chunk is not silence: the stamp is taken again when the reader resumes."""

    def __init__(self, quiet_s: float) -> None:
        self.quiet_s = float(quiet_s or 0.0)
        self.armed = False
        self.server_tools = 0       # F2: tools the provider runs inside this stream that have not returned
        self.last = time.monotonic()

    def saw(self, chunk: Any) -> None:
        if self.quiet_s <= 0.0:
            return
        if _carries_visible(chunk):
            self.armed = True
        self.server_tools += _server_tool_change(getattr(chunk, wires.NATIVE, None))
        if self.server_tools < 0:
            self.server_tools = 0

    def resume(self, chunk: Any) -> None:
        """F1: liveness, not work - ANY item the provider sent proves the stream alive (usage, role, a ping,
        an in-progress event). KAME's own keep-alives never reach a reader, so they never stamp."""
        if self.quiet_s > 0.0:
            self.last = time.monotonic()

    def timeout(self) -> Optional[float]:
        """Seconds the reader may block on its queue: ``None`` (forever) until armed, and while a tool the
        provider runs on its side is open (F2)."""
        if self.quiet_s <= 0.0 or not self.armed or self.server_tools > 0:
            return None
        return max(0.0, self.last + self.quiet_s - time.monotonic())

    def error(self) -> "_AnswerQuiet":
        # "timed out": the failure reads as the timeout it is (the key is not at fault and earns no strike)
        return _AnswerQuiet(f"kame: read timed out - the answer was silent for {self.quiet_s:.0f}s after it "
                            "had begun; cut, to be continued")


def _server_tool_change(native: Any) -> int:
    """+1 when a provider-side tool opens in this event, -1 when one returns, else 0 (1.9.0.1, F2)."""
    if native is None:
        return 0

    def field(obj: Any, name: str) -> Any:
        return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)

    kind = str(field(native, "type") or "")
    if kind == "content_block_start":
        block = str(field(field(native, "content_block"), "type") or "")
        if block in _MESSAGES_SERVER_TOOL_BLOCKS:
            return 1
        if block.endswith(_MESSAGES_TOOL_RESULT_SUFFIX):
            return -1
        return 0
    item = str(field(field(native, "item"), "type") or "")
    if item in _RESPONSES_SERVER_TOOL_ITEMS:
        if kind == "response.output_item.added":
            return 1
        if kind == "response.output_item.done":
            return -1
    return 0


class _WatchedStream:
    """1.9.0.1 (H4): a stream that is not raced, read through the same mid-answer watch.

    The stream is read on its own thread so the reader can stop waiting; on a silence past the limit the
    stream is closed under it and the reader gets an :class:`_AnswerQuiet`."""

    def __init__(self, stream: Any, quiet_s: float, tick: Any = None) -> None:
        self.stream = stream
        self.quiet_s = float(quiet_s or 0.0)
        self.q: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self.stop = threading.Event()
        #: 1.9.0.3 (C2): called every ``_SILENT_LINE_EVERY_S`` while nothing at all has come from the stream.
        self.tick = tick

    def _pump(self) -> None:
        stream = self.stream
        try:
            for chunk in stream:
                if self.stop.is_set():
                    return
                self.q.put(("chunk", chunk))
            self.q.put(("end", None))
        except BaseException as exc:  # noqa: BLE001 - handed to the reader, judged there
            if not self.stop.is_set():
                self.q.put(("error", exc))

    def _cut(self) -> None:
        self.stop.set()
        holder = self.stream
        response = getattr(holder, "response", None)
        for target in (response, holder):
            close = getattr(target, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # pragma: no cover - closing a finished response
                    logger.debug("kame: could not close a watched stream", exc_info=True)

    def __iter__(self) -> Iterator[Any]:
        watch = _AnswerWatch(self.quiet_s)
        context = contextvars.copy_context()
        threading.Thread(target=context.run, args=(self._pump,), name="kame-answer-watch", daemon=True).start()
        heard = False                           # 1.9.0.3 (C2): has anything come from the stream yet?
        while True:
            limit = watch.timeout()
            ticking = self.tick is not None and not heard and limit is None
            try:
                kind, payload = self.q.get(timeout=_SILENT_LINE_EVERY_S if ticking else limit)
            except queue.Empty:
                if ticking:
                    try:
                        self.tick()
                    except Exception:  # pragma: no cover - a courtesy line
                        logger.debug("kame: could not say the silent wait", exc_info=True)
                    continue
                self._cut()
                raise watch.error()
            heard = True
            if kind == "chunk":
                watch.saw(payload)
                yield payload
                watch.resume(payload)
            elif kind == "end":
                return
            else:
                raise payload

    def close(self) -> None:
        self._cut()


def _close_quietly(stream: Any) -> None:
    close = getattr(stream, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # pragma: no cover - closing a finished stream
            logger.debug("kame: could not close a provider stream", exc_info=True)


def configure(transport: "KameTransport") -> "KameTransport":
    """Push the owner's dials onto the carousel this transport marks and selects against.

    ``dispatch_binding.install`` (1.8.1.8) did this once at registration, and
    every line of it exists because a dial that is declared and never pushed is
    decorative (RED_TEAM.md F3/F4): the daily cooldown, the hold ceiling, the
    unsized-throttle rest and its doubling ladder, and whether the pool health
    file is shared across profiles. Called from ``register`` after
    ``settings.load``, so the values are the configured ones.
    """
    from .core import shared_health

    engine = transport.engine
    engine.daily_cooldown_s = settings.number(settings.DAILY_COOLDOWN, engine.daily_cooldown_s)
    engine.max_hold_s = settings.number(settings.MAX_HOLD, engine.max_hold_s)
    engine.unsized_throttle_rest_s = settings.number(
        settings.UNSIZED_THROTTLE_REST, engine.unsized_throttle_rest_s
    )
    engine.unsized_throttle_backoff = settings.is_on(settings.UNSIZED_THROTTLE_BACKOFF)
    engine.unsized_backoff_max_s = settings.number(
        settings.UNSIZED_BACKOFF_MAX, engine.unsized_backoff_max_s
    )
    shared_health.set_config_default(settings.is_on(settings.SHARE_POOL_HEALTH))
    return transport
