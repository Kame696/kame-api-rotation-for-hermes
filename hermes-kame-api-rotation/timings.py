"""How long each attempt took, so "is it slow?" stops being an opinion.

The plugin can already say *"answered on attempt 38 after 139 seconds"*. It
cannot say where those 139 seconds went, and the two possible answers are
opposite verdicts: 130 seconds of benched keys and 9 of provider is a quota
problem, and 9 of benches and 130 of provider is a slow model. Both look
identical from the outside, and both were argued about — from memory, on this
project, more than once.

So this writes one line per attempt. Six facts, and every one of them is a
duration or a count:

``ms_to_first_sign``
    From the request leaving to *anything* coming back — a reasoning token, a
    tool name, a spinner frame. This is what the "first token wait" setting
    actually races against, which is why it is separate from the next one.
``ms_to_first_text``
    From the request leaving to the first character **the user can see**.
    ``_Progress`` keeps these apart for a measured reason (1.6.0.3): on a
    thinking model every turn opens with reasoning, so treating the two as one
    made a 503 look like a cut mid-answer.
``ms_total``
    The whole attempt, including the failure when it failed.
``ms_waited_before``
    Legacy name for elapsed time before this attempt, INCLUDING previous
    provider calls. It is retained for compatibility; never sum it as idle time.
``ms_elapsed_before`` / ``ms_pool_waited_before``
    Explicit elapsed time and cumulative time inside the pool-recovery wait
    function. The latter excludes previous provider calls, but includes the
    recovery function's bookkeeping; it is not all overhead or all user latency.
``outcome`` / ``chars_seen``
    What ended it, and the accumulated continuation buffer. Zero is NOT proof
    that no text was delivered in a normal uninterrupted response. Use the
    first-text signal to distinguish observed delivery from absent telemetry.
``rest_s`` / ``rest_source``
    How long a refusal rested the key, and — from 1.8.1.0 — where that
    number came from when the doubling backoff experiment produced it:
    ``backoff.N`` for rung N. Absent for every other rest, which still reads
    exactly as it did before.

**This module decides nothing.** Delete the file, delete the module, and every
rotation behaves the same. That property is the whole point of it existing:
telemetry that can change a verdict is not telemetry, it is a feature with a
log attached.

**Nothing here can carry a secret.** No key, no prompt, no answer text, no
provider message — numbers, a model name, and a key *fingerprint*, which is a
hash the rest of the plugin already prints on screen.

``KAME_CALL_TIMINGS_DISABLED=1`` (or ``call_timings_disabled`` in the plugin's
config entry) stops the writing.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

#: Beside the state file and the refusal log.
FILENAME = "calls.jsonl"

#: One line is roughly 200 bytes, so this is about ten thousand attempts per
#: generation. 1.8.3.0 (decisions/0033 D6): at the ceiling the file moves to one
#: previous generation (``calls.1.jsonl``) and a new one starts, so the disk total is
#: still 4 MB. Until 1.8.2.9 it stopped writing here and said nothing, and the stop
#: held for 13 days before anyone saw it; the reader (``first_word_history``) and
#: ``tools/speed.py`` read both generations.
CEILING_BYTES = 2 * 1024 * 1024

#: Set once the destination cannot be named at all (no state folder), so the cost of
#: being off is one boolean per attempt rather than a failed lookup. A full log no
#: longer sets it: it rotates.
_silenced = False


def _destination() -> Optional[str]:
    try:
        from . import state

        folder = state.state_dir()
        if folder is None:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        return str(folder / FILENAME)
    except Exception:
        return None


def _off() -> bool:
    try:
        from . import settings

        return bool(settings.is_on(settings.CALL_TIMINGS_DISABLED))
    except Exception:
        return bool(os.environ.get("KAME_CALL_TIMINGS_DISABLED"))


def _ms(seconds: Optional[float]) -> Optional[int]:
    """Milliseconds, rounded. ``None`` stays ``None`` — it means "never".

    A first-token time of ``None`` on a refused attempt is a fact worth
    keeping, and zero would be a different and false one.
    """
    if seconds is None:
        return None
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return None
    if value != value or value < 0:  # NaN, or a clock that went backwards
        return None
    return int(round(value * 1000.0))


#: 1.9.1.1 K4: the usage fields a row may carry (``usage_fields`` reads them off a chunk or an answer).
USAGE_FIELDS = ("tokens_in", "tokens_cached", "tokens_thought", "tokens_out", "finish")


def _field(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _count(value: Any) -> Optional[int]:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def _put_usage(row: Dict[str, Any], usage: Optional[Dict[str, Any]]) -> None:
    """K4: the known usage fields into ``row``; anything else (never text) is left out."""
    for name, value in (usage or {}).items():
        if name in USAGE_FIELDS and value is not None:
            row[name] = value


def usage_fields(payload: Any) -> Dict[str, Any]:
    """1.9.1.1 K4: the usage an OpenAI-shaped chunk or answer carries (``usage.prompt_tokens``, its
    ``prompt_tokens_details.cached_tokens``, ``completion_tokens_details.reasoning_tokens``, ``completion_tokens``)
    and its first choice's ``finish_reason``; only the fields it has. Object or dict; never raises."""
    out: Dict[str, Any] = {}
    try:
        usage = _field(payload, "usage")
        if usage is not None:
            for name, value in (
                    ("tokens_in", _field(usage, "prompt_tokens")),
                    ("tokens_cached", _field(_field(usage, "prompt_tokens_details"), "cached_tokens")),
                    ("tokens_thought", _field(_field(usage, "completion_tokens_details"), "reasoning_tokens")),
                    ("tokens_out", _field(usage, "completion_tokens"))):
                n = _count(value)
                if n is not None:
                    out[name] = n
        reason = _field(payload, "finish_reason")
        if not reason:
            choices = _field(payload, "choices") or []
            reason = _field(choices[0], "finish_reason") if choices else None
        if isinstance(reason, str) and reason:
            out["finish"] = reason[:24]
    except Exception:  # noqa: BLE001
        pass
    return out


