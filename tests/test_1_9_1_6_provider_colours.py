"""1.9.1.6 (owner points 216-224): the provider's colour on the rings, and the limit a key's models share.

What a screen calls shared comes only from the provider's own words (``KeyLimits.shared``): a refusal that says the
whole key, taken back by one that names the model or by another model answering on that key."""
from __future__ import annotations

import importlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import test_1_9_0_7_aux_buckets as B

R = B.R
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NOW = 1_765_000_000.0
#: What Hermes (plugins/model-providers) and Agent Zero v2.16 (conf/model_providers.yaml) offer, read on GitHub 2026-12-22.
OFFERED = """actual ai-gateway alibaba alibaba-coding-plan anthropic arcee azure-foundry bedrock commandcode deepinfra deepseek
fireworks gemini gmi huggingface kilocode kimi-coding lmstudio meta-ai minimax nebius-token-factory nous novita nvidia
ollama-cloud openai-codex opencode-zen openrouter qwen-oauth router stepfun tencent-tokenhub upstage vertex xai xiaomi zai
a0_venice cerebras cometapi github_copilot google groq lm_studio llama_cpp mistral moonshot nebius nvidia_nim ollama omlx
openai azure sambanova venice vllm zai_coding""".split()


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_rings_wear_the_providers_colours():
    done = subprocess.run(["node", str(HERE / "ui_provider_colours_1916.mjs")], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


def _carousel():
    return importlib.import_module(f"{R.PACKAGE}.core.carousel").Carousel()


def _groups(carousel):
    return {name: row["limit_group"] for name, row in carousel.snapshot(now=NOW + 1).items()}


def test_only_the_providers_words_make_a_limit_shared():
    c = _carousel()
    a, b, free = "openrouter:model-a", "openrouter:model-c", "openrouter:model-a:free"
    for identity in (a, b, free, "gemini:g"):
        c.select(identity, ["key-one-000001", "key-two-000002"], now=NOW)
    assert set(_groups(c).values()) == {""}, "nothing was said yet"
    c.mark(a, "key-one-000001", False, 60.0, "rate_limit", now=NOW, scope="unknown")
    assert _groups(c)[a] == "", "silence is not a statement"
    c.mark(a, "key-one-000001", False, 60.0, "rate_limit", now=NOW, scope="account")
    said = _groups(c)
    assert said[a] == said[b] == "openrouter"
    assert said[free] == "" and said["gemini:g"] == "", "the free models and another provider have limits of their own"
    c.mark(b, "key-two-000002", False, 60.0, "daily", now=NOW, scope="per_model")
    assert _groups(c)[a] == "", "the provider named one model: it counts per model"


@pytest.mark.skipif(not (ROOT.parent / "agent-zero" / "current").is_dir(), reason="the Agent Zero port is not beside this checkout")
def test_the_two_apps_draw_from_the_same_tables():
    hermes = (ROOT / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")
    a0 = (ROOT.parent / "agent-zero" / "current" / "webui" / "kame-view.js").read_text(encoding="utf-8")

    def table(text, name, close):
        body = re.search(rf"const {name} = (?:new Set\()?[\[{{](.*?){close}", text, re.S).group(1)
        return sorted(re.findall(r"[\w.#-]+", body.replace('"', " ").replace("'", " ")))

    for name, close in (("PROVIDER_PALETTE", r"\]"), ("PROVIDER_LOOK", r"\n\}"), ("PROVIDER_SAME", r"\n\}"), ("LOCAL_PROVIDERS", r"\]\)")):
        assert table(hermes, name, close) == table(a0, name, close), name
    known = {w for name in ("PROVIDER_LOOK", "PROVIDER_SAME") for w in table(hermes, name, r"\n\}")}
    plain = {"actual", "router"}      # their own name already reads well; the colour is the first free one
    assert {p.replace("_", "-") for p in OFFERED} - known - plain == set(), "a provider an app offers has no name here"
    chain = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain").LOCAL_PROVIDERS
    assert {p.replace("_", "-") for p in chain} == set(table(hermes, "LOCAL_PROVIDERS", r"\]\)"))
