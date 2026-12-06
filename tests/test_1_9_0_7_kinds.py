"""1.9.0.7 H1: the kinds adapter (``core/kinds.py``). Every refusal the port reads becomes one of the decision core's
kinds (PLAN_1.9.0.7.md section 1.1). The bodies are shaped like the owner's ``refusals.jsonl`` rows of 2026-11-24..28,
with every key removed."""
from __future__ import annotations

import importlib

from tests import test_1_8_2_5_stream_race as R

kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")


class GoogleError(Exception):
    """The shape Hermes' Gemini client raises: the text, a status and the parsed body."""

    def __init__(self, status, message, body=None):
        super().__init__(message)
        self.status_code = status
        self.body = body if body is not None else {"error": {"code": status, "message": message}}


def _daily(model_asked, model_named):
    message = "You exceeded your current quota, please check your plan and billing details."
    return GoogleError(429, message, {"error": {
        "code": 429, "status": "RESOURCE_EXHAUSTED", "message": message,
        "details": [
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
                "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                "quotaDimensions": {"model": model_named, "location": "global"}, "quotaValue": "20"}]},
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "58317s"}]}})


def _per_minute(retry="29s"):
    message = "You exceeded your current quota, please check your plan and billing details."
    return GoogleError(429, message, {"error": {
        "code": 429, "status": "RESOURCE_EXHAUSTED", "message": message,
        "details": [
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
                "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                "quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier",
                "quotaDimensions": {"model": "gemini-3.6-flash", "location": "global"}, "quotaValue": "5"}]},
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry}]}})


def test_a_daily_429_is_day_spent_with_the_model_it_names_and_its_stated_return():
    # B0.6: the adapter reports what the body names (the core counts a mismatch, never an alias) and the return the
    # refusal states, which the core keeps for display only (it rests for DAILY_COOLDOWN_S)
    k = kinds.to_kind(_daily("gemini-3.5-flash", "gemini-3.6-flash"), "daily", status=429)
    assert k.kind == decide.DAY_SPENT
    assert k.bucket_named == "gemini-3.6-flash"
    assert k.retry_after_s == 58317.0, "the stated retryDelay, for display only"
    kind, retry, bucket = k                       # it unpacks as the plan's triple
    assert (kind, bucket) == (decide.DAY_SPENT, "gemini-3.6-flash")


def test_a_daily_429_is_read_from_its_quota_id_with_no_verdict_at_all():
    k = kinds.to_kind(_daily("gemini-3.7-flash", "gemini-3.8-flash"), None, status=429)
    assert (k.kind, k.bucket_named) == (decide.DAY_SPENT, "gemini-3.8-flash")


def test_a_per_minute_429_is_minute_spent_with_its_stated_retry():
    k = kinds.to_kind(_per_minute("29s"), "per_minute", status=429)
    assert k.kind == decide.MINUTE_SPENT
    assert k.retry_after_s == 29.0


def test_a_429_resource_exhausted_with_no_window_rests_30_s():
    exc = GoogleError(429, "Resource has been exhausted (e.g. check quota).")
    k = kinds.to_kind(exc, "rate_limit", status=429)
    assert (k.kind, k.retry_after_s) == (decide.MINUTE_SPENT, 30.0)
    k2 = kinds.to_kind(exc, None, status=429)
    assert (k2.kind, k2.retry_after_s) == (decide.MINUTE_SPENT, 30.0)


def test_a_503_high_demand_is_model_busy():
    exc = GoogleError(503, "This model is currently experiencing high demand. Spikes in demand are usually "
                           "temporary. Please try again later.", {"error": {"code": 503, "status": "UNAVAILABLE"}})
    assert kinds.to_kind(exc, "server", status=503).kind == decide.MODEL_BUSY
    assert kinds.to_kind(exc, None, status=503).kind == decide.MODEL_BUSY


def test_a_504_and_the_other_provider_timeouts_are_model_busy():
    for status in (408, 499, 504, 524):
        exc = GoogleError(status, "Deadline expired before operation could complete.")
        assert kinds.to_kind(exc, "timeout", status=status).kind == decide.MODEL_BUSY, status


