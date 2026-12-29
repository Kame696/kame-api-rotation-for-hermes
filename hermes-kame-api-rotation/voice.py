"""Gemini speech through KAME's keys (1.8.4.0 V1) - a Hermes speech provider named ``kame-gemini``.

Why it exists: Hermes' built-in ``gemini`` speech reads one key (``GEMINI_API_KEY``, else
``GOOGLE_API_KEY``) and sends it as it is. A profile that keeps fourteen keys on one
``GOOGLE_API_KEY`` line would send the whole line as one key, and the first sentence would fail.
Here that line is read as the keys it holds, every sentence is asked of the healthiest key, and a
refusal is read by the same reader the chat uses, so the key rests exactly as long as the provider
said and the same sentence goes to the next key.

Speech is not the chat: the reply's text is already on the screen. So speech never waits for a key
to rest. When every key rests it raises at once with the time the first one is back (a key back in
under two seconds is waited for, once), and Hermes shows its own speech error. One sentence has one
budget of 60 s, and a second transport error in it ends it at once.

The rotation switch stops speech too: with KAME's rotation off, a sentence raises
``SpeechUnavailable("API Rotation is off")``. The host does not fall back to another speech
provider by itself (voice mode calls ``synthesize`` without asking ``is_available``), so choose
another ``tts.provider`` in the profile if you want speech while rotation is off.

Rules kept here: the provider's stated retry number wins (refusals go through
``TRANSPORT._on_failure``); reserve keys are last (``Carousel.select``); KAME never picks a model
(the model is the owner's ``tts.model``, else Hermes' own default for Gemini speech); no key is
printed, logged, put in an error or written anywhere.

Nothing here imports the host when the module loads: the host's base class, defaults and key
resolver are imported inside the functions that need them, and a host without them gets ``None``
from ``make_provider`` (the plugin then loads as before).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import logging
import os
import threading
import time
import wave
from typing import Any, Iterator, List, Optional

import httpx

from .core import beside
from .core.redact import redact

logger = logging.getLogger(__name__)

PROVIDER_NAME = "kame-gemini"
DISPLAY_NAME = "API Rotation Gemini speech"
SAMPLE_RATE = 24000
#: 1.9.0.7 (Kame696/kame-api-rotation-for-hermes#3): KAME's own default speech model. It used to be read from
#: Hermes' ``tools.tts_tool_providers.DEFAULT_GEMINI_TTS_MODEL``, which is internal to Hermes (moved to
#: ``speech.synthesis.providers``); the user's ``tts.kame-gemini.model`` still chooses another.
#: 1.9.1.8: was gemini-2.5-flash-preview-tts. The same three sentences on 2026-12-29: 22 s, 25 s and nothing in 40 s;
#: this one 3.3 to 3.4 s each.
DEFAULT_MODEL = "gemini-3.8-flash-lite-tts"
FALLBACK_MODEL = DEFAULT_MODEL
DEFAULT_VOICE = "Kore"
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

#: A key back in less than this is waited for (once); anything longer is raised at once.
SHORT_WAIT_S = 2.0

#: One sentence has one budget (1.8.4.0 round 2, F8): a monotonic deadline that the short wait counts
#: against too. Each request's timeout is the smaller of the usual one and what is left. Without it a
#: sentence could spend 90 s on each of fourteen keys on an endpoint that does not answer.
SENTENCE_BUDGET_S = 60
#: 1.9.1.8: a sentence with no sound for this long is asked of one more key beside it; the first to speak is heard.
BESIDE_S = 6.0

#: The usual per-request timeouts (read/write/pool, connect), in seconds.
REQUEST_TIMEOUT_S = 90.0
CONNECT_TIMEOUT_S = 15.0

#: 1.9.1.6: a streamed sentence is handed over in half seconds of sound. Google sends 126 to 265 pieces a sentence
#: (measured 2026-12-23) and Hermes' player holds 64 of each sentence while the one before plays, then drops the rest.
PIECE_BYTES = SAMPLE_RATE * 2 // 2
#: A gateway without ``streamGenerateContent`` says so with one of these: the sentence is asked whole.
_NO_SUCH_WAY = (404, 405, 501)

#: Gemini's prebuilt voices.
VOICES = (
    "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe", "Autonoe",
    "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome", "Algenib", "Rasalgethi",
    "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird",
    "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat",
)

#: Seams for tests, so nothing patches httpx or ``time`` globally. ``HTTP_FACTORY(base_url)`` returns
#: the client to use (it is never closed here); ``_sleep`` is the one place this module waits.
HTTP_FACTORY: Any = None
_sleep = time.sleep
_monotonic = time.monotonic


class SpeechUnavailable(RuntimeError):
    """No key can speak right now (none configured, or every one is resting). Raised at once."""


class SpeechError(RuntimeError):
    """The provider answered, but not with audio."""


class SpeechHTTPError(Exception):
    """A refusal, in the shape ``core.evidence.harvest`` reads: status, the response with its body, a message."""

    def __init__(self, response: httpx.Response) -> None:
        self.status_code = response.status_code
        self.response = response
        self.message = f"Gemini speech API error (HTTP {response.status_code}): {_detail(response)}"
        super().__init__(self.message)


def _detail(response: httpx.Response) -> str:
    try:
        error = response.json().get("error")
        text = error.get("message") if isinstance(error, dict) else ""
    except Exception:
        text = ""
    return redact(text, limit=400) or "no detail"       # 1.9.1.6: Hermes shows it, and Google repeats a refused key


# --- keys -----------------------------------------------------------------------------------------

_SOURCE_LOCK = threading.Lock()
_SOURCE: Any = None          # (digest of the resolved text, _KeySource)


def _facade() -> Any:
    from . import facade

    return facade


def _resolve_raw() -> str:
    """Hermes' own answer for the Gemini speech key, else the profile's variable. May hold several keys."""
    try:
        from tools.tool_backend_helpers import resolve_provider_secret

        return str(resolve_provider_secret("GEMINI_API_KEY", "gemini")
                   or resolve_provider_secret("GOOGLE_API_KEY", "gemini") or "").strip()
    except Exception:
        secret = _facade().profile_secret
        return secret("GEMINI_API_KEY") or secret("GOOGLE_API_KEY")


def _keys() -> List[str]:
    """Every key speech may use: the resolved line split into keys, plus the pool's own rows."""
    global _SOURCE
    raw = _resolve_raw()
    digest = hashlib.sha256(f"{_facade()._home()}\n{raw}".encode("utf-8")).hexdigest()     # one per profile
    with _SOURCE_LOCK:
        if _SOURCE is None or _SOURCE[0] != digest:
            _SOURCE = (digest, _facade()._KeySource("gemini", raw))
        source = _SOURCE[1]
    return source.keys()


