"""1.9.1.6, section 5 (the owner's idea): the agent itself knows KAME's state, a line with each message and a read-only tool.

2026-12-21: asked how the keys were, his Agent Zero read files for 6 minutes and said all was smooth in the middle of a
storm. That reply took 364 s in 7 steps: 271 s with no word arriving and 90 s between steps; his measure of a bottleneck is
exactly that. The core is one file in both ports (guard G5); Agent Zero's wiring: test_v1_9_1_6_awareness.py.
"""
from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

T, _C = G.load_plugin(ROOT / "hermes-kame-api-rotation")
A = importlib.import_module(G.PACKAGE + ".core.awareness")
SAME = importlib.import_module(G.PACKAGE + ".core.fallback_chain")._same
NOW = 1_797_800_000.0
LIST = [{"identity": "gemini:gemini-4-hydrogen", "role": "primary", "marked": True, "busy_kind": "busy", "busy_until": NOW + 40},
        {"identity": "gemini:gemini-4-helium", "role": "fallback", "marked": False}]
POOLS = [{"identity": "gemini:gemini-4-hydrogen", "keys": 14, "healthy": 9}]


def his_reply():
    """The reply of 2026-12-21: seven steps, 364 s, 23 refusals in the first two."""
    turns, at = A.Turns(), NOW
    turns.started("chat", at)
    for silent, words, requests, commands in ((171, 1, 15, 30), (67, .5, 10, 30), (8, .5, 1, 10), (7, .5, 1, 10),
                                              (6, .5, 1, 5), (6, 0, 1, 5), (6, 0, 1, 0)):
        at += silent + words
        turns.answered("chat", silent + words, silent, requests, at)
        at += commands
    return turns


def test_the_time_without_a_token_is_told_by_cause():
    spent = his_reply().last("chat")[0]
    assert (spent["steps"], spent["requests"]) == (7, 30)
    assert spent["silent_s"] == pytest.approx(271) and spent["words_s"] == pytest.approx(3)
    assert spent["between_s"] == pytest.approx(90) and spent["whole_s"] == pytest.approx(364)


def test_the_line_says_what_he_asked_for_and_stays_short():
    line = A.line(A.models(LIST, POOLS, NOW, SAME), his_reply().last("chat"), NOW)
    for part in ("9 of 14 keys free for gemini-4-hydrogen", "overloaded at the provider now: gemini-4-hydrogen",
                 "last reply 364 s, 361 s of it with no token (271 s waiting for first words, 90 s between steps)", A.TOOL,
                 "not to mention unless asked"):
        assert part in line, line
    assert len(line) < 400 and "\n" not in line


def test_a_new_chat_and_an_empty_kame():
    assert "last reply" not in A.line(A.models(LIST, POOLS, NOW, SAME), [], NOW)
    assert A.line([], [], NOW) == ""
    assert "no model overloaded" in A.line(A.models(LIST[1:], [], NOW, SAME), [], NOW)


def test_a_chat_is_not_told_another_chats_time_and_a_message_with_no_answer_is_skipped():
    turns = his_reply()
    assert turns.last("other") == []
    turns.started("chat", NOW + 1000)
    turns.started("chat", NOW + 2000)
    assert [r["steps"] for r in turns.last("chat")] == [7]


def test_it_is_bounded():
    turns = A.Turns()
    for n in range(300):
        turns.started(str(n), NOW)
        turns.answered(str(n), 2.0, None, 1, NOW + 2)
    for _ in range(50):
        turns.started("299", NOW)
        turns.answered("299", 2.0, 1.0, 1, NOW + 2)
    assert len(turns._chats) == 64 and len(turns.last("299")) == 4


def test_the_detail_answers_how_are_the_keys_and_promises_nothing():
    answers = [{"at": NOW, "model": "gemini-4-helium", "for": "gemini-4-hydrogen", "first_s": 12.0, "total_s": 14.1, "attempts": 3},
               {"at": NOW, "model": "gemini-4-helium", "failed": True, "reason": "it timed out"}]
    text = A.detail("1.9.1.6", A.models(LIST, POOLS, NOW, SAME), his_reply().last("chat"), answers, NOW)
    for part in ("1. gemini-4-hydrogen: 9 of 14 keys free, overloaded at the provider now", "2. gemini-4-helium: answers, with no key KAME knows of",
                 "364 s in 7 step(s), 30 request(s)", "in place of gemini-4-hydrogen, first word 12 s", "no answer, it timed out",
                 "do not promise a time"):
        assert part in text, text


