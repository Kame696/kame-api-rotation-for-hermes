"""1.9.1.6 (owner points 268, 270; REVIEW D2): the rest after Gemini's bare ``RESOURCE_EXHAUSTED`` is the one the settings say.

Since 1.9.0.7 the walk put 30 s over whatever the user set ("Rest after an unsized throttle", ``KAME_UNSIZED_REST``), so 0 to 29
did nothing in Hermes. The default stays 30 s (decisions/0007: 0 of 73 keys answered sooner; with the 1, 2, 4 ... s ladder on,
8 of 262); at 0 the ladder the owner asked for in 1.8.1.0 is back."""
from __future__ import annotations

import importlib

import pytest

from tests import test_1_9_1_6_review_of_the_walk as WALK

fresh = WALK.fresh
BARE = WALK.said(429, "Resource has been exhausted (e.g. check quota).", status="RESOURCE_EXHAUSTED")


@pytest.mark.parametrize("rest", ["0", "1"])
def test_the_rest_the_user_set_is_the_one_kept(fresh, monkeypatch, rest):
    monkeypatch.setenv("KAME_UNSIZED_REST", rest)
    out, asked, took = WALK.ends(fresh, monkeypatch, [BARE, "hi"], [BARE], keys=1)
    assert "error" not in out and out["result"].choices[0].message.content == "hi", (out, asked)
    assert took < 6.0, (took, asked)


def test_by_default_a_bare_refusal_rests_thirty_seconds(fresh, monkeypatch):
    monkeypatch.delenv("KAME_UNSIZED_REST", raising=False)
    WALK.ends(fresh, monkeypatch, ["hi"], ["hi"])       # a reply reads the settings as it starts
    kinds = importlib.import_module(type(fresh).__module__.rsplit(".", 1)[0] + ".core.kinds")
    k = kinds.to_kind(BARE(), "rate_limit", status=429)
    assert (k.kind, k.retry_after_s) == ("minute_spent", 30.0)


@pytest.mark.parametrize("hold", [None, "600"], ids=["by default, an hour", "ten minutes"])
@pytest.mark.parametrize("kind, stated", [("minute_spent", 7200.0), ("day_spent", None)], ids=["two hours stated", "the day's quota"])
def test_no_key_rests_longer_than_the_users_maximum(fresh, monkeypatch, kind, stated, hold):
    """``max_hold_seconds`` ("no key sits out longer than this, whatever caused the hold"): the walk never read it since 1.9.0.7."""
    monkeypatch.delenv("KAME_MAX_HOLD", raising=False) if hold is None else monkeypatch.setenv("KAME_MAX_HOLD", hold)
    WALK.ends(fresh, monkeypatch, ["hi"], ["hi"])       # a reply reads the settings as it starts
    D = importlib.import_module(type(fresh).__module__.rsplit(".", 1)[0] + ".core.decide")
    ledger = D.Ledger(clock=lambda: 1000.0, wall=lambda: 1000.0)
    ledger.refused(D.Refusal(kind, "gemini/x", "k1", 1000.0, retry_after_s=stated), "c", "google")
    rests = [u - 1000.0 for u in ledger._rests.values()] + [row[1] - 1000.0 for row in ledger._q.values()]
    assert max(rests) == float(hold or 3600), rests


#: What each provider writes when it states the wait of a per-minute refusal, and the wait in seconds.
STATED = [
    ("OpenAI and Groq, seconds", "Rate limit reached for gpt-5.1. Please try again in 20s.", {}, {}, 20.0),
    ("OpenAI, milliseconds", "Rate limit reached for gpt-5.1 on requests per min. Please try again in 850ms.", {}, {}, 0.85),
    ("Groq, minutes", "Rate limit reached for model `openai/gpt-oss-120b` on tokens per minute (TPM). Please try again in 7m12.5s.", {}, {}, 432.5),
    ("Anthropic and Mistral, the header", "This request would exceed your organization's rate limit.", {}, {"retry-after": "45"}, 45.0),
    ("Codex, a field of the body", "The usage limit has been reached", {"resets_in_seconds": 1260}, {}, 1260.0),
    ("Google, retryDelay", "Resource has been exhausted. \"retryDelay\": \"41s\"", {"status": "RESOURCE_EXHAUSTED"}, {}, 41.0),
]


@pytest.mark.parametrize("words, body, headers, wait", [c[1:] for c in STATED], ids=[c[0] for c in STATED])
def test_the_wait_a_provider_states_is_the_rest_of_its_key(fresh, monkeypatch, words, body, headers, wait):
    """From 1.9.0.7 to 1.9.1.5 the Hermes walk read Google's ``retryDelay`` only: every other wait became 30 s (R12)."""
    class Said(Exception):
        status_code = 429

        def __init__(self):
            super().__init__(f"Error code: 429 - {words}")
            self.body = {"error": {"code": 429, "message": words, "type": "rate_limit_error", **body}}
            self.headers = headers
            self.response = type("R", (), {"status_code": 429, "headers": headers, "text": words})()

    walk = importlib.import_module(type(fresh).__module__.rsplit(".", 1)[0] + ".core.walk")
    learned, real = [], walk.decide.Ledger.refused

    def spy(ledger, r, *a, **k):
        learned.append((r.kind, r.retry_after_s))
        return real(ledger, r, *a, **k)
    monkeypatch.setattr(walk.decide.Ledger, "refused", spy)
    WALK.ends(fresh, monkeypatch, [Said, "hi"], ["hi"], keys=1)
    assert learned and learned[0][0] == "minute_spent", learned
    assert wait - 1.0 <= learned[0][1] <= max(wait, 1.0), learned       # never under a second
