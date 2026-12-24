"""1.9.1.6: four findings of the review of 2026-12-23 in the shared core and the reader of denials (F4, F7, F8, F9;
``research/1.9.1.6/REVIEW.md``). The core is one file in both ports (guard G5)."""
from __future__ import annotations

import importlib

import pytest

from decide_under_test import D, H, KEYS, M35, M36, M37, M38, FakeStats, ledger, owner

from test_1_9_1_5_fan import ends_in
from test_1_9_1_6_best_model_back import LATER, the_storm
from tests import test_1_8_2_5_stream_race as R
from tests import test_1_9_1_6_model_denied as DENIED

quirks = importlib.import_module(f"{R.PACKAGE}.core.provider_quirks")
kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")
fresh = DENIED.fresh
ALL = (H, M38, M37, M36, M35)


# ------------------------------------------------------------------------ F4: whose denial it is
@pytest.mark.parametrize("words", [
    "You have insufficient permissions for this operation. Missing scopes: model.request, api.model.read",
    "Access to our models is unavailable in your country",
    "This token has no access to any models",
    "This key may not call models of this project",
])
def test_a_denial_of_the_key_that_only_mentions_models_is_the_keys(words):
    assert not quirks.names_one_model(words)


@pytest.mark.parametrize("words", [
    "This token has no access to model gpt-5",
    "You don't have access to the model with the specified model ID.",
    "Your account is not authorized to access this model.",
    "User has not agreed to Llama3.2 model terms",
    "model use not permitted",
    "your current token plan not support model (2061)",
    "Model gemini-3.8-flash is not available on the Workers Free plan",
    "Your plan does not include access to the model.",
])
def test_a_denial_of_one_model_still_leaves_the_key_its_others(words):
    """The words of the documented denials that name one (``research/1.9.1.6/what_ends_a_reply.py``)."""
    assert quirks.names_one_model(words)


def test_a_missing_permission_is_not_asked_again_on_every_model(fresh):
    said = DENIED.refusal(403, "You have insufficient permissions for this operation. Missing scopes: model.request")
    plan = DENIED.ByModel({"gemini-3.8-flash": [said], "gemini-3.7-flash": [said]})
    out, _took = DENIED.DEN._run(fresh, plan)
    assert "error" in out
    assert len(plan.asked) == len(DENIED.DEN.KEYS), "once for each key, not for each key and model"


# --------------------------------------------------------------------- F7: one model's free allowance
def test_one_models_allowance_over_leaves_the_key_its_other_models():
    one, all_of_it = D.CallState("c", 0.0), D.CallState("c", 0.0)
    one.refused(D.Refusal(D.BILLING, H, KEYS[0], 0.0, one_model=True))
    all_of_it.refused(D.Refusal(D.BILLING, H, KEYS[0], 0.0))
    assert D.refused_key(one.bad_keys, H, KEYS[0]) and not D.refused_key(one.bad_keys, M38, KEYS[0])
    assert D.refused_key(all_of_it.bad_keys, M38, KEYS[0]), "no credit is every model's"


def test_a_spent_key_the_port_holds_is_still_asked_again():
    """The first fix of F7 read the port's hold of a resting key (a mark on this model) as a refusal of the call: with every
    day over, both apps would have asked every 300 s, then once an hour, not from 20 s on. Agent Zero's older
    test_v1_9_0_7_kept_promises caught it; Hermes had none."""
    (ldg, clk), stats = ledger(), FakeStats()
    main = next(c for c in owner() if c.entry == H)
    cs = D.CallState("c", clk())
    for key in main.keys:
        ldg.refused(D.Refusal(D.DAY_SPENT, H, key, clk(), free="*", limit=20), "c", main.domain, pool_size=len(main.keys))
        cs.bad_keys.add((H, key))
    clk.advance(D.SPENT_AGAIN_S + 1.0)
    assert len(D._spent_due(main, cs, ldg, clk())) == len(main.keys)
    act = D.next_action(cs, [main], ldg, stats, clk())
    assert (act.do, act.entry, act.why) == ("send", H, D.WHY_AGAIN)
    cs.refusals.append(D.Refusal(D.BILLING, H, main.keys[0], clk(), one_model=True))
    assert main.keys[0] not in [k for _at, k in D._spent_due(main, cs, ldg, clk())]


@pytest.mark.parametrize("kind, words, one", [
    ("insufficient_quota", "Free allocated quota exceeded.", True),
    ("insufficient_quota", "The free tier of the model has been exhausted. If you wish to continue access the model on a "
                           "paid basis, please disable the use free tier only mode", True),
    ("billing", "Insufficient account balance", False),
    ("insufficient_quota", "You exceeded your current quota, please check your plan and billing details.", False),
    ("denied", "This key may not use model gpt-5", True),
    ("auth", "Invalid key for model gpt-5", False),
])
def test_the_walk_reads_how_far_a_refusal_reaches(kind, words, one):
    assert kinds.of_one_model(kind, DENIED.DEN.Refusal(403, words), None) is one


# --------------------------------------------------------- F8: two models of one day may both keep company
def test_each_model_of_a_shared_day_may_keep_the_reply_company():
    ldg, _clk = ledger()
    ends_in(ldg, 10.0, KEYS, (H, M37, M36, M35))
    cands = owner(keys=KEYS, entries=ALL)
    ldg._shares[M38] = M37                       # the provider named 3.7's limit in a refusal of 3.8 (RULES F11)
    stats = FakeStats(words={e: [5.0] * 10 for e in ALL}, rates={e: (10, 10) for e in ALL})
    number, room = D._company(cands, ldg, stats)
    assert {M38, M37} <= room, room
    apart, _room = D._company([c for c in cands if c.entry != M37], ldg, stats)
    assert number == apart, "one day, counted once"


# --------------------------------------------------------- F9: the quick way back is for keys called free
def test_on_keys_nobody_called_free_the_best_model_keeps_its_clock(monkeypatch):
    monkeypatch.setattr(D.Ledger, "is_free", lambda *_a: False)
    after, _leg, _quiet = the_storm()
    assert after is None or after > LATER, after


# ------------------------------------------------------------------ A7: a long word costs no time
@pytest.mark.parametrize("tail", ["7" * 60000, "a1" * 30000, "x" * 60000], ids=["digits", "both", "letters"])
def test_a_refusal_with_a_very_long_word_is_read_at_once(tail):
    import time

    started = time.perf_counter()
    quirks.quota_reach("rate_limit", "", "Rate limit exceeded for " + tail, {"error": {"message": "limit for " + tail}})
    kinds.of_one_model("denied", DENIED.DEN.Refusal(403, "not allowed for " + tail), None)
    kinds.of_one_model("insufficient_quota", DENIED.DEN.Refusal(402, "quota over for " + tail), None)
    assert time.perf_counter() - started < 0.5
