"""1.9.0.7 H6: the walk, non-streaming, inside the budget Hermes gives the request (catalog item 2).

``core/nonstream_guard.py`` (the replacement of ``AIAgent._compute_non_stream_stale_timeout``) is gone. Hermes' stale
timer now runs on KAME's calls: it pins ``timeout`` to its budget and, when the budget passes, calls KAME's own
``cancel()``. The first cancel at the budget is the timer - KAME keeps its paid legs and answers when one lands; Hermes'
inline path returns that late response. Run against the dev clone's and the owner's v0.23.5 real ``direct_api_call``
(stale budget 0.5 s, KAME answering at 3 s, no network), in the Hermes dev venv."""
from __future__ import annotations

import json
import os
import subprocess
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests import test_1_8_2_9_aux_budget as B
from tests.test_1_8_2_9_aux_budget import FakeCall, Plan, fresh, rest_all  # noqa: F401  (fixture by name)

transport = R.transport
facade = __import__(f"{R.PACKAGE}.facade", fromlist=["x"])
DEV_VENV = Path.home() / "dev" / "hermes-venv" / "Scripts" / "python.exe"
ROOTS = {
    "dev": Path.home() / "dev" / "hermes-agent",
    "v0.23.5": Path("C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_2026.7946.591.0_x64__sznbd6dv1j3v4"
                    "/app/resources/agent-payload/hermes-agent"),
}

SCRIPT = textwrap.dedent("""
    import importlib.util, json, os, sys, threading, time
    from types import SimpleNamespace
    root, plugin, case = sys.argv[1], sys.argv[2], sys.argv[3]
    sys.path.insert(0, root)
    spec = importlib.util.spec_from_file_location("kame_h6", os.path.join(plugin, "__init__.py"),
                                                  submodule_search_locations=[plugin])
    mod = importlib.util.module_from_spec(spec); sys.modules["kame_h6"] = mod; spec.loader.exec_module(mod)
    import kame_h6.facade as facade
    from agent import chat_completion_helpers as h

    sent = []

    class Inner:
        def __init__(self):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        def create(self, **kw):
            sent.append(time.monotonic())
            time.sleep(3.0)
            msg = SimpleNamespace(role="assistant", content="late but here", tool_calls=None)
            return SimpleNamespace(id="x", model=kw.get("model"), object="chat.completion", usage=None,
                                   choices=[SimpleNamespace(index=0, message=msg, finish_reason="stop")])
        def close(self):
            pass

    def kame_client():
        c = facade.make_client("gemini", {"api_key": "AIzaSyH6TEST00000000000000000000000000000",
                                          "base_url": "https://example.invalid/v1"})
        c._kame_build = lambda key: Inner()
        return c

    class Agent:
        api_mode = "chat_completions"; provider = "gemini"; base_url = "https://example.invalid/v1"
        _interrupt_requested = False; _active_request_abort = None; _consecutive_stale_streams = 0
        def __init__(self):
            self.clients = []
        def _compute_non_stream_stale_timeout(self, kw):
            return 0.5
        def _touch_activity(self, *a, **k):
            pass
        def _buffer_diagnostic_status(self, *a, **k):
            pass
        def _create_request_openai_client(self, reason="", api_kwargs=None, **k):
            c = kame_client(); self.clients.append(c); return c
        def _abort_request_openai_client(self, client, reason=""):
            # Hermes' own rule (client_lifecycle._abort_request_slot_client): a client with cancel() is cancelled
            if callable(getattr(type(client), "cancel", None)):
                client.cancel()
        def _close_request_openai_client(self, client, reason=""):
            pass

    kame_client().close()      # the process's one-time imports (openai) are not the request's: Hermes has them
    agent = Agent()
    if case == "child":
        agent._delegate_depth = 1
    kwargs = {"model": "gemini-x", "messages": [{"role": "user", "content": "oi " + case}]}
    if case == "interrupt":
        def stop():
            time.sleep(1.2)
            agent._interrupt_requested = True
            for c in agent.clients:
                c.cancel()                       # the user's stop reaches the client too (a second cancel)
        threading.Thread(target=stop, daemon=True).start()
    t0 = time.monotonic()
    try:
        resp = h.direct_api_call(agent, kwargs)
        out = {"ok": resp.choices[0].message.content, "streak": agent._consecutive_stale_streams,
               "took": round(time.monotonic() - t0, 2), "sent": len(sent)}
    except BaseException as exc:
        out = {"error": type(exc).__name__, "text": str(exc)[:200], "took": round(time.monotonic() - t0, 2),
               "sent": len(sent)}
    print("RESULT " + json.dumps(out))
""")