# ------------------------------------------------------------------------------------------- Hermes' own wiring
@pytest.fixture
def pkg(monkeypatch):
    plugin, view = importlib.import_module(G.PACKAGE), importlib.import_module(G.PACKAGE + ".self_view")
    monkeypatch.setattr(view, "TURNS", A.Turns())
    monkeypatch.setattr(view, "_views", lambda *_chat: (LIST, POOLS, []))
    return plugin, view


def test_a_message_carries_the_line(pkg):
    plugin, view = pkg
    view.TURNS.started("", NOW)
    view.TURNS.answered("", 20.0, 8.0, 2, NOW + 20)
    said = plugin._on_turn_start(session_id="s1", user_message="oi", is_first_turn=False)
    assert "9 of 14 keys free" in said["context"] and "last reply 20 s, 8 s of it with no token" in said["context"]


def test_nothing_known_adds_nothing(pkg, monkeypatch):
    plugin, view = pkg
    monkeypatch.setattr(view, "_views", lambda *_chat: ([], [], []))
    assert plugin._on_turn_start(session_id="s1") is None
    monkeypatch.setattr(view, "_views", lambda *_chat: 1 / 0)
    assert plugin._on_turn_start(session_id="s1") is None


def test_an_answered_reply_of_the_conversation_is_counted(pkg):
    """Through the transport's own path; a background job is not the chat's time."""
    _plugin, view = pkg
    transport = T.KameTransport(engine=_C.Carousel())
    for channel in ("main", "secondary"):
        progress = T._Progress()
        call = types.SimpleNamespace(channel=channel, identity="gemini:gemini-4-hydrogen",
                                     _kame_started=progress.last_activity - 10.0, _kame_facts={"attempts": 3})
        progress.first_sign_at = progress.last_activity - 6.0
        transport._after_answer(call, "gemini:gemini-4-hydrogen", progress)
    (spent,) = view.TURNS.last("")
    assert (spent["steps"], spent["requests"]) == (1, 3) and spent["silent_s"] == pytest.approx(4.0, abs=0.2)
    assert spent["by"] == [("gemini-4-hydrogen", [])]


def test_the_tool_is_registered_and_answers(pkg):
    _plugin, view = pkg
    seen = {}
    view.register_tool(types.SimpleNamespace(register_tool=lambda **kw: seen.update(kw), register_hook=seen.__setitem__))
    assert seen["post_tool_call"] is view.tool_used
    assert seen["name"] == A.TOOL == seen["schema"]["name"] and list(seen["schema"]["parameters"]["properties"]) == ["about"]    # 1.9.1.8
    assert "9 of 14 keys free" in seen["handler"]({})
    view.register_tool(types.SimpleNamespace())             # a Hermes without the door: no error, no tool


def test_what_the_agent_is_told_of_how_kame_works_is_true_of_the_code():
    """The words that would make the agent promise or search: no time of return, no other place to look, nothing to change."""
    assert "do not promise a time" in A.HOW_IT_WORKS and "this tool changes nothing" in A.HOW_IT_WORKS
    assert "do not search files or logs" in A.TOOL_WHEN and len(A.TOOL_WHEN) < 400


def test_a_model_refused_long_ago_is_not_told_as_overloaded_now():
    """Live, 2026-12-22 10:50: five models marked 21 h before, their wait long over, were told as overloaded "now"."""
    old = [dict(LIST[0], busy_until=NOW + 0.2), LIST[1]]        # a due probe's window ends when the view is read
    listed = A.models(old, POOLS, NOW, SAME)
    line, detail = A.line(listed, [], NOW), A.detail("1.9.1.6", listed, [], [], NOW)
    assert "no model overloaded now" in line and "overloaded earlier, not asked since: gemini-4-hydrogen" in line
    assert "overloaded at the provider now" not in detail and "overloaded earlier, asked again before it is used" in detail
    slow = A.models([dict(LIST[0], busy_kind="slow", marked=False)], POOLS, NOW, SAME)
    assert "overloaded" not in A.line(slow, [], NOW).replace("no model overloaded now", "")


def test_the_line_can_be_turned_off_and_the_tool_stays(monkeypatch):
    listed = A.models(LIST, POOLS, NOW, SAME)
    monkeypatch.setenv(A.LINE_OFF, "1")
    assert A.line(listed, [], NOW) == ""
    assert "9 of 14 keys free" in A.detail("1.9.1.6", listed, [], [], NOW)
    monkeypatch.setenv(A.LINE_OFF, "0")
    assert A.line(listed, [], NOW)


