"""1.9.1.6, section 7: how far a limit reaches, read from the provider's own words.

A refusal can cover one model, or every model of the key. Until 1.9.1.5 the plugin read the kind of error well and its
reach badly: about half of the documented limit errors. Two mistakes, opposite ones: money that is gone on the whole
account rested one model (the key's other models were then asked for nothing), and one model's free trial rested the
whole key. The rows are the providers' documents (the answer key) and the pages read on 2026-12-22; each is run through
the real path (``KameTransport._on_failure``) and graded on what the engine was told.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_1_9_1_6_key_order import G  # noqa: E402  (loads the plugin as the host does)

QUIRKS, QUOTA, RULES = (importlib.import_module(f"{G.PACKAGE}.core.{name}")
                        for name in ("provider_quirks", "quota", "provider_rules"))
ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "tools" / "provider_doc_gate.py"
KEYS = [*sorted((ROOT / "research" / "1.8.2.7" / "expected").glob("verdicts-*.jsonl")),
        ROOT / "research" / "1.9.1.6" / "official_limits.jsonl"]
#: The answer keys stay in the author's workspace (the Agent Zero repository carries a copy, and grades the same core).
pytestmark = pytest.mark.skipif(not KEYS[-1].is_file(), reason="the providers' answer keys are not in this checkout")

#: The account is out of money, or its plan is over: no model of that key can answer.
MONEY = [
    "doc-xai-403-credits-exhausted", "doc-baidu-403-account-overdue", "doc-baidu-403-coding-plan-subscription-problem",
    "doc-volcano-ark-403-account-overdue", "doc-novita-403-not-enough-balance", "doc-fireworks-412-account-suspended",
    "doc-upstage-403-key-not-allowed", "doc-upstage-403-studio-quota", "doc-upstage-429-usage-limit-exceeded",
    "doc-venice-401-inactive-pro-key", "doc-vercel-403-customer-verification", "doc-watsonx-403-token-quota-reached",
    "doc-baichuan-nostatus-insufficient-balance", "an-spend-cap",
    # read on 2026-12-22: the providers both apps offer that nobody had read, and the ones misread
    "zai-no-balance", "zai-plan-expired", "zai-enterprise-expired", "kimi-no-balance", "kimi-no-token-quota",
    "alibaba-arrears", "minimax-no-balance", "minimax-no-credit",
]
#: A counter the provider says is the account's or the key's.
WHOLE_KEY = [
    "doc-bedrock-400-service-quota-exceeded", "doc-bedrock-429-throttling-generic",
    "doc-cloudflare-429-3036-daily-neurons", "doc-cloudflare-429-4006-daily-neurons",
    "doc-ollama-cloud-429-session-usage-limit", "doc-kilocode-429-free-models-per-ip",
    "doc-baidu-429-user-qps-rate-limit-exceeded", "doc-baidu-429-coding-plan-quota-exceeded",
    "doc-cohere-429-trial-key-per-minute", "doc-cohere-429-trial-token-per-minute",
    "doc-ai-horde-429-too-many-prompts-concurrency", "doc-venice-429-error-budget-429", "or-in-flight", "or-free-day",
    "zai-5h", "zai-week", "zai-fair-use", "zai-5h-no-balance", "zai-7d-spend-limit", "kimi-concurrency", "kimi-rpm",
    "kimi-tpm", "kimi-tpd", "minimax-5h", "pplx-requests", "naga-free-day", "naga-concurrency", "newapi-requests",
    "newapi-total", "aion-usage", "commandcode-5h", "doc-tokenrouter-429-rate-limit-with-retry-after",
    "doc-cloudflare-429-3021-per-minute", "doc-perplexity-429-rate-limit-analytics",
]
#: One model's allowance: the key's other models go on.
ONE_MODEL = [
    "doc-volcano-ark-429-free-trial-quota-exceeded", "doc-qwen-oauth-403-free-tier-only-exhausted-403",
    "doc-tencent-tokenhub-402-free-quota-exhausted-402", "oa-rpm-model-named", "groq-day-model-named", "an-org-minute",
    "zai-rate", "zai-overloaded", "zai-model-not-in-plan", "alibaba-rate", "alibaba-tokens-a-minute",
    "alibaba-tokens-a-minute-as-openai", "alibaba-free-tier-only", "alibaba-free-quota-over", "azure-rate",
    "minimax-rate", "minimax-model-not-in-plan", "minimax-high-load", "pplx-tokens", "pplx-overloaded",
    "commandcode-org-cap", "gigachat-402", "sambanova-rate",
]


@pytest.fixture(scope="module")
def graded(tmp_path_factory):
    work = tmp_path_factory.mktemp("reach")
    wanted = {*MONEY, *WHOLE_KEY, *ONE_MODEL}
    lines = [line for key in KEYS for line in key.read_text(encoding="utf-8").splitlines()
             if line.strip() and json.loads(line)["shape_id"] in wanted]
    (work / "key.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(GATE), "--key", str(work / "key.jsonl"), "--out", str(work / "out.json")],
                   capture_output=True, timeout=240, cwd=str(ROOT))
    return {row["shape_id"]: row for row in json.loads((work / "out.json").read_text(encoding="utf-8"))}


@pytest.mark.parametrize("shape", MONEY)
def test_no_money_left_rests_the_whole_key(graded, shape):
    assert graded[shape]["kind"] == "insufficient_quota"
    assert graded[shape]["produced"]["scope"] == "account"


@pytest.mark.parametrize("shape", WHOLE_KEY)
def test_a_limit_the_provider_calls_the_keys_is_the_keys(graded, shape):
    assert graded[shape]["produced"]["scope"] == "account"


@pytest.mark.parametrize("shape", ONE_MODEL)
def test_a_limit_of_one_model_leaves_the_others_free(graded, shape):
    assert graded[shape]["produced"]["scope"] == "model"


def test_a_budget_held_by_running_requests_is_a_short_wait(graded):
    """OpenRouter, 402 with ``Retry-After``: 1.9.1.5 rested the key for an hour over a wait of seconds."""
    row = graded["or-in-flight"]
    assert row["kind"] != "insufficient_quota" and row["hold_s"] == pytest.approx(10, abs=1)


@pytest.fixture(scope="module")
def reach():
    spec = importlib.util.spec_from_file_location(
        "kame_quirks_1916", ROOT / "hermes-kame-api-rotation" / "core" / "provider_quirks.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.quota_reach


@pytest.mark.parametrize("text", [
    "Rate limit exceeded for model gemini-4-hydrogen",                                      # 398 in the owner's Hermes log
    "Rate limit reached for model `llama-3.3-70b-versatile` in organization `org_x` on tokens per minute",
    "Rate limit reached for gpt-5 in organization org-x on requests per min (RPM): Limit 500",
    "You have exceeded the quota for the claude-sonnet-5 model",
    "Usage limit for this model reached",
])
def test_the_refusal_names_the_model(reach, text):
    assert reach("rate_limit", "unknown", text, None) == "per_model"
    # A named model outranks an account word beside it, as in the readers.
    assert reach("rate_limit", "account", text, None) == "per_model"


@pytest.mark.parametrize("text", [
    "Too Many Requests",
    "Rate limit exceeded",
    "Rate limit exceeded. Upgrade for model access.",
    "This request would exceed your organization's rate limit of 50 requests per minute",   # Anthropic: per model class
    "Resource has been exhausted (e.g. check quota).",
])
def test_silence_is_never_turned_into_a_reach(reach, text):
    assert reach("rate_limit", "unknown", text, None) == "unknown"


def test_only_a_counter_or_money_has_a_reach(reach):
    for kind in ("server", "timeout", "denied", "other", "auth"):
        assert reach(kind, "unknown", "You have reached your session usage limit", None) == "unknown"


def test_money_named_for_one_model_only_by_its_free_allowance(reach):
    """Credits are the account's even when the sentence names the model that was asked."""
    assert reach("insufficient_quota", "unknown", "Insufficient credits for model gpt-5", None) == "account"
    assert reach("insufficient_quota", "account", "The free tier of the model has been exhausted.", None) == "per_model"