def _host(tree, case, tmp_path):
    root = ROOTS[tree]
    if not (DEV_VENV.exists() and root.exists()):
        pytest.skip(f"{tree} tree or the Hermes dev venv is not on this machine")
    home = tmp_path / f"home-{tree}-{case}"
    home.mkdir()
    (home / "config.yaml").write_text("model:\n  provider: gemini\n  default: gemini-x\n", encoding="utf-8")
    env = dict(os.environ, HERMES_HOME=str(home), KAME_NO_REMEMBERED_TROUBLE="1")
    env.pop("PYTHONPATH", None)
    proc = subprocess.run([str(DEV_VENV), "-B", "-c", SCRIPT, str(root), str(R.PLUGIN_DIR), case],
                          capture_output=True, text=True, timeout=240, env=env, cwd=str(tmp_path))
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, proc.stdout[-2000:] + proc.stderr[-4000:]
    return json.loads(line[len("RESULT "):])


@pytest.mark.parametrize("tree", sorted(ROOTS))
def test_the_inline_call_returns_kames_late_answer_and_the_stale_streak_is_zero(tree, tmp_path):
    out = _host(tree, "inline", tmp_path)
    assert out.get("ok") == "late but here", out
    assert out["streak"] == 0, "Hermes reset its stale streak: the request completed"
    assert out["sent"] == 1, "the timer's cancel kept the one paid request; nothing was sent again"
    assert out["took"] >= 2.5


@pytest.mark.parametrize("tree", sorted(ROOTS))
def test_a_user_interrupt_during_the_wait_is_still_an_interrupt(tree, tmp_path):
    out = _host(tree, "interrupt", tmp_path)
    assert out.get("error") == "InterruptedError", out


@pytest.mark.parametrize("tree", sorted(ROOTS))
def test_a_delegated_child_shaped_call_behaves_the_same(tree, tmp_path):
    out = _host(tree, "child", tmp_path)
    assert out.get("ok") == "late but here" and out["streak"] == 0, out


# --- the worker path: Hermes' retry of the same request adopts the paid leg -------------------------------------
class _Inner:
    def __init__(self, sent, delay):
        self.sent, self.delay = sent, delay
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.sent.append(time.monotonic())
        time.sleep(self.delay)
        msg = SimpleNamespace(role="assistant", content="the paid answer", tool_calls=None)
        return SimpleNamespace(id="x", model=kw.get("model"), object="chat.completion", usage=None,
                               choices=[SimpleNamespace(index=0, message=msg, finish_reason="stop")])

    def close(self):
        pass