# --- configuration (read-only, never required) -------------------------------------------------------

def _tts_config() -> dict:
    try:
        from hermes_cli.config import load_config_readonly

        config = load_config_readonly()
        section = config.get("tts") if isinstance(config, dict) else None
        return section if isinstance(section, dict) else {}
    except Exception:
        return {}


def _configured_model() -> str:
    value = _tts_config().get("model")
    return value.strip() if isinstance(value, str) else ""


def _default_model() -> str:
    """KAME's own default speech model (no Hermes import, #3)."""
    return DEFAULT_MODEL


def _identity(model: str, base_url: str) -> str:
    """The health bucket for ``model`` on ``base_url`` - the one the chat uses for the same call.

    1.9.0.2 (H3, audit F4). This used to be ``"gemini:" + model`` while every chat call is
    ``gemini:<model>:<region>`` (1.8.2.3): the same keys and the same Google quota kept in two
    memories, so speech and transcription asked keys the chat knew were spent. Built here by the
    same two functions ``facade._FacadeCall`` uses. Shared by ``listen``.
    """
    from .core.carousel import Carousel
    from .core.region import parse_region

    region, _source = parse_region(base_url, model)
    return Carousel.identity("gemini", model, region)


def _base_url() -> str:
    gemini = _tts_config().get("gemini")
    value = gemini.get("base_url") if isinstance(gemini, dict) else ""
    base = str(value or "").strip() or DEFAULT_BASE_URL
    return base.rstrip("/")


# --- the request ---------------------------------------------------------------------------------------

_CLIENT_LOCK = threading.Lock()
_CLIENTS: dict = {}          # base URL -> the one client speech uses for it


