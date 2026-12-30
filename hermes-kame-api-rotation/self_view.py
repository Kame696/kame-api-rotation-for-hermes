"""1.9.1.6: Hermes' side of ``core/awareness.py``: the line the agent gets with a message and the ``kame_state`` tool.

The line is what ``pre_llm_call`` returns: Hermes adds it to the user's message at the wire and replays the same bytes on
later turns, so the cached start of the prompt does not change (``agent/turn_context.py``). Everything is read from the views
the panel reads. Nothing here may touch a turn: a failure is an empty line.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from .core import __version__, awareness, decide, fallback_chain

logger = logging.getLogger(__name__)

TURNS = awareness.Turns()


def _chat() -> str:
    from . import state

    return state.session_id()


def _views(chat: str = "", model: Any = "") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """The models of the list, the pools and the last answers, as the panel reads them. 1.9.1.8: the first model is the one
    of this chat (``model``: the name Hermes gives with the message), not the settings' main, which every chat was told."""
    from . import state
    from .chats import CHATS

    rows, binding = state._with_unused_keys(state._pool_rows()), state.attached()
    entries, own = state._fallback_view(rows, binding)["entries"], CHATS.model(chat)
    name = str(model or "").strip().lower()
    if name and own.split(":", 1)[-1] != name:         # picked since the last message: its provider is told by the list
        own = next((e["identity"] for e in entries if e["identity"].split(":", 1)[-1] == name), "")
    return state.headed(entries, own, rows, binding), rows, state._reply_rows(binding)


def message_started(model: Any = "") -> Optional[Dict[str, str]]:
    """A message of the user begins: ``{"context": line}`` for Hermes to add to it, or ``None`` (with KAME off nothing it
    knows is of now). Never raises."""
    from . import facade

    try:
        if not facade.enabled():
            return None
        chat, now = _chat(), time.time()
        entries, pools, _answers = _views(chat, model)
        line = awareness.line(awareness.models(entries, pools, now, fallback_chain._same), TURNS.last(chat), now)
        TURNS.started(chat, now)
        return {"context": line} if line else None
    except Exception:  # pragma: no cover - a courtesy line must never touch a turn
        logger.debug("kame: could not write the agent's line", exc_info=True)
        return None


def answered(call: Any, progress: Any, identity: str = "") -> None:
    """One step of the conversation was answered. Never raises."""
    try:
        started = getattr(call, "_kame_started", None)
        if not isinstance(started, (int, float)):
            return
        sign = progress.first_sign_at or progress.first_text_at
        facts = getattr(call, "_kame_facts", None) or {}
        requests = facts.get("sent") or facts.get("attempts")        # every request that left, its copies too
        model = awareness.model_name(getattr(call, "_kame_answered_by", None) or identity)
        TURNS.answered(_chat(), time.monotonic() - started, sign - started if sign else None, requests, model=model,
                       conv=getattr(call, "_kame_conv", None) or "")
    except Exception:  # pragma: no cover - a readout must never cost a reply
        logger.debug("kame: could not count the reply's time", exc_info=True)


def outside(session_id: Any, model: str, total_s: Optional[float], first_s: Optional[float]) -> None:
    """1.9.1.8: a step answered by a model KAME does not carry (an account); ``chats.on_answered`` tells it."""
    TURNS.answered(_chat() or str(session_id or ""), total_s, first_s, 1, model=awareness.model_name(model))


def tool_used(*, tool_name: Any = "", session_id: Any = "", **_ignored: Any) -> None:
    """Hermes' ``post_tool_call`` (owner, 2026-12-22): the name of a tool the last step asked for, for "which model did what";
    never its arguments or its result. A tool may run in a thread that does not know its chat, so the id Hermes gives is tried
    too. ``kame_state`` notes itself, before it answers. Never raises."""
    try:
        if tool_name != awareness.TOOL and not TURNS.used(_chat(), tool_name) and session_id:
            TURNS.used(str(session_id), tool_name)
    except Exception:  # pragma: no cover - a readout must never touch a tool
        logger.debug("kame: could not note a tool", exc_info=True)


def state_text(args: Any = None, **_ids: Any) -> str:
    """The ``kame_state`` tool: the summary, or one subject (``about``)."""
    from . import state

    now, chat = time.time(), _chat()
    entries, pools, answers = _views(chat)
    listed = awareness.models(entries, pools, now, fallback_chain._same)
    TURNS.used(chat, awareness.TOOL)
    background = state._reply_rows(state.attached(), "aux_replies")
    subject = args.get("about") if isinstance(args, dict) else ""
    if subject:
        said = awareness.about(subject, {
            "version": __version__, "now": now, "listed": listed, "replies": TURNS.last(chat), "answers": answers,
            "background": background, "conv": TURNS.conv(chat), "core": decide, "host": "Hermes", **_records(subject, state)})
        if said:
            return said
    return awareness.detail(__version__, listed, TURNS.last(chat), answers, now, background)


def _records(subject: str, state: Any) -> Dict[str, Any]:
    """What one subject reads beyond the views: the files that survive a restart, the lists and the settings."""
    from . import control, lanes, recorder, settings

    if subject == "setup":
        view = lanes.view()
        named = lambda rows: ", ".join("%s" % r.get("model") for r in rows or ()) or "none"  # noqa: E731
        lists = [("Main list, in order", named(view.get("main"))),
                 *(("List of the job %s" % t["task"], named(t.get("list"))) for t in view.get("secondary") or () if not t.get("default")),
                 ("Reserve", ", ".join(map(awareness.model_name, view.get("reserve") or ())) or "none"),
                 ("Never passes to another", ", ".join(map(awareness.model_name, view.get("no_fallback") or ())) or "none"),
                 ("Presets", ", ".join(p["name"] + (" (in use)" if p.get("active") else "") for p in view.get("presets") or ()) or "none")]
        return {"lists": lists, "settings": [
            (row["title"], (row.get("choice_labels") or {}).get(str(row["value"]), row["value"])) for row in settings.describe_all()]}
    if subject == "now":
        return {"next": state._next_model(state.attached())}
    folder = state.state_dir()
    if folder is None:
        return {}
    if subject == "changes":
        return {"changes": awareness.lines_of([folder / control.CHANGES_FILENAME], 40)}
    return {"rows": awareness.lines_of(recorder.generations(str(folder / "calls.jsonl")))}


def register_tool(ctx: Any) -> None:
    """Offer the tool to the agent; a Hermes without the door, or one that refuses it, goes on without it."""
    schema = {"name": awareness.TOOL, "description": awareness.TOOL_WHEN,
              "parameters": {"type": "object", "properties": {"about": {
                  "type": "string", "enum": list(awareness.SUBJECTS), "description": awareness.ABOUT}}, "required": []}}
    try:
        ctx.register_tool(name=awareness.TOOL, toolset="kame", schema=schema, handler=state_text,
                          description=awareness.TOOL_WHEN)
    except Exception:
        logger.debug("kame: the agent's tool is unavailable", exc_info=True)
    try:
        ctx.register_hook("post_tool_call", tool_used)
    except Exception:
        logger.debug("kame: the agent is not told which model used a tool", exc_info=True)