def record(
    *,
    identity: str = "",
    key_fingerprint: str = "",
    attempt: int = 0,
    outcome: str = "",
    kind: str = "",
    status_code: Any = None,
    started_at: Optional[float] = None,
    ended_at: Optional[float] = None,
    first_sign_at: Optional[float] = None,
    first_text_at: Optional[float] = None,
    waited_before_s: Optional[float] = None,
    chars_seen: Optional[int] = None,
    rest_s: Optional[float] = None,
    pool_waited_before_s: Optional[float] = None,
    call_id: str = "",
    rest_source: Optional[str] = None,
    record_type: str = "",
    channel: str = "",
    task: str = "",
    longest_quiet_s: Optional[float] = None,
    rescued: bool = False,
    rescues_asked: int = 0,
    role: str = "",
    entry: str = "",
    conv: str = "",
    bucket: str = "",
    leg_outcome: str = "",
    passed: str = "",
    first_audio_s: Optional[float] = None,
    usage: Optional[Dict[str, Any]] = None,
) -> None:
    """Write one attempt down. Fails silently, always.

    Called from the hot path of every API call, including the failing ones, so
    every branch here is guarded as one: an attempt that answered and could not
    be *written about* is still an attempt that answered.
    """
    global _silenced
    try:
        if _silenced or _off():
            return
        path = _destination()
        if path is None:
            _silenced = True
            return
        row = {
            "at": round(time.time(), 3),
            "identity": str(identity or "")[:120],
            # A hash the panel already shows. Never the key.
            "key": str(key_fingerprint or "")[:32],
            "attempt": int(attempt or 0),
            "outcome": str(outcome or "")[:24],
            "kind": str(kind or "")[:24],
            "status": status_code if isinstance(status_code, int) else None,
            "ms_total": _ms(None if (started_at is None or ended_at is None)
                            else ended_at - started_at),
            "ms_to_first_sign": _ms(None if (started_at is None or first_sign_at is None)
                                    else first_sign_at - started_at),
            "ms_to_first_text": _ms(None if (started_at is None or first_text_at is None)
                                    else first_text_at - started_at),
            "ms_waited_before": _ms(waited_before_s),
            "ms_elapsed_before": _ms(waited_before_s),
            "ms_pool_waited_before": _ms(pool_waited_before_s),
            "call_id": str(call_id or "")[:80],
            "chars_seen": int(chars_seen) if isinstance(chars_seen, int) else None,
            "rest_s": None if rest_s is None else round(float(rest_s), 1),
            # 1.8.1.0. Where ``rest_s`` came from, when it is worth saying —
            # today only the doubling ladder fills it, as ``"backoff.N"`` for
            # rung N, so a 4-second rest the ladder produced can be told
            # apart from a 4-second flat rest or a 4-second stated delay in
            # the same file. ``None`` otherwise, same convention as every
            # other optional field here: absent means nothing sized it this
            # way, not "unknown".
            "rest_source": str(rest_source)[:24] if rest_source else None,
        }
        if record_type:
            row["record_type"] = str(record_type)[:24]
        # 1.8.2.9 (decisions/0032 A6): which background job sent the attempt, so the share of a
        # model's requests that went to side jobs can be counted. Only on those rows: a chat row
        # reads exactly as it always did.
        if channel and channel != "main":
            row["channel"] = str(channel)[:16]
            row["task"] = str(task or "")[:40]
        # 1.8.4.3 (H2): a reply watched while it thought. Only on those rows, so every other row reads
        # exactly as it always did. No key, no text.
        if longest_quiet_s is not None or rescued:
            row["ms_longest_quiet"] = _ms(longest_quiet_s)
            row["rescued"] = bool(rescued)
        # 1.8.4.3 (L7): how many rescue legs (0-2) this reply asked; absent when none, so waste can be counted.
        if isinstance(rescues_asked, int) and rescues_asked > 0:
            row["rescues_asked"] = int(rescues_asked)
        # 1.9.0.7 (H9): every leg of a call writes one row when it ends - its role (lead, leg, probe, retry, aux),
        # the entry asked, the conversation (8 hex), the quota bucket and how the leg ended (won, lost, the core's
        # refusal kind, user_stop), so the real spend is measured. Only on those rows: older rows read unchanged.
        # 1.9.0.7 (H12 V2a): a speech request's time to its first audio, only on those rows.
        if first_audio_s is not None or channel == "voice":
            row["ms_to_first_audio"] = _ms(first_audio_s)
        # 1.9.1.1 K4: what the provider said the request was (prompt, cached, thought, output tokens; finish
        # reason), only when it said it: why a first word was fast (a cache hit) or an answer empty (its tokens
        # all thought, a length or safety finish) is read from it, never guessed. No text, no key.
        _put_usage(row, usage)
        if any((role, entry, leg_outcome)):
            row["role"] = str(role or "")[:12]
            row["entry"] = str(entry or "")[:120]
            row["conv"] = str(conv or "")[:8]
            row["bucket"] = str(bucket or "")[:120]
            row["leg_outcome"] = str(leg_outcome or "")[:24]
            if passed:              # 1.9.1.8: the models before the one that began the reply, and why
                row["passed"] = str(passed)[:400]
        from . import recorder

        # Rotates at the ceiling; a failed rotation or write is said once, and the next attempt tries
        # again (1.8.3.0) - it used to switch the instrument off for the rest of the process.
        recorder.append_line(path, CEILING_BYTES, json.dumps(row, ensure_ascii=False))
    except Exception as exc:
        # Said once, not on every call: an instrument that logs its own failure on every call
        # is louder than the thing it was measuring.
        try:
            from . import recorder

            recorder.failed_once(FILENAME, "record a call", exc)
        except Exception:
            pass
        logger.debug("kame: could not record a call", exc_info=True)


