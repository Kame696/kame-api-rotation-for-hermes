"""1.9.0.7 H12 V1: the language of Hermes' own speech-to-text, from the user's written words.

The owner's voice turns were transcribed as English (local whisper, no language set) while he writes Portuguese.
KAME registers Hermes' public ``pre_transcription`` hook and returns ``{"language": code}`` only when Hermes has no
language of its own (the hook's ``language`` empty or ``auto``, no ``stt`` language in config, no
``HERMES_LOCAL_STT_LANGUAGE``) and the user's last three messages are clearly in one of pt/es/en/fr/de/it (at
least 20 words, the winner at least twice the runner-up). Nothing is written; the text itself is never kept."""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import textwrap
import types
from pathlib import Path

import pytest

from tests import test_1_8_2_5_stream_race as R

voice = importlib.import_module(f"{R.PACKAGE}.voice")
state = importlib.import_module(f"{R.PACKAGE}.state")

PT = [{"role": "user", "content": "oi, você pode me ajudar com isso? eu não sei como fazer"},
      {"role": "assistant", "content": "Sure."},
      {"role": "user", "content": "também quero saber se o arquivo está na pasta certa, porque não achei nada"},
      {"role": "user", "content": "obrigado, agora já está muito melhor e eu vou testar de novo com ela"}]
EN = [{"role": "user", "content": "can you help me with this? I do not know what the file is for and where it is"},
      {"role": "user", "content": "thanks, now it is better and we can test it again when they are here"}]
MIXED = [{"role": "user", "content": "eu não sei and the file is here, você pode me ajudar with this,"},
         {"role": "user", "content": "porque o arquivo is not there e eu também não sei what to do"}]


@pytest.fixture()
def config(monkeypatch, tmp_path):
    written = {}
    module = types.ModuleType("hermes_cli.config")
    module.load_config_readonly = lambda: written
    pkg = types.ModuleType("hermes_cli")
    pkg.config = module
    monkeypatch.setitem(sys.modules, "hermes_cli", pkg)
    monkeypatch.setitem(sys.modules, "hermes_cli.config", module)
    monkeypatch.delenv("HERMES_LOCAL_STT_LANGUAGE", raising=False)
    monkeypatch.setattr(state, "session_id", lambda: "S1")
    voice._LANG.clear()
    voice._LANG_LAST[0] = None
    yield written
    voice._LANG.clear()
    voice._LANG_LAST[0] = None


def test_a_portuguese_history_with_no_language_gives_pt(config):
    voice.note_user_text(PT)
    assert voice.pre_transcription(file_path="x.ogg", provider="local", model="base", language=None,
                                   prompt=None, source="voice") == {"language": "pt"}
    assert voice.pre_transcription(language="auto") == {"language": "pt"}


def test_an_english_history_gives_en(config):
    voice.note_user_text(EN)
    assert voice.pre_transcription(language="") == {"language": "en"}


@pytest.mark.parametrize("messages", [MIXED, [{"role": "user", "content": "oi tudo bem"}]], ids=["mixed", "short"])
def test_a_mixed_or_short_history_gives_none(config, messages):
    voice.note_user_text(messages)
    assert voice.pre_transcription(language="") is None


def test_a_language_the_user_set_always_wins(config, monkeypatch):
    voice.note_user_text(PT)
    assert voice.pre_transcription(language="en") is None, "Hermes' own stt.<provider>.language"
    config["stt"] = {"language": "en"}
    assert voice.pre_transcription(language="") is None, "stt.language"
    config["stt"] = {"provider": "local", "local": {"language": "en"}}
    assert voice.pre_transcription(language="") is None, "stt.local.language"
    config.clear()
    monkeypatch.setenv("HERMES_LOCAL_STT_LANGUAGE", "en")
    assert voice.pre_transcription(language="") is None, "the environment"


def test_the_hook_never_raises_and_keeps_no_text(config, monkeypatch):
    voice.note_user_text(PT)
    assert "você" not in json.dumps(voice._LANG, ensure_ascii=False)
    monkeypatch.setattr(state, "session_id", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert voice.pre_transcription(language="") is None
    voice.note_user_text(object())                  # garbage in: nothing raised
    assert voice.language_of(["", None]) is None


def test_another_conversation_reads_its_own_language(config, monkeypatch):
    voice.note_user_text(PT)
    monkeypatch.setattr(state, "session_id", lambda: "S2")
    voice.note_user_text(EN)
    assert voice.pre_transcription(language="") == {"language": "en"}
    monkeypatch.setattr(state, "session_id", lambda: "S1")
    assert voice.pre_transcription(language="") == {"language": "pt"}


def test_the_hook_is_registered_and_declared():
    import yaml
    manifest = yaml.safe_load((R.PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8"))
    assert "pre_transcription" in manifest["hooks"] and "pre_transcription" in manifest["provides_hooks"]

    class Ctx:
        def __init__(self):
            self.hooks = {}

        def register_hook(self, name, fn):
            self.hooks[name] = fn

        def __getattr__(self, name):
            return lambda *a, **k: None
    pkg = sys.modules[R.PACKAGE]
    ctx = Ctx()
    try:
        pkg.register(ctx)
    except Exception:  # noqa: BLE001 - only the hook list matters here
        pass
    assert ctx.hooks.get("pre_transcription") is not None


DEV_VENV = Path.home() / "dev" / "hermes-venv" / "Scripts" / "python.exe"
ROOTS = {
    "dev": Path.home() / "dev" / "hermes-agent",
    "v0.23.5": Path("C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_2026.7946.591.0_x64__sznbd6dv1j3v4"
                    "/app/resources/agent-payload/hermes-agent"),
}
HOST = textwrap.dedent("""
    import sys, json
    sys.path.insert(0, sys.argv[1])
    import hermes_cli.plugins as p
    from tools import transcription_command as tc
    p_hooks = getattr(p, "VALID_HOOKS", None) or getattr(p, "_VALID_HOOKS", None)
    ok_name = "pre_transcription" in (p_hooks or ()) or "pre_transcription" in open(p.__file__, encoding="utf-8").read()
    calls = []
    p.has_hook = lambda name: name == "pre_transcription"
    p.invoke_hook = lambda name, **kw: [{"language": "pt"}]
    model, lang, prompt = tc._apply_pre_transcription_hook(file_path="x.ogg", provider="local", model="base",
                                                            language=None, prompt=None, source="voice")
    print("RESULT " + json.dumps({"valid": ok_name, "language": lang, "model": model}))
""")


@pytest.mark.parametrize("tree", sorted(ROOTS))
def test_hermes_applies_the_returned_language(tree, tmp_path):
    root = ROOTS[tree]
    if not (DEV_VENV.exists() and root.exists()):
        pytest.skip(f"{tree} tree or the Hermes dev venv is not on this machine")
    if not (root / "tools" / "transcription_command.py").exists():
        pytest.skip(f"{tree} has no tools/transcription_command.py")
    env = dict(os.environ, HERMES_HOME=str(tmp_path))
    env.pop("PYTHONPATH", None)
    proc = subprocess.run([str(DEV_VENV), "-B", "-c", HOST, str(root)], capture_output=True, text=True,
                          timeout=180, env=env, cwd=str(tmp_path))
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, proc.stdout[-1500:] + proc.stderr[-3000:]
    out = json.loads(line[len("RESULT "):])
    assert out == {"valid": True, "language": "pt", "model": "base"}, out
