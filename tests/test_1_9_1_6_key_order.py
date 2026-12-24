"""1.9.1.6, section 7, layer 2: when a provider does not say whose limit it is, KAME learns it from use, for the ORDER only.

Half of the refusals that belong to the whole key say only "Too Many Requests". Nothing may rest on a guess (RULES P6,
REJECTED R2: on the owner's own Google logs "two models refused on a key = the key's limit" was wrong in 31 of 37 days), so
the key is asked last, never left out. The same cases in Agent Zero: test_v1_9_1_6_key_order.py.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

T, C = G.load_plugin(ROOT / "hermes-kame-api-rotation")
Q = sys.modules[G.PACKAGE + ".core.provider_quirks"]


class Pool:
    """One provider's keys in the engine, refused and answered as the transport does it."""

    def __init__(self, provider):
        self.provider, self.engine = provider, C.Carousel()

    def refuse(self, model, key, text, kind="rate_limit", seconds=30.0):
        self.engine.mark(f"{self.provider}:{model}", key, False, seconds, kind,
                         scope=Q.quota_reach(kind, "unknown", text, None), account=Q.account_named(text, None))

    def answer(self, model, key):
        self.engine.mark(f"{self.provider}:{model}", key, True)

    def pick(self, model, keys=None):
        key, status = self.engine.select(f"{self.provider}:{model}", keys or FREE)
        assert status == "SUCCESS"
        return key

    def rested(self, model, key):
        self.engine._pools[f"{self.provider}:{model}"][key]["sick_until"] = 0.0


FREE = ["k1", "k2", "k3", "k4", "k5"]


def test_a_silent_provider_that_counts_per_key_is_learned_by_use():
    """Two models refused on k1 and k2 with no word of whose limit it is: the third model starts on a key nobody refused."""
    pool = Pool("acme")
    for model in ("a", "b"):
        for key in ("k1", "k2"):
            pool.refuse(model, key, "Too Many Requests")
    assert [pool.pick("c") for _ in range(3)] == ["k3", "k4", "k5"]


def test_one_refusal_is_not_a_pattern():
    pool = Pool("acme")
    pool.refuse("a", "k1", "Too Many Requests")
    assert pool.pick("c") == "k1"


def test_nothing_rests_by_it():
    """The order only: with every key refused twice, the third model is still asked at once, on every one of them."""
    pool = Pool("acme")
    for model in ("a", "b"):
        for key in FREE:
            pool.refuse(model, key, "Too Many Requests")
    assert sorted(pool.pick("c") for _ in range(5)) == FREE


def test_his_list_on_google_keeps_its_order():
    """The owner's keys: two models run out on the same key and the third still has its day there. Google names the model."""
    pool = Pool("gemini")
    for model in ("gemini-4-hydrogen", "gemini-4-helium"):
        pool.refuse(model, "k1", f"Rate limit exceeded for model {model} (limit: 20 requests per day)")
    assert pool.pick("gemini-3.6-flash") == "k1"
    pool.refuse("gemini-4-hydrogen", "k2", "Too Many Requests")          # said once, it holds for the provider
    pool.refuse("gemini-4-helium", "k2", "Too Many Requests")
    assert pool.pick("gemini-3.5-flash", ["k2", "k3"]) == "k2"


def test_an_answer_on_a_key_put_last_ends_the_rule_for_that_provider():
    pool = Pool("acme")
    for model in ("a", "b"):
        for key in ("k1", "k2"):
            pool.refuse(model, key, "Too Many Requests")
    pool.answer("c", "k1")                                                # so its limits are per model
    assert pool.pick("d") == "k1" and pool.pick("d") == "k2"


def test_another_provider_is_not_touched():
    pool, other = Pool("acme"), Pool("other")
    for model in ("a", "b"):
        pool.refuse(model, "k1", "Too Many Requests")
    assert other.pick("c") == "k1"


NAMED = "Rate limit reached for model `m-70b` in organization `org_01abc` on requests per day (RPD): Limit 1000, Used 1000."


def test_two_keys_of_one_account_are_one_quota():
    """The refusal names the account: once k1 and k2 are known to be of the same one, k1's refusal puts k2 last there."""
    pool = Pool("groq")
    pool.refuse("m-70b", "k1", NAMED, seconds=60)
    pool.refuse("m-70b", "k2", NAMED, seconds=5)
    pool.rested("m-70b", "k2")
    assert pool.pick("m-70b", ["k2", "k3"]) == "k3"                      # k2 is ready again, k1's account is not
    assert pool.pick("m-70b", ["k2"]) == "k2"                            # and is still asked when nothing else is left
    assert pool.pick("m-8b", ["k2", "k3"]) == "k2"                       # another model has a limit of its own


def test_a_burst_of_other_refusals_teaches_nothing():
    """A busy server, a dead connection or a refused key says nothing about a limit."""
    pool = Pool("acme")
    for model in ("a", "b"):
        for kind in ("server", "timeout", "denied"):
            pool.refuse(model, "k1", "busy", kind=kind)
    assert pool.pick("c") == "k1"


def test_the_account_a_refusal_names_reaches_the_order():
    """Through the transport's own path: the same Groq refusal on two keys, and the second key goes last while it holds."""
    engine = C.Carousel()
    transport = T.KameTransport(engine=engine)
    for key in ("k1", "k2"):
        error = G.build_exception({"status": 429, "exception_type": "RateLimitError", "headers": {"retry-after": "30"},
                                   "body": {"error": {"message": NAMED, "type": "requests", "code": "rate_limit_exceeded"}}})
        transport._on_failure("groq:m-70b", key, error, "groq:m-70b", 1, False)
    assert engine.limits.last("groq", "k2", "groq:m-70b", time.time())
    assert not engine.limits.last("groq", "k3", "groq:m-70b", time.time())