#: 1.9.0.7 (H9): ``record`` takes the leg fields (``role``, ``entry``, ``conv``, ``bucket``, ``leg_outcome``).
TAKES_LEG_FIELDS = True


def forget() -> None:
    """Re-enable writing. Tests, and a fresh start after the ceiling."""
    global _silenced
    _silenced = False


#: 1.8.2.5. How far back the recorded first-word times may seed the stream
#: backup trigger: older than this, a provider's load may have changed.
HISTORY_MAX_AGE_S = 7 * 24 * 3600.0

#: 1.8.2.5. The most samples kept per model when seeding.
HISTORY_PER_IDENTITY = 200


def first_word_history(now: Optional[float] = None) -> "dict":
    """``{identity: [seconds to first word, oldest first]}`` from this file.

    1.8.2.5: the stream backup trigger is learned from these, so a restart
    does not start the race cold — this file has been recording the owner's
    real first-word times since 1.6. Answered attempts only, the last
    ``HISTORY_PER_IDENTITY`` per model, none older than ``HISTORY_MAX_AGE_S``.
    Reads only; any failure returns what was read so far (usually nothing).
    """
    import json
    import time as _time
    from collections import deque

    now = _time.time() if now is None else now
    out: "dict" = {}
    path = _destination()
    if not path:
        return out
    try:
        from . import recorder

        # 1.8.3.0: the previous generation first, so "oldest first" holds across a rotation.
        files = recorder.generations(path)
    except Exception:
        files = [path] if os.path.isfile(path) else []
    try:
        for each in files:
            with open(each, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("outcome") != "answered":
                        continue
                    if row.get("channel") == "secondary":
                        continue  # 1.8.2.9: a title's first word is not the chat's
                    if row.get("rescued") is True:
                        # 1.8.4.3: a rescue answered. The row's first sign is the quiet leg's (what the
                        # user saw), and that leg may be another model's: not this identity's first word.
                        continue
                    # The first sign of work (text, tool call or reasoning) is what
                    # decides a race; the first word stands in where it was not kept.
                    ms = row.get("ms_to_first_sign") or row.get("ms_to_first_text")
                    at = row.get("at")
                    identity = row.get("identity")
                    if not identity or not isinstance(ms, (int, float)) or ms <= 0:
                        continue
                    if isinstance(at, (int, float)) and now - at > HISTORY_MAX_AGE_S:
                        continue
                    out.setdefault(identity, deque(maxlen=HISTORY_PER_IDENTITY)).append(ms / 1000.0)
    except OSError:
        logger.debug("kame: could not read call timings for the backup trigger", exc_info=True)
    return {identity: list(samples) for identity, samples in out.items()}


def quiet_history(now: Optional[float] = None) -> "dict":
    """``{identity: [longest quiet gap in seconds, oldest first]}`` from this file (1.8.4.3, F4).

    The twin of :func:`first_word_history` for the rows a watched reply wrote (``ms_longest_quiet``), so
    the quiet bound a model has learned survives a restart. Answered chat rows only, the same window and
    cap per model. Reads only; any failure returns what was read so far."""
    import json
    import time as _time
    from collections import deque

    now = _time.time() if now is None else now
    out: "dict" = {}
    path = _destination()
    if not path:
        return out
    try:
        from . import recorder

        files = recorder.generations(path)
    except Exception:
        files = [path] if os.path.isfile(path) else []
    try:
        for each in files:
            with open(each, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("outcome") != "answered" or row.get("channel") == "secondary":
                        continue
                    ms = row.get("ms_longest_quiet")
                    at = row.get("at")
                    identity = row.get("identity")
                    if not identity or not isinstance(ms, (int, float)) or isinstance(ms, bool) or ms <= 0:
                        continue
                    if isinstance(at, (int, float)) and now - at > HISTORY_MAX_AGE_S:
                        continue
                    out.setdefault(identity, deque(maxlen=HISTORY_PER_IDENTITY)).append(ms / 1000.0)
    except OSError:
        logger.debug("kame: could not read call timings for the quiet bound", exc_info=True)
    return {identity: list(samples) for identity, samples in out.items()}