def _http(base_url: str) -> Any:
    """The client to use: the injected one, else one per base URL, made once and kept.

    Hermes' ``build_keepalive_http_client`` returns a NEW ``httpx.Client`` on every call (sync
    clients without a proxy share one transport underneath; proxy-backed ones get their own pool).
    Asking it per sentence and never closing the result would leave a client, and behind a proxy a
    connection pool, behind every sentence. So the client is made once per base URL and reused,
    which keeps Hermes' pool and proxy policy and never grows."""
    if HTTP_FACTORY is not None:
        return HTTP_FACTORY(base_url)
    with _CLIENT_LOCK:
        client = _CLIENTS.get(base_url)
        if client is None:
            client = _facade()._keepalive_http(base_url)
            if client is None:
                client = httpx.Client(timeout=httpx.Timeout(90.0, connect=15.0))
            _CLIENTS[base_url] = client
        return client


def _language() -> str:
    """The speech language the user set, or ``""`` (the model picks, as before 1.8.4.2).

    ``tts.kame-gemini.language`` beats ``tts.language``. Only a plausible language tag is kept: at most 35
    characters, letters, digits and ``-`` (``pt-BR``, ``en-US``, ``cmn-CN``); anything else is ignored."""
    config = _tts_config()
    own = config.get(PROVIDER_NAME)
    for value in ((own.get("language") if isinstance(own, dict) else None), config.get("language")):
        if isinstance(value, str):
            tag = value.strip()
            if tag and len(tag) <= 35 and all(c.isascii() and (c.isalnum() or c == "-") for c in tag):
                return tag
            if tag:
                return ""       # a value was set and it is not a tag: ignored, the next key is not tried
    return ""


def _payload(text: str, voice: str, language: str = "") -> dict:
    speech: dict = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}
    if language:
        speech["languageCode"] = language       # 1.8.4.2 (V3): live, Gemini speech accepts "pt-BR"
    return {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": speech,
        },
    }


def _pcm_of(response: httpx.Response) -> bytes:
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        part = next((p for p in parts if "inlineData" in p or "inline_data" in p), None)
        data = (part.get("inlineData") or part.get("inline_data") or {}).get("data", "") if part else ""
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        raise SpeechError(f"Gemini speech response was malformed: {type(error).__name__}") from None
    if not data:
        raise SpeechError("Gemini speech returned no audio")
    try:
        return base64.b64decode(data)
    except (binascii.Error, ValueError):
        raise SpeechError("Gemini speech returned audio that could not be decoded") from None


def _count_request(transport: Any, identity: str) -> None:
    """Count the request where the chat counts requests (E5/E6). A counter never costs a sentence."""
    try:
        transport._count_request(None, identity)
    except Exception:  # pragma: no cover - a counter
        logger.debug("kame: speech request not counted", exc_info=True)


#: F12 (measured live 2026-11-08): Google's own words when the speech model answered a sentence as
#: chat instead of speaking it ("Hello there." sent bare). The same sentence also came back as a 200
#: with ``finishReason: OTHER`` and no content. Both are the sentence, not the key.
_NO_SPEECH_400 = "Model tried to generate text"

#: How each try of one sentence is framed: as Hermes sends it (bare); in Hermes' own TRANSCRIPT frame
#: (``tools/tts_tool_providers.py::_compose_gemini_tts_prompt``); as ``Say: "..."``. Measured: the
#: last two turned the failing sentence into 0.85 s of speech, and the frame itself is not spoken
#: (the same sentence was as long or shorter framed than bare).
_FRAMINGS = (
    lambda text: text,
    lambda text: "Synthesize speech from the TRANSCRIPT only.\n\n#### TRANSCRIPT\n" + text,
    lambda text: 'Say: "' + text + '"',
)


def _row(identity: str, key: str, attempt: int, outcome: str, sent_at: float, audio_at: Optional[float],
         status: Any = None, task: str = "tts") -> None:
    """1.9.0.7 (H12 V2a): one ``calls.jsonl`` row per speech request (channel ``voice``) with the time to its first
    audio, so a slow voice turn can be told from a slow chat. No key and no text. Never raises."""
    try:
        from . import timings
        from .core.carousel import fingerprint

        ended = _monotonic()
        timings.record(identity=identity, key_fingerprint=fingerprint(key), attempt=attempt, outcome=outcome,
                       status_code=status, started_at=sent_at, ended_at=ended, channel="voice", task=task,
                       first_audio_s=(None if audio_at is None else audio_at - sent_at))
    except Exception:  # pragma: no cover - a row never costs a sentence
        logger.debug("kame: could not write the speech row", exc_info=True)


