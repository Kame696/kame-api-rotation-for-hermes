"""Gemini listening through KAME's keys (1.8.4.2 V2) - a Hermes speech-to-text provider named ``kame-gemini``.

Why it exists: Hermes' voice mode listens with a local Whisper by default. On an 8 GB PC that took 7 s for
5 s of speech with 0.8 GB of memory free. A Gemini model transcribed a 4.8 s Portuguese clip in 1.7 s,
exactly (measured live 2026-11-11, the audio exactly as Desktop records it). This provider sends the
recording to Gemini on the keys the profile already keeps, rotated and rested by the same reader the chat
and the speech provider use, so a key resting for the chat rests for listening too.

Off by default: it is used only when the user sets ``stt.provider: kame-gemini`` in Hermes' config. The
language and a vocabulary hint come from Hermes (``language`` and ``stt.prompt``); the plugin adds no
setting. Listening never waits for a key to rest: a person has just spoken and is waiting, so a key back
in under two seconds is waited for once and anything longer ends the transcription at once with an error
envelope. One transcription has one budget of 30 s.

Rules kept here: the provider's stated retry number wins (refusals go through ``TRANSPORT._on_failure``);
reserve keys are last (``Carousel.select``); KAME never picks a model (the ``model`` argument, else
``stt.kame-gemini.model``, else Hermes' own auxiliary default for Gemini); no key, no audio and no
transcript text is printed, logged, put in an error or written anywhere.

Nothing here imports the host when the module loads: the host's base class and defaults are imported inside
the functions that need them, and a host without them gets ``None`` from ``make_provider`` (the plugin then
loads as before).
"""

from __future__ import annotations

import base64
import logging
import os
import time
from typing import Any, Dict, Optional

import httpx

from . import voice
from .core import beside

logger = logging.getLogger(__name__)

PROVIDER_NAME = "kame-gemini"
DISPLAY_NAME = "API Rotation Gemini listening"
#: 1.9.1.8: was gemini-3.6-flash. Measured on 2026-12-29 (Portuguese, English and both mixed): the Lite 2.6 s three times
#: of three, 3.6 refused, 16 s and silent for 41 s.
FALLBACK_MODEL = "gemini-3.5-flash-lite"

#: One transcription has one budget (the short wait counts against it).
UTTERANCE_BUDGET_S = 30.0
#: 1.9.1.8: a recording silent for this long (and a tenth of its own length) is asked of another model or key beside it.
BESIDE_S, BESIDE_PER_S = 4.0, 0.1
#: 1.9.1.9: requests of one recording out at the same time. Three silent ones held every place for 15 s and nothing was asked.
MOST_OUT = 5
#: The per-request timeouts (read/write/pool, connect), in seconds.
REQUEST_TIMEOUT_S = 25.0
CONNECT_TIMEOUT_S = 10.0
#: A key back in less than this is waited for (once); anything longer is an error at once.
SHORT_WAIT_S = voice.SHORT_WAIT_S
#: Larger files are refused before anything is sent (the request carries the audio inline).
MAX_BYTES = 15 * 1024 * 1024
#: At most this much of the host's vocabulary hint goes into the prompt.
PROMPT_HINT_MAX = 500

BASE_PROMPT = ("Transcribe this audio verbatim. Reply with the transcript only, no comments. Write each word in the "
               "language it was spoken in, even when languages are mixed; never translate.")

_MIME = {
    ".webm": "audio/webm", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg",
    ".wav": "audio/wav", ".mp3": "audio/mp3", ".flac": "audio/flac", ".aac": "audio/aac",
    ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aiff": "audio/aiff", ".aif": "audio/aiff",
}

#: Seams for tests; ``voice.HTTP_FACTORY`` is the HTTP seam (the same client factory speech uses).
_sleep = time.sleep
_monotonic = time.monotonic


class ListenError(RuntimeError):
    """A transcription that cannot succeed; its text is the error envelope's ``error`` (never a key)."""


