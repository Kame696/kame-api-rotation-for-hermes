"""1.9.1.6: a key KAME holds is in nothing it writes or says, whatever the key looks like (review of 2026-12-23, K4, K5, K7 to
K10). The redactor knew keys by their shape, and Fireworks', a gateway's 20 letters or the second half of a z.ai key have
none; the exact key is known: KAME asks with it. Every key here is invented. Agent Zero's twin: test_v1_9_1_6_a_key_is_never_told.
"""
from __future__ import annotations

import importlib
import json
import random
import string
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

G.load_plugin(ROOT / "hermes-kame-api-rotation")
_M = {n: importlib.import_module(f"{G.PACKAGE}.{n}") for n in (
    "core.redact", "core.carousel", "recorder", "voice", "control", "settings", "commands", "envsync")}
_R = random.Random(1916)


def letters(n, of=string.ascii_letters + string.digits):
    return "".join(_R.choice(of) for _ in range(n))


KEYS = {"fireworks": "fw_" + letters(24), "a gateway's 20": "gw" + letters(18), "letters only": letters(40, string.ascii_letters),
        "z.ai": letters(32, "0123456789abcdef") + "." + letters(16),
        "ollama cloud": letters(32, "0123456789abcdef") + "." + letters(24), "google": "AIzaSy" + letters(33)}
SAY = ["Incorrect API key provided: {k}. You can find it in the console.", "Invalid token '{k}'",
       '{{"error": {{"message": "The key {k} was not found", "code": 401}}}}', "Consumer 'api_key:{k}' has been suspended."]


def left(key, text):
    """The longest piece of the key that is still in the text."""
    return max((n for n in range(6, len(key) + 1) for i in range(len(key) - n + 1) if key[i:i + n] in text), default=0)


@pytest.mark.parametrize("name", list(KEYS))
@pytest.mark.parametrize("words", SAY)
def test_the_exact_key_is_taken_out_of_what_a_provider_said(name, words):
    key = KEYS[name]
    _M["core.carousel"].fingerprint(key)          # KAME asked with it: every request's key is named so
    said = _M["core.redact"].redact(words.format(k=key))
    assert left(key, said) == 0, said
    half = key.split(".")[-1]
    assert left(half, _M["core.redact"].redact(f"unknown key {half}")) == 0


def test_the_words_of_an_error_stay():
    _M["core.carousel"].fingerprint(KEYS["fireworks"])
    text = "Quota exceeded for metric GenerateRequestsPerDayPerProjectPerModel-FreeTier, limit: 20, model: gemini-3.8-flash"
    assert _M["core.redact"].redact(text) == text


def test_what_is_held_is_bounded_and_short_words_are_not():
    held = _M["core.redact"]
    for n in range(3000):
        held.hold(f"invented-key-number-{n:06d}")
    held.hold("ollama")
    held.hold("")
    assert len(held._HELD) <= held._HELD_MOST and held.redact("ollama is not running") == "ollama is not running"


def test_the_refusal_logs_fields_are_scrubbed_before_they_are_read(monkeypatch, tmp_path):
    state = importlib.import_module(G.PACKAGE + ".state")
    monkeypatch.setattr(state, "state_dir", lambda *a, **k: tmp_path)
    key = KEYS["google"]
    rec = _M["recorder"]
    monkeypatch.setenv(rec.DISABLE_ENV, "0")
    words = '{"error":{"details":[{"reason":"key %s is not valid","domain":"googleapis.com"}]}}' % key
    rec.record(provider="p", model="m", status_code=400, error_message=words, error=ValueError("x"))
    row = (tmp_path / rec.FILENAME).read_text(encoding="utf-8")
    assert json.loads(row)["fields"] and left(key, row) == 0, row


@pytest.mark.parametrize("name", ["google", "a gateway's 20"])
def test_a_voice_error_reaches_hermes_without_the_key(name):
    key = KEYS[name]
    _M["core.carousel"].fingerprint(key)
    body = {"error": {"message": f"API key {key} not valid. Please pass a valid API key."}}
    said = _M["voice"]._detail(SimpleNamespace(json=lambda: body))
    assert left(key, said) == 0 and "not valid" in said


@pytest.mark.parametrize("typed", ["{k}", "{k},{k}2", "import {k}", "import gemini {k}"])
@pytest.mark.parametrize("name", list(KEYS))
def test_a_key_pasted_in_the_wrong_place_is_not_repeated(typed, name):
    out = _M["commands"].handle(typed.format(k=KEYS[name]))
    assert left(KEYS[name].lower(), out.lower()) == 0, out
    assert "import" in out


@pytest.mark.parametrize("setting", ["max_hold_seconds", "rotation_disabled", "model_switch"])
def test_a_key_pasted_into_a_setting_is_not_repeated(setting):
    names = [n for n in _M["settings"].ALL_NUMBERS] if setting == "max_hold_seconds" else [setting]
    for name in names[:3]:
        _value, words = _M["settings"].parse(name, KEYS["letters only"])
        assert words and left(KEYS["letters only"].lower(), words.lower()) == 0, words


@pytest.mark.parametrize("name", list(KEYS))
def test_a_key_given_as_a_settings_name_is_not_written_down(monkeypatch, tmp_path, name):
    state = importlib.import_module(G.PACKAGE + ".state")
    monkeypatch.setattr(state, "state_dir", lambda *a, **k: tmp_path)
    key = KEYS[name]
    ok, words = _M["control"]._apply("set", key, "1")
    assert not ok and left(key, words) == 0 and left(key, _M["settings"].parse(key, "1")[1]) == 0
    _M["control"]._record({"action": "set", "key": key, "ok": ok, "detail": words, "at": 1.0})
    text = (tmp_path / _M["control"].CHANGES_FILENAME).read_text(encoding="utf-8")
    assert left(key, text) == 0 and '"action": "set"' in text
    assert _M["settings"].parse("max_hold_secs", "1")[1].startswith("max_hold_secs is not"), "a name typed wrong is said back"


def test_removing_the_keys_names_the_copies_that_still_hold_them(monkeypatch, tmp_path):
    monkeypatch.setattr(_M["commands"], "_auth_store_path", lambda: tmp_path / "auth.json")
    row = {"provider": "gemini", "var": "GEMINI_API_KEY", "removed": 2, "fingerprints": [], "unsuppressed": False,
           "env": "absent", "held": 0, "auth_backup": None}
    assert ".bak" not in _M["envsync"].describe_removal([row])
    (tmp_path / "auth.json.kame-20261223-180000.bak").write_text("{}", encoding="utf-8")
    said = _M["envsync"].describe_removal([row])
    assert "auth.json.kame-*.bak" in said and str(tmp_path) in said