def _no_speech(response: httpx.Response) -> bool:
    """A 400 in which Google says the model wrote text instead of speech."""
    return response.status_code == 400 and _NO_SPEECH_400 in _detail(response)


def _refused(response: httpx.Response) -> Exception:
    if _no_speech(response):
        return SpeechError("Gemini speech wrote text instead of speaking this sentence")
    return SpeechHTTPError(response)


def _pcm_in(event: str) -> bytes:
    """The sound in one event of a stream; none in the events that only close it. An event may carry an error."""
    try:
        said = json.loads(event)
        error = said.get("error")
        parts = [] if error else said["candidates"][0]["content"]["parts"]
        sound = b"".join(base64.b64decode((p.get("inlineData") or p.get("inline_data") or {}).get("data", "")) for p in parts)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return b""
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        raise _refused(httpx.Response(code if isinstance(code, int) and 400 <= code < 600 else 500, json=said))
    return sound


def _ask(base: str, model: str, key: str, body: dict, left: float, whole: bool) -> Iterator[bytes]:
    """One request's sound: whole, or as Google makes it, in pieces of ``PIECE_BYTES`` (1.9.1.6)."""
    way = "generateContent" if whole else "streamGenerateContent?alt=sse"
    with _http(base).stream(
            "POST", f"{base}/models/{model}:{way}", json=body,
            timeout=httpx.Timeout(min(REQUEST_TIMEOUT_S, left), connect=min(CONNECT_TIMEOUT_S, left)),
            headers={"Content-Type": "application/json", "x-goog-api-key": key}) as response:
        if response.status_code != 200:
            response.read()
            raise _refused(response)
        if "event-stream" not in response.headers.get("content-type", ""):
            response.read()
            yield _pcm_of(response)
            return
        sound, silent = b"", True
        for line in response.iter_lines():
            sound += _pcm_in(line[5:]) if line.startswith("data:") else b""
            if len(sound) >= PIECE_BYTES:
                silent = False
                yield sound
                sound = b""
        if sound:
            yield sound
        elif silent:
            raise SpeechError("Gemini speech returned no audio")


def _free_key(engine: Any, identity: str, keys: List[str], waited: bool) -> str:
    """The next key, or ``""`` after the one short wait a sentence allows itself. Raises when no key can speak now."""
    from .core.carousel import format_duration

    key, status = engine.select(identity, keys)
    if status == "EMPTY" or not key:
        raise SpeechUnavailable("no Gemini key")
    if status != "EXHAUSTED":
        return key
    back = engine.next_recovery_seconds(identity, keys)
    if back is not None and back < SHORT_WAIT_S and not waited:
        _sleep(max(0.0, back) + 0.05)
        return ""
    when = format_duration(back) if back is not None else "a moment"
    raise SpeechUnavailable(f"every Gemini key is resting; the first is back in {when}")


class _Asked:
    """One try of a sentence (1.9.1.8): ``key`` first and, while nothing is heard for ``BESIDE_S``, one more key beside
    it. ``key`` ends as the one that spoke, or the last one refused; ``_speak`` reads a refusal as it always did."""

    def __init__(self, transport: Any, identity: str, keys: List[str], key: str, attempt: int) -> None:
        self.transport, self.identity, self.keys = transport, identity, keys
        self.key, self.attempt = key, attempt
        self.out: List[str] = []
        self.refused = False

    def _next(self, out: int) -> Optional[str]:
        if self.refused:
            return None
        key = self.key
        if out:
            key, status = self.transport.engine.select(self.identity, [k for k in self.keys if k not in self.out])
            if status in ("EMPTY", "EXHAUSTED") or not key:
                return None
            _count_request(self.transport, self.identity)
        self.out.append(key)
        return key

    def _open(self, ask: Any, key: str) -> tuple:
        sent_at = _monotonic()
        try:
            sounds = ask(key)
            return key, sounds, next(sounds, b"")
        except (SpeechError, SpeechHTTPError, httpx.HTTPError) as error:
            self.refused = True
            self.out.remove(key)
            if self.out:                # the other one is still out: this key rests, the sentence goes on
                self._rest(key, error, sent_at)
            else:
                self.key = key
            raise beside.Refused() from error

    def _rest(self, key: str, error: Exception, sent_at: float) -> None:
        if isinstance(error, SpeechError):
            return
        try:
            self.transport._on_failure(self.identity, key, error, "speech", self.attempt, streamed=False)
        except Exception:
            logger.debug("kame: speech refusal could not be read", exc_info=True)
        _row(self.identity, key, self.attempt, "rotate", sent_at, None, status=getattr(error, "status_code", None))

    def sounds(self, ask: Any, left: float) -> Iterator[bytes]:
        try:
            self.key, sounds, first = beside.first_answer(
                self._next, lambda key: self._open(ask, key), left, BESIDE_S, most=2,
                unused=lambda late: late[1].close(), clock=_monotonic)
        except beside.NothingLeft as none:
            raise (none.last.__cause__ if none.last is not None else None) or SpeechUnavailable("no Gemini key") from None
        except beside.Late:
            raise SpeechUnavailable("no Gemini key answered in time") from None
        if first:
            yield first
        yield from sounds