class ListenHTTPError(Exception):
    """A refusal, in the shape ``core.evidence.harvest`` reads: status, the response with its body, a message."""

    def __init__(self, response: httpx.Response) -> None:
        self.status_code = response.status_code
        self.response = response
        self.message = f"Gemini API error (HTTP {response.status_code}): {voice._detail(response)}"
        super().__init__(self.message)


# --- configuration (read-only, never required) -------------------------------------------------------

def _stt_config() -> dict:
    try:
        from hermes_cli.config import load_config_readonly

        config = load_config_readonly()
        section = config.get("stt") if isinstance(config, dict) else None
        return section if isinstance(section, dict) else {}
    except Exception:
        return {}


def _configured_model() -> str:
    own = _stt_config().get(PROVIDER_NAME)
    value = own.get("model") if isinstance(own, dict) else ""
    return value.strip() if isinstance(value, str) else ""


def _default_model() -> str:
    """KAME's own default transcription model. 1.9.0.7 (Kame696/kame-api-rotation-for-hermes#3, the same rule as
    ``voice.DEFAULT_MODEL``): it used to be read from Hermes' private ``agent.auxiliary_client.
    _API_KEY_PROVIDER_AUX_MODELS``; the user's ``stt.kame-gemini.model`` still chooses another."""
    return FALLBACK_MODEL


def _identity(model: str, base_url: str) -> str:
    """1.9.0.2 (H3): the chat's health bucket for this model and endpoint (see ``voice._identity``)."""
    return voice._identity(model, base_url)


def _base_url() -> str:
    gemini = _stt_config().get("gemini")
    value = gemini.get("base_url") if isinstance(gemini, dict) else ""
    return (str(value or "").strip() or voice.DEFAULT_BASE_URL).rstrip("/")


# --- the request -------------------------------------------------------------------------------------

def _thinking_config(model: str) -> Optional[dict]:
    """No thinking for a transcript: ``thinkingBudget: 0`` on 2.5, ``thinkingLevel: minimal`` on 3 and later."""
    name = model.lower()
    if "gemini-2.5" in name:
        return {"thinkingBudget": 0}
    try:
        after = name.split("gemini-", 1)[1]
        major = int("".join(ch for ch in after.split(".", 1)[0].split("-", 1)[0] if ch.isdigit()) or "0")
    except (IndexError, ValueError):
        return None
    return {"thinkingLevel": "minimal"} if major >= 3 else None


def _prompt(language: Optional[str], hint: Any) -> str:
    text = BASE_PROMPT
    tag = str(language or "").strip()
    if tag:
        text += f" The speaker's language is probably {tag}."
    words = str(hint or "").strip()[:PROMPT_HINT_MAX].strip()
    if words:
        text += f" Words that may appear: {words}"
    return text


def _payload(prompt: str, mime: str, data: str, thinking: Optional[dict]) -> dict:
    config: Dict[str, Any] = {"temperature": 0}
    if thinking:
        config["thinkingConfig"] = thinking
    return {
        "contents": [{"role": "user", "parts": [
            {"text": prompt}, {"inlineData": {"mimeType": mime, "data": data}}]}],
        "generationConfig": config,
    }


def _text_of(response: httpx.Response) -> str:
    try:
        parts = response.json()["candidates"][0]["content"].get("parts") or []
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        # a candidate with no content is silence (finishReason OTHER / STOP with nothing), not an error
        try:
            candidates = response.json().get("candidates")
        except Exception:
            candidates = None
        if candidates:
            return ""
        raise ListenError("Gemini listening response was malformed") from None
    return "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict)).strip()


def _names_thinking(response: httpx.Response) -> bool:
    return response.status_code == 400 and "think" in voice._detail(response).lower()


class _ModelSpent(Exception):
    """1.9.0.3 (C6): one candidate model cannot answer this recording now; the next one is tried.

    ``kind`` is ``"resting"`` (its keys rest; ``back`` is when the first returns) or ``"refused"`` (every key
    refused it; ``last`` is the provider's last message)."""

    def __init__(self, kind: str, back: Optional[float] = None, last: str = "") -> None:
        super().__init__(kind)
        self.kind, self.back, self.last = kind, back, last


