"""1.9.1.6: Hermes' side of ``core/awareness.py``: the line the agent gets with a message and the ``kame_state`` tool.

The line is what ``pre_llm_call`` returns: Hermes adds it to the user's message at the wire and replays the same bytes on
later turns, so the cached start of the prompt does not change (``agent/turn_context.py``). Everything is read from the views
the panel reads. Nothing here may touch a turn: a failure is an empty line.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from .core import __version__, awareness, fallback_chain

logger = logging.getLogger(__name__)

TURNS = awareness.Turns()


def _chat() -> str:
    from . import state

    return state.session_id()


def _views() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """The models of the list, the pools and the last answers, as the panel reads them."""
    from . import state

    rows, binding = state._with_unused_keys(state._pool_rows()), state.attached()
    return state._fallback_view(rows, binding)["entries"], rows, state._reply_rows(binding)


def message_started() -> Optional[Dict[str, str]]:
    """A message of the user begins: ``{"context": line}`` for Hermes to add to it, or ``None`` (with KAME off nothing it
    knows is of now). Never raises."""
    from . import facade

    try:
        if not facade.enabled():
            return None
        chat, now = _chat(), time.time()
        entries, pools, _answers = _views()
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
        TURNS.answered(_chat(), time.monotonic() - started, sign - started if sign else None, requests, model=model)
    except Exception:  # pragma: no cover - a readout must never cost a reply
        logger.debug("kame: could not count the reply's time", exc_info=True)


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
    """The ``kame_state`` tool."""
    from . import state

    (entries, pools, answers), now, chat = _views(), time.time(), _chat()
    listed = awareness.models(entries, pools, now, fallback_chain._same)
    TURNS.used(chat, awareness.TOOL)
    background = state._reply_rows(state.attached(), "aux_replies")
    return awareness.detail(__version__, listed, TURNS.last(chat), answers, now, background)


def register_tool(ctx: Any) -> None:
    """Offer the tool to the agent; a Hermes without the door, or one that refuses it, goes on without it."""
    schema = {"name": awareness.TOOL, "description": awareness.TOOL_WHEN,
              "parameters": {"type": "object", "properties": {}, "required": []}}
    try:
        ctx.register_tool(name=awareness.TOOL, toolset="kame", schema=schema, handler=state_text,
                          description=awareness.TOOL_WHEN)
    except Exception:
        logger.debug("kame: the agent's tool is unavailable", exc_info=True)
    try:
        ctx.register_hook("post_tool_call", tool_used)
    except Exception:
        logger.debug("kame: the agent is not told which model used a tool", exc_info=True)
