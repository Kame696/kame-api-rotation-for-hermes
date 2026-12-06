"""1.9.0.7 H3 against Hermes itself: the dev clone and the owner's installed v0.23.5 payload.

Hydrogen's request reshaped for another Gemini model has the same ``extra_body`` and profile-owned top-level keys as
Hermes' own ``build_kwargs`` for that model from the same messages; reshaped for a second chat-completions profile it
is the request Hermes itself would build for that profile. Run in the Hermes dev venv (the host's own dependencies),
one subprocess per host tree; skipped where a tree or the venv is absent."""
from __future__ import annotations

import json
import os
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests import test_1_8_2_5_stream_race as R

DEV_VENV = Path.home() / "dev" / "hermes-venv" / "Scripts" / "python.exe"
ROOTS = {
    "dev": Path.home() / "dev" / "hermes-agent",
    "v0.23.5": Path("C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_2026.7946.591.0_x64__sznbd6dv1j3v4"
                    "/app/resources/agent-payload/hermes-agent"),
}

SCRIPT = textwrap.dedent("""
    import importlib.util, json, os, sys
    root, plugin = sys.argv[1], sys.argv[2]
    sys.path.insert(0, root)
    spec = importlib.util.spec_from_file_location("kame_reshape_host", os.path.join(plugin, "core", "reshape.py"))
    rs = importlib.util.module_from_spec(spec); sys.modules["kame_reshape_host"] = rs; spec.loader.exec_module(rs)
    from providers import get_provider_profile
    from agent.transports.chat_completions import ChatCompletionsTransport
    from hermes_cli.config import load_config_readonly
    from hermes_constants import resolve_reasoning_config
    msgs = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "oi"}]
    tools = [{"type": "function", "function": {"name": "terminal", "description": "run",
              "parameters": {"type": "object", "properties": {}}}}]
    def build(provider, model, base_url):
        p = get_provider_profile(provider)
        return ChatCompletionsTransport().build_kwargs(model=model, messages=msgs, tools=tools, provider_profile=p,
            base_url=base_url or p.base_url, reasoning_config=resolve_reasoning_config(load_config_readonly(), model),
            provider_name=provider)
    gem = get_provider_profile("gemini")
    native = gem.base_url
    H = rs.Spot("gemini:gemini-4-hydrogen", "gemini", "gemini-4-hydrogen", native)
    home = build("gemini", "gemini-4-hydrogen", native)
    out = {"same": {}, "other": None}
    for model in ("gemini-3.6-flash", "gemini-2.5-flash", "gemini-3.5-flash"):
        got = rs.for_entry(home, H, rs.Spot("gemini:" + model, "gemini", model, native))
        want = build("gemini", model, native)
        strip = lambda d: {k: v for k, v in d.items() if k != "messages"}
        out["same"][model] = [strip(got), strip(want)]
    other = None
    for name in ("nvidia", "openrouter", "deepseek"):
        if get_provider_profile(name) is not None:
            other = name
            break
    if other is not None:
        prof = get_provider_profile(other)
        target = rs.Spot(other + ":some/model", other, "some/model", prof.base_url)
        got = rs.for_entry(home, H, target)
        want = build(other, "some/model", prof.base_url)
        out["other"] = [other, got, want]
    print("RESULT " + json.dumps(out, default=str))
""")


def _run(root: Path, tmp_path: Path, effort: str):
    home = tmp_path / f"home-{effort or 'none'}"
    home.mkdir()
    cfg = "model:\n  provider: gemini\n  default: gemini-4-hydrogen\n"
    if effort:
        cfg += f"agent:\n  reasoning_effort: {effort}\n"
    (home / "config.yaml").write_text(cfg, encoding="utf-8")
    env = dict(os.environ, HERMES_HOME=str(home))
    env.pop("PYTHONPATH", None)
    proc = subprocess.run([str(DEV_VENV), "-c", SCRIPT, str(root), str(R.PLUGIN_DIR)], capture_output=True,
                          text=True, timeout=240, env=env, cwd=str(tmp_path))
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, proc.stdout[-2000:] + proc.stderr[-4000:]
    return json.loads(line[len("RESULT "):])


@pytest.mark.parametrize("tree", sorted(ROOTS))
@pytest.mark.parametrize("effort", ["high", ""])
def test_reshaped_for_another_gemini_model_is_what_hermes_builds_for_it(tree, effort, tmp_path):
    root = ROOTS[tree]
    if not (DEV_VENV.exists() and root.exists()):
        pytest.skip(f"{tree} tree or the Hermes dev venv is not on this machine")
    result = _run(root, tmp_path, effort)
    for model, (got, want) in result["same"].items():
        assert got == want, (tree, effort, model, got, want)


@pytest.mark.parametrize("tree", sorted(ROOTS))
def test_reshaped_for_a_second_chat_profile_is_the_request_hermes_would_build(tree, tmp_path):
    root = ROOTS[tree]
    if not (DEV_VENV.exists() and root.exists()):
        pytest.skip(f"{tree} tree or the Hermes dev venv is not on this machine")
    result = _run(root, tmp_path, "high")
    if result["other"] is None:
        pytest.skip("no second chat-completions profile registered in this tree")
    name, got, want = result["other"]
    assert got is not None, f"{name}: the build needed a parameter KAME does not hold"
    assert got == want, (tree, name)