def test_a_model_is_not_given_the_keys_of_another_with_a_longer_name():
    pools = [{"identity": "ollama:llama3:8b", "keys": 1, "healthy": 1}, {"identity": "gemini:g:us-central1", "keys": 3, "healthy": 2}]
    listed = A.models([{"identity": "ollama:llama3"}, {"identity": "gemini:g"}], pools, NOW, SAME)
    assert [m["keys"] for m in listed] == [None, 3]


def test_the_agent_can_tell_which_model_did_each_thing():
    """Owner, 2026-12-22: it should know which model answered or did each thing, at no cost until it is asked."""
    turns = A.Turns()
    turns.started("chat", NOW)
    for n, (model, tools) in enumerate((("gemini:gemini-helium:global", ("web_search", "web_search")),
                                        ("gemini:gemini-helium:global", ("web_extract",)),
                                        ("gemini:gemini-4-hydrogen", ("terminal",)),
                                        ("gemini:gemini-helium", ()))):
        turns.answered("chat", 5.0, 2.0, 1, NOW + 5 * (n + 1), model=A.model_name(model))
        for tool in tools:
            turns.used("chat", tool)
    replies = turns.last("chat")
    text = A.detail("1.9.1.6", [], replies, [], NOW + 30,
                    [{"at": NOW, "model": "gemini-3.5-flash", "for": "", "total_s": 3.0, "task": "title"}])
    assert "by gemini-helium: web_search x2, web_extract; gemini-4-hydrogen: terminal; gemini-helium: the written answer" in text
    assert "title: gemini-3.5-flash, whole answer 3 s" in text
    assert "is not here yet, and another model may write it" in text      # 2026-12-22, his Hermes: helium asked, 3.8-flash wrote the answer
    line = A.line(A.models(LIST[:1], POOLS, NOW, SAME), replies, NOW)
    assert line.count("helium") == 1 and "the last step was written " "by gemini-helium" in line     # 1.9.1.8 (point 400): only who wrote last


def test_a_free_model_keeps_its_name_and_a_long_reply_stays_short():
    turns = A.Turns()
    turns.started("chat", NOW)
    for n in range(300):
        turns.answered("chat", 1.0, 0.5, 1, NOW + n, model=A.model_name("openrouter:m%d:free" % (n % 2)))
        turns.used("chat", "tool_%d" % n)
    text = A.detail("1.9.1.6", [], turns.last("chat"), [], NOW + 300)
    assert "m1:free: tool_299" in text and "earlier" in text and len(text) < 3500


def test_a_tool_of_a_chat_nobody_answered_is_not_kept():
    turns = A.Turns()
    turns.used("nobody", "terminal")
    assert turns.last("nobody") == []


def test_hermes_tells_what_each_step_did(pkg):
    """Through the hooks Hermes calls: the tool of the step, kame_state's own call included and told once."""
    plugin, view = pkg
    view.TURNS.started("", NOW)
    view.TURNS.answered("", 5.0, 2.0, 1, NOW + 5, model="gemini-helium")
    assert view.tool_used(tool_name="web_search", args={}, result="x", session_id="other-name") is None
    view.TURNS.answered("", 5.0, 2.0, 1, NOW + 10, model="gemini-4-hydrogen")
    text = view.state_text({})
    assert "by gemini-helium: web_search; gemini-4-hydrogen: kame_state" in text, text
    view.tool_used(tool_name=A.TOOL)
    assert "kame_state x2" in view.state_text({})              # the two calls of this test, the hook's not counted again


def test_the_manifest_declares_every_tool_the_plugin_registers():
    """2026-12-22: the store's check refuses a tool that plugin.yaml does not name, and ``kame_state`` was not there."""
    import re

    tools = []

    class Host:
        def register_tool(self, name="", **_kw):
            tools.append(name)

        def __getattr__(self, _name):
            return lambda *a, **kw: None

    importlib.import_module(G.PACKAGE + ".self_view").register_tool(Host())
    text = (ROOT / "hermes-kame-api-rotation" / "plugin.yaml").read_text(encoding="utf-8").replace("\r\n", "\n")
    block = re.search(r"^provides_tools:\n((?:  - .*\n)+)", text, re.M)
    assert block and re.findall(r"- (\w+)", block.group(1)) == tools, tools
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "hermes-kame-api-rotation").glob("*.py"))
    assert source.count(".register_tool(name=") == len(tools), "another file registers a tool: declare it too"


def test_with_kame_off_the_agent_is_told_nothing(pkg, monkeypatch):
    plugin, _view = pkg
    settings = importlib.import_module(G.PACKAGE + ".settings")
    assert plugin._message_started() if hasattr(plugin, "_message_started") else _view.message_started()
    monkeypatch.setattr(settings, "is_on", lambda key: key == settings.ROTATION_DISABLED)
    assert _view.message_started() is None