@pytest.fixture(scope="module")
def core():
    spec = importlib.util.spec_from_file_location(
        "kame_1916", ROOT / "hermes-kame-api-rotation" / "core" / "__init__.py",
        submodule_search_locations=[str(ROOT / "hermes-kame-api-rotation" / "core")])
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["kame_1916"] = module
    spec.loader.exec_module(module)
    return module


ALIBABA = "You exceeded your current quota, please check your plan and billing details."
NO_CREDIT = {"message": "Rate limit exceeded.", "type": "insufficient_quota", "code": "insufficient_quota"}


@pytest.mark.parametrize("inside_only", [True, False], ids=["as the OpenAI client hands it", "whole"])
def test_a_documented_code_is_read_at_its_own_address(core, inside_only):
    """The OpenAI client hands over what is inside ``error``. The rules of an address looked for the wrapper, so in real
    use they never held: a per-minute limit of Alibaba, or of one SambaNova model, was an account out of money."""
    def read(url, inner):
        error = Exception(inner["message"])
        error.request = type("Request", (), {"url": url})()
        return core.classify(status_code=429, error_message=str(error), error=error, now_epoch=1.0,
                             error_body=inner if inside_only else {"error": inner})

    ours = read("https://api.sambanova.ai/v1/chat/completions", NO_CREDIT)
    assert (ours.reason, ours.quota_scope) == ("rate_limit", "per_model")
    assert read("https://api.openai.com/v1/chat/completions", NO_CREDIT).reason == "billing"
    assert read("https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions",
                {**NO_CREDIT, "message": ALIBABA}).reason == "rate_limit"


