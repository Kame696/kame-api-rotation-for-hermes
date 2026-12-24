"""1.9.1.6: an aggregator (OpenRouter, Tencent TokenHub) relays the failure of the host behind it.

OpenRouter's everyday refusal of a free model is a 429 "Provider returned error" whose ``metadata.raw`` says "temporarily
rate-limited upstream. Please retry shortly". Hermes' port read every relayed failure as "the request is at fault", so with
ONE model the reply ended in an error at the first one; Agent Zero read a busy model. It is the model's host that is busy:
the next model at once, no key rested, and with no other model the same one is asked again. Only a relayed 400, 404, 413 or
422 speaks of the request, and that one still ends.
"""
from __future__ import annotations

import importlib

import pytest

from decide_under_test import D
from tests import test_1_9_0_7_walk_one_key as ONE
from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_1_6_broken_answer import Asker, refusal

kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")
fresh = ONE.fresh


def openrouter(status):
    return refusal("Provider returned error", {"error": {"message": "Provider returned error", "code": status, "metadata": {
        "raw": "deepseek/x:free is temporarily rate-limited upstream. Please retry shortly", "provider_name": "Chutes"}}}, status)


@pytest.mark.parametrize("status", [401, 402, 403, 429, 500, 502, 503, 529])
def test_a_relayed_failure_of_the_host_is_a_busy_model(status):
    assert kinds.to_kind(openrouter(status), "upstream_error", status=status, terminal=True).kind == D.MODEL_BUSY


@pytest.mark.parametrize("status", [400, 404, 413, 422])
def test_a_relayed_failure_about_the_request_still_ends(status):
    assert kinds.to_kind(openrouter(status), "upstream_error", status=status, terminal=True).kind in D.REQUEST_KINDS


@pytest.mark.parametrize("status", [429, 502, 503])
def test_one_model_and_one_key_goes_on_after_a_relayed_failure(fresh, status):
    ONE._alone()
    asker = Asker({ONE.H: [("raise", openrouter(status)), ("fast", 0.1)]})
    out, err, stuck, _started, th = ONE._run(fresh, asker, limit=15.0)
    try:
        assert not stuck and not err, err
        assert R.shown(out) == "gemini-4-hydrogen here"
    finally:
        asker.closed = True
        th.join(5.0)


@pytest.mark.parametrize("status, message, kind", [
    (500, "Context size has been exceeded.", D.REQUEST_FAULT),                      # llama.cpp: was asked for ever
    (403, "The request was refused: inappropriate content", D.REQUEST_FAULT),       # was the key's fault, key after key
    (503, "No available channel for model m under group g", D.MODEL_BUSY),          # nobody serves it now: a wait
    (429, "slow down", D.MINUTE_SPENT), (403, "Forbidden", D.REQUEST_FAULT), (403, "Forbidden", D.CREDENTIAL)])
def test_a_terminal_other_is_the_request_on_a_403_and_a_500_never_on_a_503(status, message, kind):
    internal = "denied" if kind == D.CREDENTIAL else "other"
    assert kinds.to_kind(refusal(message, None, status), internal, status=status, terminal=internal == "other").kind == kind