def _speak(text: str, voice: str, model: str, whole: bool = False) -> Iterator[bytes]:
    """One sentence as 24 kHz mono 16-bit PCM, on as many keys as it takes (at most one try per key).

    One sentence has one budget (``SENTENCE_BUDGET_S``, the short wait included), and a second
    transport error in the same sentence ends it at once: the endpoint cannot be reached, and
    fourteen more keys would not change that. A refusal is not a transport error: those keep the
    one-try-per-key walk.

    1.9.1.6: the sound is given as it is made, unless ``whole``. A request that breaks after the first sound is
    asked of the next key, and what was heard already is left out of its answer."""
    transport = _facade().TRANSPORT
    # F9: the rotation switch stops speech too. The host does not ask ``is_available`` before it
    # calls ``synthesize`` in voice mode, so the provider cannot rely on being skipped.
    if not _facade().enabled():
        raise SpeechUnavailable("API Rotation is off")   # 1.9.0.3 (C4)
    engine = transport.engine
    base = _base_url()
    identity = _identity(model, base)        # 1.9.0.2 (H3): the chat's bucket
    keys = _keys()
    if not keys:
        raise SpeechUnavailable("no Gemini key")
    deadline = _monotonic() + SENTENCE_BUDGET_S
    language = _language()
    framing = heard = 0
    attempt, waited, last, unreachable = 0, False, "", 0
    # A reframed try is not a key's turn (F12): the key was not at fault. The framings and the
    # sentence's budget bound it.
    while attempt - framing < len(keys):
        left = deadline - _monotonic()
        if left <= 0:
            raise SpeechUnavailable("no Gemini key answered in time")
        key = _free_key(engine, identity, keys, waited)
        if not key:
            waited = True
            continue
        attempt += 1
        _count_request(transport, identity)
        body = _payload(_FRAMINGS[framing](text), voice, language)
        sent_at, audio_at, again = _monotonic(), None, heard
        left = max(0.001, deadline - _monotonic())
        asked = _Asked(transport, identity, keys, key, attempt)
        try:
            for sound in asked.sounds(lambda one: _ask(base, model, one, body, left, whole), left):
                key = asked.key
                audio_at = _monotonic() if audio_at is None else audio_at
                new, again = sound[again:], max(0, again - len(sound))
                heard += len(new)
                if new:
                    yield new
        except GeneratorExit:       # the listener stopped it: the key did its part
            engine.mark(identity, key, True)
            _row(identity, key, attempt, "answered", sent_at, audio_at)
            raise
        except SpeechError as error:
            # F12: the key answered; the sentence was not spoken. The key is not at fault and does not
            # rest; the next try (the next key, inside this sentence's budget) is framed differently.
            key = asked.key
            _row(identity, key, attempt, "no_speech", sent_at, None)
            engine.mark(identity, key, True)
            framing += 1
            if framing >= len(_FRAMINGS):
                raise SpeechError(f"Gemini speech gave no audio for this sentence ({error})") from None
            continue
        except (SpeechHTTPError, httpx.HTTPError) as error:
            if not whole and getattr(error, "status_code", None) in _NO_SUCH_WAY:
                whole, attempt = True, attempt - 1
                continue
            key = asked.key
            try:
                verdict = transport._on_failure(identity, key, error, "speech", attempt, streamed=False)[0]
            except Exception:
                logger.debug("kame: speech refusal could not be read", exc_info=True)
                verdict = "raise"
            _row(identity, key, attempt, verdict, sent_at, None,
                 status=getattr(getattr(error, "response", None), "status_code", None))
            if isinstance(error, httpx.TransportError):
                unreachable += 1
                if unreachable >= 2:
                    # the key above rested as the chat's reader decided; the sentence ends here
                    raise SpeechUnavailable(
                        f"Gemini speech could not be reached ({type(error).__name__})") from None
            if verdict == "rotate":
                last = str(error)
                continue
            raise
        engine.mark(identity, key, True)
        _row(identity, key, attempt, "answered", sent_at, audio_at)
        return
    raise SpeechUnavailable("every Gemini key refused this sentence" + (f": {last}" if last else ""))


