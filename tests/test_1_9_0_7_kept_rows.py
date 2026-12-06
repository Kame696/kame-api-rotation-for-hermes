"""1.9.0.7: what the walk writes where 1.9.0.6's transport did, so the screen and ``calls.jsonl`` say the same things.

- 1.8.1.0 (``test_v1_8_1_0_backoff.py::TestTheRungIsVisible``): a refusal row carries the key's rest and the rung of
  the unsized ladder that sized it (``rest_s``, ``rest_source``). 1.9.0.6 wrote them in ``transport.py``; the walk's
  refusal row lost the values (found by the old-suite triage, ``test_source_invariants_1819``).
- 1.6.0.1 (``test_v1_6_0_1.py::TestEveryRotationIsOnTheScreen``): a move to another model or key is a ``switch``
  event. The walk writes it from ``core/walk.py`` now, not from ``transport.py``."""
from __future__ import annotations

import importlib
import json
import os

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_calls_every_leg import home, rows  # noqa: F401
from tests.test_1_9_0_7_walk_stream import KEYS, Owner, run

events = importlib.import_module(f"{R.PACKAGE}.core.events")

BARE = {"error": {"code": 429, "message": "Resource has been exhausted (e.g. check quota).",
                  "status": "RESOURCE_EXHAUSTED"}}


class Bare429(Owner):
    """``("bare",)`` refuses with the owner's recorded unsized 429 (no window, no retry)."""

    def _create(self, key):
        inner = super()._create(key)

        def create(**request):
            how = self.script.get((request.get("model"), key)) or self.script.get(request.get("model"))
            if how and how[0] == "bare":
                with self.lock:
                    self.asked.append((0.0, request.get("model"), key))
                exc = Exception("Resource has been exhausted (e.g. check quota).")
                exc.status_code = 429
                exc.body = BARE
                raise exc
            return inner.chat.completions.create(**request)
        return type(inner)(chat=type(inner.chat)(completions=type(inner.chat.completions)(create=create)))


def test_a_refusal_row_carries_the_rest_and_the_rung_that_sized_it(home):
    t, _home = home
    call = Bare429({("gemini-4-hydrogen", KEYS[0]): ("bare",), ("gemini-4-hydrogen", KEYS[1]): ("fast", 0.05),
                    "gemini-4-hydrogen": ("fast", 0.05)})
    out, err, stuck, _s, _ = run(t, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-4-hydrogen here"
    mine = [r for r in rows() if r.get("call_id") == call._kame_call_id]
    refused = next(r for r in mine if r.get("outcome") == "rotate")
    assert refused["rest_source"] == "backoff.1", refused
    assert refused["rest_s"] and refused["rest_s"] > 0, refused


def test_a_move_to_another_model_is_a_switch_event(home):
    t, _home = home
    call = Owner({"gemini-4-hydrogen": ("503",), "gemini-3.8-flash": ("fast", 0.05)})
    out, err, stuck, _s, _ = run(t, call)
    assert not stuck and not err, err
    switches = [e for e in events.EVENTS.recent() if e.get("kind") == "switch"
                and "gemini-3.8-flash" in str(e.get("identity", ""))]
    assert switches, [e.get("kind") for e in events.EVENTS.recent()]