def test_the_identical_payload_429_is_the_lock_whatever_the_reading_said():
    exc = GoogleError(429, "too_many_requests: The query-per-second (QPS) limit for identical or near-identical "
                           "request payloads has been exceeded")
    assert kinds.to_kind(exc, "payload_repeat", status=429).kind == decide.IDENTICAL_LOCK
    assert kinds.to_kind(exc, "rate_limit", status=429).kind == decide.IDENTICAL_LOCK
    assert kinds.to_kind(exc, None, status=429).kind == decide.IDENTICAL_LOCK
    assert kinds.is_identical_refusal("Identical request payload, slow down")
    assert not kinds.is_identical_refusal("Resource has been exhausted")


class ReadTimeout(Exception):
    """httpx's name, without httpx."""


def test_a_read_timeout_on_kames_own_leg_is_a_dead_connection():
    exc = ReadTimeout("The read operation timed out")
    k = kinds.to_kind(exc, "timeout", status=None, stream_started=True, first_byte=False)
    assert k.kind == decide.DEAD_CONNECTION
    assert kinds.to_kind(ConnectionResetError("reset by peer"), None).kind == decide.DEAD_CONNECTION
    assert kinds.to_kind(ConnectionError("the stream closed"), "other", first_byte=False).kind == \
        decide.DEAD_CONNECTION


def test_a_404_did_you_mean_is_model_missing():
    exc = GoogleError(404, "models/gemini-3.9-flash is not found for API version v1beta, or is not supported for "
                           "generateContent. Did you mean models/gemini-3.8-flash?")
    assert kinds.to_kind(exc, "model_missing", status=404).kind == decide.MODEL_MISSING


def test_hydrogens_explicit_cache_400_is_cache_refused():
    exc = GoogleError(400, "Explicit caching is not supported for models/gemini-4-hydrogen.",
                      {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                 "message": "Explicit caching is not supported for models/gemini-4-hydrogen."}})
    assert kinds.to_kind(exc, "other", status=400, terminal=True).kind == decide.CACHE_REFUSED
    for words in ("CachedContent not found", "cache_control is not supported here"):
        assert kinds.to_kind(GoogleError(400, words), "other", status=400, terminal=True).kind == \
            decide.CACHE_REFUSED, words


def test_a_413_and_a_context_length_400_are_too_big():
    assert kinds.to_kind(GoogleError(413, "Request Entity Too Large"), "other", status=413,
                         terminal=True).kind == decide.TOO_BIG
    exc = GoogleError(400, "This model's maximum context length is 131072 tokens. However, your messages resulted in "
                           "190000 tokens (context_length_exceeded).")
    assert kinds.to_kind(exc, "other", status=400, terminal=True).kind == decide.TOO_BIG


def test_another_refusal_of_the_request_is_a_request_fault():
    exc = GoogleError(400, "Invalid JSON payload received. Unknown name \"foo\" at 'generation_config'.")
    assert kinds.to_kind(exc, "other", status=400, terminal=True).kind == decide.REQUEST_FAULT
    assert kinds.to_kind(GoogleError(400, "blocked"), "content_filter", status=400).kind == decide.REQUEST_FAULT


def test_credentials_and_billing_keep_their_own_kinds():
    for internal in ("auth", "revoked", "denied", "auth_refresh"):
        assert kinds.to_kind(GoogleError(401, "API key not valid"), internal, status=401).kind == decide.CREDENTIAL
    assert kinds.to_kind(GoogleError(402, "billing"), "insufficient_quota", status=402).kind == decide.BILLING


def test_a_stop_is_a_user_stop_and_an_unknown_key_failure_moves_the_key():
    assert kinds.to_kind(InterruptedError("stopped"), None).kind == decide.USER_STOP
    assert kinds.to_kind(RuntimeError("something odd"), "other").kind == decide.DEAD_CONNECTION


def test_every_answer_is_a_core_kind_and_it_never_raises():
    class Hostile(Exception):
        def __str__(self):
            raise RuntimeError("no text")

        @property
        def status_code(self):
            raise RuntimeError("no status")
    for exc, verdict in ((Hostile(), None), (None, None), (Hostile(), object()), (ValueError("x"), "nonsense")):
        k = kinds.to_kind(exc, verdict)
        assert k.kind in decide.KINDS