def _never_switch() -> bool:
    from . import settings

    return settings.switching_off()


def _candidates(model: str, base: str) -> list:
    """1.9.0.3 (C6): the models one recording may be tried on - ``[(model, identity)]``, the chosen one first.

    Audit V1: on 17/11 397 recordings were lost in 52 minutes, every one "every Gemini key is resting", while the
    chat answered on another Gemini model of the same list. Then come the Gemini models of the user's list, in
    its order (the main model and the fallback entries); no other provider, nobody is invented. With "Never" in
    force (or the no-fallback switch) the chosen model is the only one."""
    chosen = (model, _identity(model, base))
    found = [chosen]
    if _never_switch():
        return found
    try:
        from . import lanes
        from .chats import heads
        from .core import fallback_chain

        primary, chain = fallback_chain.read()
        # 1.9.1.8: the model picked in the chat before the settings' main; the ones marked "Reserve" last
        for entry in sorted(heads(primary) + list(chain), key=lanes.reserved):
            provider, _, rest = str(entry).partition(":")
            if provider != "gemini" or not rest:
                continue
            source = fallback_chain.entry_source(entry)
            written = (source[0] if source and source[0] else rest).strip()
            if not written:
                continue
            ident = _identity(written, base)
            if all(ident != other for _, other in found):
                found.append((written, ident))
    except Exception:
        logger.debug("kame: the fallback list could not be read for listening", exc_info=True)
    return found


class _Model:
    """One candidate model of one recording: how many of its requests are out, were sent, were refused busy."""

    def __init__(self, name: str, identity: str) -> None:
        self.name, self.identity = name, identity
        self.thinking = _thinking_config(name)
        self.out = self.sent = self.busy = 0
        self.asked: list = []                       # the keys now out
        self.spent: Optional[_ModelSpent] = None
        self.last = ""


