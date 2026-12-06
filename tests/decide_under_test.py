"""1.9.0.7 S2: the decision core under test, and the small fakes its tests share.

``D`` is ``hermes-kame-api-rotation/core/decide.py`` loaded straight from its file (it is pure and stdlib only), or the
file named by ``KAME_DECIDE_UNDER_TEST``: Agent Zero's shims (``agent-zero/current/tests/test_v1_9_0_7_decide_*.py``)
set it to ``kame_decide.py`` and run these same tests against that copy.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERMES_COPY = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "core" / "decide.py"
A0_COPY = Path(__file__).resolve().parents[2] / "agent-zero" / "current" / "kame_decide.py"
PATH = Path(os.environ.get("KAME_DECIDE_UNDER_TEST") or HERMES_COPY)


def load(path=PATH, name="kame_decide_under_test"):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


D = load()

GOOGLE = "generativelanguage.googleapis.com"
OTHER = "api.other.example"
KEYS = tuple(f"k{i:02d}" for i in range(15))
H, M38, M37, M36, M35 = ("gemini:gemini-4-hydrogen", "gemini:gemini-3.8-flash", "gemini:gemini-3.7-flash",
                         "gemini:gemini-3.6-flash", "gemini:gemini-3.5-flash")
OWNER = (H, M38, M37, M36, M35)
#: 2026-11-26 01:13 UTC = 2026-11-25 22:13 BRT (the owner's worst stretch) = 17:13 in Los Angeles.
WALL0 = 1795655580.0


class VClock:
    """Monotonic and wall time that move together, by hand."""

    def __init__(self, t=1000.0, wall=WALL0):
        self.t, self.offset = float(t), float(wall) - float(t)

    def __call__(self):
        return self.t

    def wall(self):
        return self.offset + self.t

    def advance(self, seconds):
        self.t += seconds
        return self.t


class FakeStats:
    """The ``Stats`` protocol: judged outcomes (answered, tried) and first-word samples per entry."""

    def __init__(self, rates=None, words=None):
        self.rates = dict(rates or {})
        self.words = {k: list(v) for k, v in (words or {}).items()}

    def answer_rate(self, entry):
        return self.rates.get(entry, (0, 0))

    def first_word_q(self, entry, q):
        w = sorted(self.words.get(entry, []))
        if len(w) < 5:
            return None
        return w[min(len(w) - 1, int(len(w) * q))]


def owner(keys=KEYS, main=H, entries=OWNER, domain=GOOGLE, reasoning=True):
    """The owner's list as candidates: the main model first, then 3.8, 3.7, 3.6, 3.5, one Google domain."""
    return [D.Candidate(entry=e, domain=domain, keys=tuple(keys), main=(e == main), reasoning=reasoning)
            for e in entries]


def other(entry="other:calm-model", keys=("o0", "o1", "o2"), main=False):
    return D.Candidate(entry=entry, domain=OTHER, keys=tuple(keys), main=main, reasoning=False)


def ledger(clock=None):
    clock = clock or VClock()
    return D.Ledger(clock, clock.wall), clock


def call(conv="conv-1", at=1000.0, **kw):
    return D.CallState(conv=conv, started_at=at, **kw)


def send(cs, ldg, action, key=None, at=None, lead=None):
    """What a port does with a ``send``: pick the key (the first allowed here), note it in the ledger and the call."""
    assert action.do == "send", action
    key = key if key is not None else action.key
    at = ldg.clock() if at is None else at
    leader = cs.legs[0].entry if cs.legs else None
    ldg.sent(action.entry, key, cs.conv, action.domain, at=at, role=action.role, bucket=action.bucket,
             lead=lead or leader)
    return cs.open(action, key, at)


def refuse(cs, ldg, leg, kind, at=None, **kw):
    at = ldg.clock() if at is None else at
    r = D.Refusal(kind, leg.entry, leg.key, at, **kw)
    ldg.refused(r, cs.conv, leg.domain)
    cs.refused(r)
    return r