@pytest.mark.parametrize("shape", ["zai-5h", "zai-5h-no-balance", "kimi-tpd", "minimax-5h", "aion-usage", "commandcode-5h",
                                   "alibaba-tokens-a-minute", "alibaba-tokens-a-minute-as-openai", "sambanova-rate"])
def test_a_wait_is_not_read_as_no_money(graded, shape):
    assert graded[shape]["kind"] != "insufficient_quota"


@pytest.mark.parametrize("shape", ["alibaba-free-tier-only", "alibaba-free-quota-over", "commandcode-org-cap", "gigachat-402"])
def test_one_models_money_is_money_and_only_that_models(graded, shape):
    assert graded[shape]["kind"] == "insufficient_quota" and graded[shape]["produced"]["scope"] == "model"


def test_a_day_of_tokens_is_a_day_and_a_web_servers_name_is_not(graded):
    assert graded["kimi-tpd"]["produced"]["window"] == "per_day"
    assert QUOTA.detect_quota_window("Too many requests. <address>Apache httpd</address>") != "per_day"


@pytest.mark.parametrize("text", ["\u65e5\u6d41\u63a7\u8d85\u9650", "\u5e76\u53d1\u6d41\u63a7\u8d85\u9650",
                                  "\u7528\u6237\u6d41\u91cf\u53d7\u9650"])
def test_iflyteks_own_words_are_a_limit_of_the_key(text):
    assert QUIRKS.reinterpret(None, "other", text, None) == "per_minute"
    assert QUIRKS.quota_reach("per_minute", "unknown", text, None) == "account"


@pytest.mark.parametrize("url,surface", [
    ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "alibaba_chat"),
    ("https://dashscope.aliyuncs.com/compatible-mode/v1", "alibaba_chat"),
    ("https://coding-intl.dashscope.aliyuncs.com/v1", "alibaba_chat"),
    ("https://coding.dashscope.aliyuncs.com/v1", "alibaba_chat"),
    ("https://ws-1.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1", "alibaba_chat"),
    ("https://api.z.ai/api/coding/paas/v4", "zai_chat"), ("https://open.bigmodel.cn/api/paas/v4", "zai_chat"),
    ("https://open.bigmodel.cn/api/coding/paas/v4", "zai_chat"), ("https://api.giga.chat/v1", "gigachat_chat"),
    ("https://api.giga.chat/api/v1", "gigachat_chat"),
    ("https://gigachat.devices.sberbank.ru/api/v1", "gigachat_chat"),
    ("https://maas.aliyuncs.com.example.org/compatible-mode/v1", ""),
])
def test_a_code_that_means_that_only_at_an_address_is_read_at_all_its_addresses(url, surface):
    error = RuntimeError("refused")
    error.request = types.SimpleNamespace(url=url + "/chat/completions")
    assert (RULES.api_surface(error) or "") == surface
