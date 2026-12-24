"""1.9.1.6, section 7: a key's free models and its paid ones are not counted together.

OpenRouter and NagaAI give every key a daily number of requests to the models whose id ends in ``:free``, and take paid
models from the credit. Their pages: past the free day "switch to the paid variant of the model, which has no
platform-level request cap" (https://openrouter.ai/docs/api_reference/limits.md); past the credit "Requests to free models
still go through" (https://docs.naga.ac/api-reference/rate-limits.md). Since 1.8 KAME rested the whole key for both, up to an
hour, so a paid model on the same key was never asked. The same cases in Agent Zero: test_v1_9_1_6_free_models.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_1_9_1_6_key_order import C, G, Pool  # noqa: E402

D = sys.modules[G.PACKAGE + ".core.decide"]
FREE_DAY = "Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day"
NINE_HOURS = 9 * 3600.0


def resting(pool, model, keys=("k1",)):
    return pool.engine.healthy_count(f"openrouter:{model}", list(keys)) == 0


def free_day_over(pool, model="meta/llama:free", key="k1"):
    pool.engine.select(f"openrouter:{model}", [key])
    pool.engine.mark(f"openrouter:{model}", key, False, NINE_HOURS, "daily", stated=True, scope="account")


def money_gone(pool, model, key="k1"):
    pool.engine.select(f"openrouter:{model}", [key])
    pool.engine.mark(f"openrouter:{model}", key, False, 3600.0, "insufficient_quota", scope="account")


def seen(pool, *models):
    for model in models:
        pool.engine.select(f"openrouter:{model}", ["k1"])


def test_a_free_day_that_is_over_rests_the_keys_free_models_only():
    pool = Pool("openrouter")
    seen(pool, "qwen/coder:free", "qwen/coder")
    free_day_over(pool)
    assert resting(pool, "meta/llama:free") and resting(pool, "qwen/coder:free")
    assert not resting(pool, "qwen/coder")


def test_credit_that_is_gone_rests_the_keys_paid_models_only():
    pool = Pool("openrouter")
    seen(pool, "qwen/coder:free", "openai/gpt")
    money_gone(pool, "qwen/coder")
    assert resting(pool, "qwen/coder") and resting(pool, "openai/gpt")
    assert not resting(pool, "qwen/coder:free")


def test_an_account_below_zero_rests_both_once_both_said_so():
    """OpenRouter refuses free models too when the balance is negative: the free one says it itself."""
    pool = Pool("openrouter")
    seen(pool, "qwen/coder:free", "openai/gpt")
    money_gone(pool, "openai/gpt")
    money_gone(pool, "meta/llama:free")
    assert resting(pool, "openai/gpt") and resting(pool, "qwen/coder:free")


def test_a_paid_answer_does_not_wake_the_free_models():
    pool = Pool("openrouter")
    seen(pool, "qwen/coder:free")
    free_day_over(pool)
    pool.answer("openai/gpt", "k1")
    assert resting(pool, "qwen/coder:free")


def test_a_provider_with_no_free_ids_is_as_it_was():
    pool = Pool("openrouter")
    seen(pool, "b")
    money_gone(pool, "a")
    assert resting(pool, "b")


@pytest.mark.parametrize("entry, group", [
    ("openrouter:meta/llama:free", "openrouter:free"), ("openrouter:meta/llama:free:global", "openrouter:free"),
    ("openrouter:meta/llama", "openrouter"), ("nagaai:x:FREE", "nagaai:free"), ("acme:free-model", "acme"),
    ("acme:model-free", "acme"), ("ollama:free", "ollama"), ("bare", "bare")])
def test_who_pays_for_a_model(entry, group):
    assert D.paid_from(entry) == group


def test_the_same_reply_goes_on_to_the_free_model_of_the_key():
    """Inside one reply too: the credit refused on the paid model closes the key for paid models, a bad key for all."""
    call = D.CallState(conv="c", started_at=0.0)
    ledger = D.Ledger(clock=lambda: 10.0, wall=lambda: 10.0)
    free = D.Candidate("openrouter:qwen/coder:free", "openrouter", keys=("k1",))
    paid = D.Candidate("openrouter:openai/gpt", "openrouter", keys=("k1",))
    call.refused(D.Refusal(D.BILLING, "openrouter:qwen/coder", "k1", 10.0))
    assert D._free_keys(paid, ledger, 10.0, call)[0] == []
    assert D._free_keys(free, ledger, 10.0, call)[0] == ["k1"]
    call.refused(D.Refusal(D.CREDENTIAL, "openrouter:qwen/coder", "k1", 10.0))
    assert D._free_keys(free, ledger, 10.0, call)[0] == []