# --- 1.9.0.7 (H12 V1): the language of Hermes' own speech-to-text ------------------------------------------

#: A few very common words per language. A word counts for a language only when no other language here has it
#: (``de``, ``que``, ``la`` say nothing), so the vote is between words that tell languages apart.
_STOPWORDS = {
    "pt": "n\u00e3o que de o a os as um uma \u00e9 eu voc\u00ea isso com para por mas se na no do da em como mais meu minha est\u00e1 "
          "tamb\u00e9m muito j\u00e1 ele ela n\u00f3s foi tem s\u00e3o sim obrigado obrigada aqui agora ent\u00e3o porque quando onde",
    "es": "que de el la los las un una es yo t\u00fa usted eso con para por pero si en como m\u00e1s mi est\u00e1 tambi\u00e9n muy ya \u00e9l "
          "ella nosotros fue tiene son s\u00ed gracias y del al lo qu\u00e9 aqu\u00ed ahora entonces porque cuando donde",
    "en": "the and is are you i it that this with for not but if in on of to what my your was have do can yes "
          "thanks be a an we they here now then because when where",
    "fr": "le la les un une est je tu vous que de des et pour pas mais si dans sur avec ce cette il elle nous \u00eatre "
          "oui merci du au qui ici maintenant alors parce quand o\u00f9",
    "de": "der die das und ist ich du sie nicht mit f\u00fcr aber wenn in auf von zu was mein ein eine ja danke es wir "
          "sind den dem auch hier jetzt dann weil wann wo",
    "it": "il lo la gli le un una \u00e8 io tu che di e per non ma se in su con questo mio sono s\u00ec grazie del della anche "
          "molto noi qui adesso allora perch\u00e9 quando dove",
}


def _unique_words() -> dict:
    sets = {lang: set(words.split()) for lang, words in _STOPWORDS.items()}
    out = {}
    for lang, words in sets.items():
        others = set().union(*(w for other, w in sets.items() if other != lang))
        out[lang] = words - others
    return out


_UNIQUE = _unique_words()
#: The vote: the last this many user messages, at least this many words, and the winner at least this many times
#: the runner-up's votes (and at least ``LANG_MIN_VOTES``).
LANG_MESSAGES = 3
LANG_MIN_WORDS = 20
LANG_MARGIN = 2.0
LANG_MIN_VOTES = 2
_LANG_LOCK = threading.Lock()
#: conversation (``state.session_id``) -> the language its user writes in, or None when it is not clear. No text kept.
_LANG: "dict" = {}
_LANG_LAST: list = [None]


def _user_texts(messages: Any) -> List[str]:
    out: List[str] = []
    for message in reversed(list(messages or [])):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            out.append(content)
        elif isinstance(content, list):
            out.append(" ".join(str(p.get("text") or "") for p in content if isinstance(p, dict)))
        if len(out) >= LANG_MESSAGES:
            break
    return out


def language_of(texts: List[str]) -> Optional[str]:
    """The language of the user's last messages by a stopword vote among pt/es/en/fr/de/it, or ``None`` when it is
    not clear (fewer than ``LANG_MIN_WORDS`` words, or no winner by ``LANG_MARGIN``)."""
    import re

    words = [w for text in texts for w in re.findall(r"[^\W\d_]+", str(text or "").lower())]
    if len(words) < LANG_MIN_WORDS:
        return None
    votes = sorted(((sum(1 for w in words if w in unique), lang) for lang, unique in _UNIQUE.items()), reverse=True)
    (best, lang), second = votes[0], votes[1][0]
    if best >= LANG_MIN_VOTES and best >= LANG_MARGIN * second:
        return lang
    return None