def test_the_worker_paths_retry_adopts_the_paid_leg(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text("model:\n  provider: gemini\n  default: gemini-x\n", encoding="utf-8")
    R.settings.forget()
    sent = []

    def client():
        c = facade.make_client("gemini", {"api_key": "AIzaSyH6WORK00000000000000000000000000000",
                                          "base_url": "https://example.invalid/v1"})
        c._kame_build = lambda key: _Inner(sent, 2.0)
        return c
    import httpx
    kwargs = {"model": "gemini-x", "messages": [{"role": "user", "content": "worker path"}],
              "timeout": httpx.Timeout(connect=0.5, read=0.5, write=0.5, pool=0.5)}
    first = client()
    results = {}

    def worker():
        try:
            results["first"] = first.chat.completions.create(**kwargs)
        except BaseException as exc:  # noqa: BLE001
            results["first_error"] = exc
    th = threading.Thread(target=worker, daemon=True)
    th.start()
    time.sleep(0.5)
    first.cancel()                                   # Hermes' stale timer at the budget
    time.sleep(2.0 - 0.5 + 0.1)                      # its 2 s join gave up; Hermes asks again (the same payload)
    second = client()
    got = second.chat.completions.create(**kwargs)
    assert got.choices[0].message.content == "the paid answer"
    assert len(sent) == 1, f"the retry adopted the first call's leg; {len(sent)} requests were sent"
    th.join(5.0)


def test_a_cancel_at_another_moment_is_the_users_stop(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text("model:\n  provider: gemini\n  default: gemini-x\n", encoding="utf-8")
    R.settings.forget()
    sent = []
    c = facade.make_client("gemini", {"api_key": "AIzaSyH6STOP00000000000000000000000000000",
                                      "base_url": "https://example.invalid/v1"})
    c._kame_build = lambda key: _Inner(sent, 3.0)
    import httpx
    kwargs = {"model": "gemini-x", "messages": [{"role": "user", "content": "stop me"}],
              "timeout": httpx.Timeout(connect=5.0, read=5.0, write=5.0, pool=5.0)}
    threading.Timer(0.5, c.cancel).start()           # far from start + 5 s: the user's stop
    t0 = time.monotonic()
    with pytest.raises(InterruptedError):
        c.chat.completions.create(**kwargs)
    assert time.monotonic() - t0 < 2.5


def test_the_host_budget_is_read_from_the_request():
    import httpx
    assert facade.host_budget_of(httpx.Timeout(connect=60.0, read=180.0, write=60.0, pool=60.0)) == 180.0
    assert facade.host_budget_of(42.0) == 42.0
    assert facade.host_budget_of(None) is None and facade.host_budget_of(True) is None


# --- kept from 1.9.0.6 test_1_9_0_6_non_stream.py (retired with core/nonstream_guard), assertions unchanged -----
ONE = "model:\n  provider: gemini\n  default: gemini-3.8-flash\n"


@pytest.fixture
def _one_model(fresh, tmp_path):
    (tmp_path / "config.yaml").write_text(ONE, encoding="utf-8")
    B.settings.forget()
    B.chain_mod.forget()
    yield


def test_a_non_streaming_reply_waits_an_hour_and_answers_never_a_503(fresh, _one_model):
    """The 1.9.0.6 C19 path is gone: no ``KameRetryLater``, no 503, no give-up - the reply waits for the keys."""
    assert not hasattr(transport, "KameRetryLater")
    rest_all(fresh, 3600.0)
    plan = Plan(["ok"], fresh.clock)
    started = fresh.clock.now
    out = fresh.complete(FakeCall(plan))
    assert out.choices[0].message.content == "ok"
    assert fresh.clock.now - started >= 3590.0


@pytest.mark.skipif(not (DEV_VENV.exists() and ROOTS["dev"].exists()), reason="the dev clone is not on this machine")
def test_no_kame_error_trips_the_hosts_streaming_switch():
    cases = []
    for exc in (transport.KamePoolResting("every key rests", 1e12),
                transport.KameAuxTimeout("a background job stopped"),
                transport.KameAuxStopped("a background job stopped moments ago")):
        cases.append({"text": str(exc), "body": getattr(exc, "body", None)})
    script = textwrap.dedent(f"""
        import sys, json
        sys.path.insert(0, {str(ROOTS["dev"])!r})
        from agent.chat_completion_helpers import _is_provider_stream_empty_frame_error
        from agent.anthropic_adapter import _is_stream_unavailable_error
        class E(Exception):
            pass
        for case in json.loads({json.dumps(cases)!r}):
            e = E(case["text"]); e.body = case["body"]
            assert not _is_provider_stream_empty_frame_error(e), case
            assert not _is_stream_unavailable_error(e), case
        print("STREAM-SWITCH-OK")
    """)
    done = subprocess.run([str(DEV_VENV), "-B", "-c", script], capture_output=True, text=True, timeout=120)
    assert "STREAM-SWITCH-OK" in done.stdout, done.stdout + done.stderr[-1500:]


def test_the_plugin_replaces_no_part_of_hermes():
    """1.9.0.7 (H8, catalog items 1-3): the three replacements are gone with their installers."""
    import importlib.util
    for name in ("switch_room", "fallback_quiet", "nonstream_guard", "session_key", "payload_pace"):
        assert importlib.util.find_spec(f"{R.PACKAGE}.core.{name}") is None, name
    assert not hasattr(facade, "_ensure_guards")
