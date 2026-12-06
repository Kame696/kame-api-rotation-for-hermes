"""1.9.0.7 H8b: the session and cron reads go through Hermes' public names (catalog review of #159044).

* the conversation id (the live line's and the walk permits' key) is ``gateway.session_context.get_session_env``
  (``plugin_api.json``). Its ``os.environ`` fallback can name the last session of the process in a thread with no
  context: the cost is cosmetic (that chat's live line), never a reply - the switch budget reads no session at all;
* "is this a cron job" is ``cron.execution_identity.current_cron_execution()``, task-local: a cron job beside a
  chat never caps the chat (decisions/0037 C16 holds).
The host facts are read from the dev clone and the owner's v0.23.5 source, in the Hermes dev venv."""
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

transport = R.transport
settings = R.settings
state = importlib.import_module(f"{R.PACKAGE}.state")
switch_budget = importlib.import_module(f"{R.PACKAGE}.core.switch_budget")
DEV_VENV = Path.home() / "dev" / "hermes-venv" / "Scripts" / "python.exe"
ROOTS = {
    "dev": Path.home() / "dev" / "hermes-agent",
    "v0.23.5": Path("C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_2026.7946.591.0_x64__sznbd6dv1j3v4"
                    "/app/resources/agent-payload/hermes-agent"),
}


def _host_reader(bound):
    """Hermes' rule (``session_context.get_session_env``): the ContextVar if bound in this task, else os.environ."""
    def get_session_env(name, default=""):
        if name in bound:
            return bound[name]
        return os.environ.get(name, default)
    return get_session_env


@pytest.fixture()
def session_module(monkeypatch):
    bound = {}
    gateway = types.ModuleType("gateway")
    sc = types.ModuleType("gateway.session_context")
    sc.get_session_env = _host_reader(bound)
    gateway.session_context = sc
    monkeypatch.setitem(sys.modules, "gateway", gateway)
    monkeypatch.setitem(sys.modules, "gateway.session_context", sc)
    for name in ("HERMES_SESSION_ID", "HERMES_SESSION_KEY"):
        monkeypatch.delenv(name, raising=False)
    return bound


def test_the_conversation_id_is_hermes_public_reader(session_module):
    session_module["HERMES_SESSION_ID"] = "sess-1"
    assert state.session_id() == "sess-1"
    assert transport._pkey("gemini:x") == ("sess-1", "gemini:x"), "a walk permit is this chat's"
    session_module.clear()
    session_module["HERMES_SESSION_KEY"] = "route-9"
    assert state.session_id() == "route-9", "the route key when no stored id is bound"
    session_module.clear()
    assert state.session_id() == "" and transport._pkey("gemini:x") == "gemini:x"


def test_the_environ_fallback_costs_only_a_live_line(session_module, monkeypatch):
    """A thread with no context reads the process's last session from os.environ: its activity is filed under that
    chat (cosmetic). The reply is untouched: the switch budget is one process-wide key and reads no session."""
    monkeypatch.setenv("HERMES_SESSION_ID", "another-chat")
    assert state.session_id() == "another-chat"
    assert not hasattr(switch_budget, "conversation_key")
    switch_budget.reset_all()
    switch_budget.note_switch("")
    assert switch_budget.used("") == 1 and switch_budget.used("another-chat") == 0


def test_a_missing_reader_reads_as_no_conversation(monkeypatch):
    monkeypatch.setitem(sys.modules, "gateway.session_context", None)
    assert state.session_id() == ""


def _cron_module(monkeypatch, value):
    cron = types.ModuleType("cron")
    ei = types.ModuleType("cron.execution_identity")
    ei.current_cron_execution = lambda: value
    cron.execution_identity = ei
    monkeypatch.setitem(sys.modules, "cron", cron)
    monkeypatch.setitem(sys.modules, "cron.execution_identity", ei)


def test_the_cron_bound_is_the_public_execution_identity(monkeypatch):
    monkeypatch.setenv("HERMES_CRON_SESSION", "1")      # the legacy process-wide flag never counts
    _cron_module(monkeypatch, None)
    assert settings._in_cron_session() is False, "a chat beside a cron job is not capped"
    _cron_module(monkeypatch, object())
    assert settings._in_cron_session() is True
    monkeypatch.setitem(sys.modules, "cron.execution_identity", None)
    assert settings._in_cron_session() is False


HOST = textwrap.dedent("""
    import importlib.util, json, os, sys, threading
    root, plugin = sys.argv[1], sys.argv[2]
    sys.path.insert(0, root)
    spec = importlib.util.spec_from_file_location("kame_h8b", os.path.join(plugin, "__init__.py"),
                                                  submodule_search_locations=[plugin])
    mod = importlib.util.module_from_spec(spec); sys.modules["kame_h8b"] = mod; spec.loader.exec_module(mod)
    import kame_h8b.settings as settings
    import kame_h8b.state as state
    from cron import execution_identity as ei
    from gateway import session_context as sc
    out = {}
    os.environ["HERMES_CRON_SESSION"] = "1"
    out["plain_cron"] = settings._in_cron_session()
    tok = ei.enter_cron_execution({"id": "job-1"}, "exec-1", {"source": "builtin"})
    out["in_cron"] = settings._in_cron_session()
    seen = {}
    t = threading.Thread(target=lambda: seen.setdefault("other", settings._in_cron_session()))
    t.start(); t.join()
    out["thread_without_context"] = seen["other"]
    ei.exit_cron_execution(tok)
    out["after"] = settings._in_cron_session()
    out["public"] = all(hasattr(m, n) for m, n in ((sc, "get_session_env"), (ei, "current_cron_execution")))
    os.environ.pop("HERMES_SESSION_ID", None); os.environ.pop("HERMES_SESSION_KEY", None)
    out["no_session"] = state.session_id()
    print("RESULT " + json.dumps(out))
""")


@pytest.mark.parametrize("tree", sorted(ROOTS))
def test_the_host_names_are_public_and_task_local(tree, tmp_path):
    root = ROOTS[tree]
    if not (DEV_VENV.exists() and root.exists()):
        pytest.skip(f"{tree} tree or the Hermes dev venv is not on this machine")
    env = dict(os.environ, HERMES_HOME=str(tmp_path), KAME_NO_REMEMBERED_TROUBLE="1")
    env.pop("PYTHONPATH", None)
    proc = subprocess.run([str(DEV_VENV), "-B", "-c", HOST, str(root), str(R.PLUGIN_DIR)], capture_output=True,
                          text=True, timeout=240, env=env, cwd=str(tmp_path))
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, proc.stdout[-2000:] + proc.stderr[-4000:]
    out = json.loads(line[len("RESULT "):])
    assert out == {"plain_cron": False, "in_cron": True, "thread_without_context": False, "after": False,
                   "public": True, "no_session": ""}, out
    api = json.loads((root / "hermes_cli" / "data" / "plugin_api.json").read_text(encoding="utf-8-sig"))
    entries = {e for g in api["groups"] for e in g["entries"]}
    assert "gateway.session_context:get_session_env" in entries
    assert "cron.execution_identity" in entries