class _Recording:
    """One recording: what is asked next, and one request. ``beside.first_answer`` keeps the clock.

    1.9.1.8 (the owner's lost recording, 2026-12-29): the chosen model keeps its place while it only refuses a key; a
    model that is overloaded or silent lets the next of the list go first, so one storm does not cost the recording."""

    def __init__(self, transport: Any, candidates: list, keys: list, base: str, prompt: str, mime: str, data: str) -> None:
        self.transport, self.engine = transport, transport.engine
        self.models = [_Model(name, identity) for name, identity in candidates]
        self.keys, self.base, self.prompt, self.mime, self.data = keys, base, prompt, mime, data
        self.waited, self.unreachable = False, 0
        self.hard: Optional[Exception] = None       # the first refusal that is about the request, not the key

    def next_try(self, out: int) -> Optional[tuple]:
        # 1.9.1.9: beside silent requests the chosen model goes again, unless one of its own is out or it refused more
        # often than there are silent ones (his recording of 2026-12-30, lost behind three silent models)
        def turn(model: _Model) -> int:
            return -1 if model is self.models[0] and not model.out and model.busy <= out > 0 else model.out + model.busy

        for model in sorted((m for m in self.models if m.spent is None), key=turn):
            key = self._key(model, out)
            if key:
                model.out, model.sent = model.out + 1, model.sent + 1
                model.asked.append(key)
                return model, key
        return None

    def _key(self, model: _Model, out: int) -> str:
        keys = [k for k in self.keys if k not in model.asked]
        if not keys or model.sent >= len(self.keys):
            if not model.out:
                model.spent = _ModelSpent("refused", None, model.last)
            return ""
        key, status = self.engine.select(model.identity, keys)
        if status == "EXHAUSTED":
            back = self.engine.next_recovery_seconds(model.identity, keys)
            if back is not None and back < SHORT_WAIT_S and not self.waited and not out:
                self.waited = True
                _sleep(max(0.0, back) + 0.05)
                return self._key(model, out)
            if not model.out:
                model.spent = _ModelSpent("resting", back)
            return ""
        if status == "EMPTY" or not key:
            raise ListenError("no Gemini key")
        return key

    def _post(self, model: _Model, key: str) -> str:
        thinking = model.thinking
        response = voice._http(self.base).post(
            f"{self.base}/models/{model.name}:generateContent",
            json=_payload(self.prompt, self.mime, self.data, thinking),
            timeout=httpx.Timeout(REQUEST_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            headers={"Content-Type": "application/json", "x-goog-api-key": key})
        if response.status_code == 200:
            return _text_of(response)
        response.read()
        if thinking and _names_thinking(response):
            # the model does not take this thinking setting: the same key, once more, without it
            model.thinking = None
            return self._post(model, key)
        raise ListenHTTPError(response)

    def ask(self, one: tuple) -> tuple:
        model, key = one
        attempt, sent_at = model.sent, _monotonic()
        voice._count_request(self.transport, model.identity)
        try:
            text = self._post(model, key)
        except (ListenHTTPError, httpx.HTTPError) as error:
            verdict = self._refused(model, key, error, attempt)
            voice._row(model.identity, key, attempt, verdict, sent_at, None, task="stt",
                       status=getattr(error, "status_code", None))
            raise beside.Refused(str(error)) from None
        finally:
            model.out -= 1
            model.asked.remove(key)
        self.engine.mark(model.identity, key, True)
        voice._row(model.identity, key, attempt, "answered", sent_at, None, task="stt")
        return model, text

    def _refused(self, model: _Model, key: str, error: Exception, attempt: int) -> str:
        try:
            verdict = self.transport._on_failure(model.identity, key, error, "listening", attempt, streamed=False)[0]
        except Exception:
            logger.debug("kame: listening refusal could not be read", exc_info=True)
            verdict = "raise"
        model.last = str(error)
        model.busy += isinstance(error, httpx.TimeoutException) or getattr(error, "status_code", 0) >= 500
        if isinstance(error, httpx.TransportError) and not isinstance(error, httpx.ReadTimeout):
            self.unreachable += 1
            if self.unreachable >= 2:
                raise ListenError(f"Gemini could not be reached ({type(error).__name__})") from None
        if verdict != "rotate":
            self.hard = self.hard or error
            model.spent = _ModelSpent("refused", None, model.last)
        return verdict


def _other_models(others: int) -> str:
    return f"{others} other model{'' if others == 1 else 's'}"


def _transcribe(file_path: str, model: str, language: Optional[str], hint: Any) -> str:
    """The transcript of one recording, on as many keys as the budget allows. Raises ``ListenError`` (or the
    provider's own refusal) when it cannot.

    1.9.0.3 (C6): when every key of the chosen model rests, the Gemini models of the user's list are tried in
    its order, inside the one budget of the recording (see :func:`_candidates`). 1.9.1.8: and when it is overloaded or
    silent, beside it (:class:`_Recording`)."""
    suffix = os.path.splitext(str(file_path))[1].lower()
    mime = _MIME.get(suffix)
    if mime is None:
        raise ListenError(f"unsupported audio type {suffix or 'without an extension'}")
    size = os.path.getsize(file_path)
    if size > MAX_BYTES:
        raise ListenError("audio file is larger than 15 MB")
    with open(file_path, "rb") as handle:
        data = base64.b64encode(handle.read()).decode("ascii")

    transport = voice._facade().TRANSPORT
    if not voice._facade().enabled():
        raise ListenError("API Rotation is off")   # 1.9.0.3 (C4): read in the Desktop voice error
    base = _base_url()
    keys = voice._keys()
    if not keys:
        raise ListenError("no Gemini key")
    candidates = _candidates(model, base)       # the first is the chosen model, in the chat's bucket (1.9.0.2 H3)
    run = _Recording(transport, candidates, keys, base, _prompt(language, hint), mime, data)
    started, length = time.perf_counter(), _seconds_of(size, suffix)
    try:
        won, text = beside.first_answer(run.next_try, run.ask, UTTERANCE_BUDGET_S, BESIDE_S + length * BESIDE_PER_S,
                                        most=MOST_OUT, clock=_monotonic)
    except beside.Late:
        raise ListenError("no Gemini key answered in time") from None
    except beside.NothingLeft:
        raise _nothing_heard(run, model) from None
    logger.info("kame: listened %.1f s of audio in %.1f s on %s%s", length, time.perf_counter() - started, won.name,
                "" if won is run.models[0] else f" instead of {model} ({_why_not(run.models[0])})")
    return text


def _why_not(model: _Model) -> str:
    if model.spent is not None:
        return "its keys rest" if model.spent.kind == "resting" else "it refused"
    return "overloaded" if model.busy else "silent"


def _nothing_heard(run: _Recording, model: str) -> Exception:
    """Why no model gave a transcript, in the words of the voice error Hermes shows."""
    from .core.carousel import format_duration

    if run.hard is not None:
        return run.hard
    spent = [m.spent for m in run.models if m.spent is not None]
    others = len(run.models) - 1
    resting = [why for why in spent if why.kind == "resting"]
    if resting:
        backs = [why.back for why in resting if why.back is not None]
        when = format_duration(min(backs)) if backs else "a moment"
        subject = f"every key of {model}" if not others else f"every key of {model} and of {_other_models(others)} of your list"
        return ListenError(f"{subject} is resting; the first is back in {when}")
    last = next((why.last for why in reversed(spent) if why.last), "")
    subject = f"every key of {model}" if not others else f"every key of {model} and of {_other_models(others)} of your list"
    return ListenError(f"{subject} refused this recording" +(f": {last}" if last else ""))


def _seconds_of(size: int, suffix: str) -> float:
    """A rough length for the log line only (compressed audio is about 2 KB per second)."""
    return size / (176400.0 if suffix == ".wav" else 2000.0)


# --- the provider -------------------------------------------------------------------------------------------

def make_provider() -> Optional[Any]:
    """The listening provider, or ``None`` on a host without ``agent.transcription_provider``."""
    try:
        from agent.transcription_provider import TranscriptionProvider
    except Exception:
        return None

    class KameGeminiListening(TranscriptionProvider):  # type: ignore[misc, valid-type]
        @property
        def name(self) -> str:
            return PROVIDER_NAME

        @property
        def display_name(self) -> str:
            return DISPLAY_NAME

        def is_available(self) -> bool:
            try:
                return bool(voice._facade().enabled() and voice._keys())
            except Exception:
                return False

        def default_model(self) -> Optional[str]:
            return _default_model()

        def list_models(self) -> list:
            default = _default_model()
            models = [{"id": default, "display": default}]
            chosen = _configured_model()
            if chosen and chosen != default:
                models.append({"id": chosen, "display": chosen})
            return models

        def transcribe(self, file_path, *, model=None, language=None, **extra) -> dict:
            try:
                chosen = (str(model).strip() if model else "") or _configured_model() or self.default_model()
                text = _transcribe(str(file_path), chosen, language, (extra or {}).get("prompt"))
                return {"success": True, "transcript": text, "provider": PROVIDER_NAME}
            except Exception as error:      # never raises: the host expects an envelope
                if isinstance(error, (ListenError, ListenHTTPError)):
                    message = str(error)
                else:
                    message = f"Gemini listening failed ({type(error).__name__})"
                # 1.9.0.3 (C6): a failed recording used to leave no line in the log at all (audit V1).
                try:
                    from .core.redact import redact

                    logger.warning("kame: listening failed on %s: %s", locals().get("chosen") or "?", redact(message))
                except Exception:  # pragma: no cover - a log line must never break the envelope
                    pass
                return {"success": False, "transcript": "", "provider": PROVIDER_NAME, "error": message}

    return KameGeminiListening()