def note_user_text(messages: Any) -> None:
    """The chat's request carries the user's own words: keep only the language they are in, for this
    conversation (never the text). Never raises."""
    try:
        from . import state

        lang = language_of(_user_texts(messages))
        sid = state.session_id()
        with _LANG_LOCK:
            _LANG.pop(sid, None)
            _LANG[sid] = lang
            _LANG_LAST[0] = lang
            while len(_LANG) > 64:
                _LANG.pop(next(iter(_LANG)))
    except Exception:  # pragma: no cover - a guess must never cost a reply
        logger.debug("kame: could not read the language of the chat", exc_info=True)


def _stt_language_set() -> bool:
    """Did the user set a speech-to-text language himself (``stt.language``, ``stt.<provider>.language`` or
    ``HERMES_LOCAL_STT_LANGUAGE``)? Read-only."""
    if str(os.environ.get("HERMES_LOCAL_STT_LANGUAGE") or "").strip():
        return True
    try:
        from hermes_cli.config import load_config_readonly

        config = load_config_readonly()
        stt = config.get("stt") if isinstance(config, dict) else None
        if not isinstance(stt, dict):
            return False
        if str(stt.get("language") or "").strip():
            return True
        provider = str(stt.get("provider") or "").strip()
        section = stt.get(provider) if provider else None
        return isinstance(section, dict) and bool(str(section.get("language") or "").strip())
    except Exception:
        return True          # unknown: never override what the user may have set


def pre_transcription(**kwargs: Any) -> Optional[dict]:
    """Hermes' public ``pre_transcription`` hook: ``{"language": code}`` for its own transcription when Hermes has
    no language of its own (the hook's ``language`` empty or ``auto``, no ``stt`` language set) and the user's
    last messages are clearly in one language; else ``None``. Nothing is written. Never raises."""
    try:
        given = str(kwargs.get("language") or "").strip().lower()
        if given not in ("", "auto"):
            return None
        if _stt_language_set():
            return None
        from . import state

        sid = state.session_id()
        with _LANG_LOCK:
            lang = _LANG.get(sid) if sid in _LANG else _LANG_LAST[0]
        return {"language": lang} if lang else None
    except Exception:
        return None


def wrap_wav(pcm: bytes) -> bytes:
    """Raw PCM as a RIFF WAV: 24000 Hz, 16-bit, mono."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)
    return buffer.getvalue()


# --- the provider -------------------------------------------------------------------------------------------

def make_provider() -> Optional[Any]:
    """The speech provider, or ``None`` on a host without ``agent.tts_provider.TTSProvider``."""
    try:
        from agent.tts_provider import TTSProvider
    except Exception:
        return None

    class KameGeminiSpeech(TTSProvider):  # type: ignore[misc, valid-type]
        streams_pcm = True
        stream_sample_rate = SAMPLE_RATE

        @property
        def name(self) -> str:
            return PROVIDER_NAME

        @property
        def display_name(self) -> str:
            return DISPLAY_NAME

        @property
        def voice_compatible(self) -> bool:
            return True

        def is_available(self) -> bool:
            try:
                return bool(_facade().enabled() and _keys())
            except Exception:
                return False

        def list_voices(self) -> list:
            return [{"id": voice, "display": voice} for voice in VOICES]

        def default_voice(self) -> Optional[str]:
            return DEFAULT_VOICE

        def default_model(self) -> Optional[str]:
            return _default_model()

        def list_models(self) -> list:
            default = _default_model()
            models = [{"id": default, "display": default}]
            chosen = _configured_model()
            if chosen and chosen != default:
                models.append({"id": chosen, "display": chosen})
            return models

        def synthesize(self, text, output_path, *, voice=None, model=None, speed=None, format="mp3", **extra) -> str:
            pcm = b"".join(_speak(str(text), voice or DEFAULT_VOICE, model or self.default_model(), whole=True))
            root, extension = os.path.splitext(str(output_path))
            written = str(output_path) if extension.lower() == ".wav" else root + ".wav"
            with open(written, "wb") as handle:
                handle.write(wrap_wav(pcm))
            return written

        def stream(self, text, *, voice=None, model=None, format="opus", **extra) -> Iterator[bytes]:
            if str(format).lower() != "pcm":
                raise NotImplementedError("kame-gemini streams raw PCM only; use synthesize for other formats")
            return self._chunks(str(text), voice or DEFAULT_VOICE, model or self.default_model())

        @staticmethod
        def _chunks(text: str, voice: str, model: str) -> Iterator[bytes]:
            yield from _speak(text, voice, model)

    return KameGeminiSpeech()
