"""Check the host facts that KAME's *non*-decisions rest on.

Decision 45 says a piece not ported must cite the host's own line. A citation
is a claim about somebody else's code, and somebody else's code moves. This
turns each citation into a check: if Hermes ever changes so that a piece KAME
deliberately did not port becomes reachable, this fails and says so.

Reads host source and executes Gemini and current runtime contracts in isolated
subprocesses. No provider is contacted, no credentials are read and no installed
plugin or production files are changed. Each runner uses a temporary home and
positive/negative controls; HOST_ALERTS.md records exact scope and UI limitations.

    python tools/host_assumptions.py
"""

from __future__ import annotations

# --- do not write into the owner's evidence -------------------------------
# These tools load the real plugin, and the real plugin records what it sees
# beside the *installed* state file. Running the gate therefore appended its
# 13,561 corpus refusals to `refusals.jsonl` on this machine and filled its
# 8 MB ceiling at 14:01 on 2026-09-06 -- twenty minutes before the owner ran
# the session those recordings existed to explain. The evidence for a real
# refusal was lost to a measurement of a synthetic one.
#
# Set before the plugin is imported, so its modules read it at first use. Only
# this process is affected; nothing about the installed plugin changes.
import os as _os

_os.environ.setdefault("KAME_RECORDER_DISABLED", "1")
_os.environ.setdefault("KAME_CALL_TIMINGS_DISABLED", "1")
# ---------------------------------------------------------------------------

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / "AppData/Local/hermes"))
# The Store build has no hermes-agent\ in its home (2026-12-02): host_gates.ps1 passes the exported source here.
AGENT = Path(os.environ.get("KAME_HERMES_ROOT") or HERMES_HOME / "hermes-agent")

failures: List[str] = []

_gemini_contract_report = None
_runtime_contract_report = None


def _runtime_executed_contract(name):
    """Use host's dependency-complete interpreter; cache one isolated execution."""
    global _runtime_contract_report
    if _runtime_contract_report is None:
        import json
        import subprocess
        candidates = (AGENT / "venv/Scripts/python.exe", AGENT / "venv/bin/python")
        python = next((str(p) for p in candidates if p.is_file()), sys.executable)
        script = Path(__file__).with_name("host_runtime_contracts.py")
        try:
            proc = subprocess.run([python, "-B", str(script), "--host", str(AGENT)],
                                  capture_output=True, text=True, timeout=180)
            report = json.loads(proc.stdout.strip().splitlines()[-1])
            if proc.returncode not in (0, 1) or not isinstance(report, dict):
                raise ValueError("invalid contract process result")
            _runtime_contract_report = report
        except Exception as exc:
            _runtime_contract_report = {"error": f"runtime contract failed: {type(exc).__name__}"}
    report = _runtime_contract_report
    row = report.get("checks", {}).get(name, {})
    if row.get("passed") is True and report.get("mutation_detected", {}).get(name) is True:
        return True, True
    return report.get("error") or row.get("detail") or "unverified runtime contract", True


def _gemini_executed_contract(name):
    """Cache one isolated real-host run, including negative mutation checks."""
    global _gemini_contract_report
    if _gemini_contract_report is None:
        import json
        import subprocess
        script = Path(__file__).with_name("host_gemini_contracts.py")
        try:
            proc = subprocess.run([sys.executable, "-B", str(script), "--host", str(AGENT)],
                capture_output=True, text=True, timeout=90)
            report = json.loads(proc.stdout.strip().splitlines()[-1])
            if proc.returncode not in (0, 1) or not isinstance(report, dict):
                raise ValueError("invalid contract process result")
            _gemini_contract_report = report
        except Exception as exc:
            _gemini_contract_report = {"error": f"contract runner failed: {type(exc).__name__}"}
    report = _gemini_contract_report
    check_row = report.get("checks", {}).get(name, {})
    if check_row.get("passed") is True and report.get("mutation_detected", {}).get(name) is True:
        return True, True
    return report.get("error") or check_row.get("detail") or "contract or negative control did not pass", True


def check(label: str, got, want, meaning: str = "") -> bool:
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  {got!r}")
        print(f"        want {want!r}")
        if meaning:
            print(f"        means: {meaning}")
        failures.append(label)
    return ok


def read(relative: str) -> List[str]:
    return (AGENT / resolved(relative)).read_text(encoding="utf-8", errors="replace").splitlines()


#: 1.9.0.7 P1: host files a newer Hermes moved. Until 1.9.0.6 a missing file stopped the whole run with a traceback
#: (Hermes v0.23.5 has no ``agent/gemini_native_adapter.py``); every fact read from it is now a FAIL that names the
#: new place, and the rest of the run goes on.
#: 2026-12-06: Hermes v0.23.6 moved the transcription command and the subagent runner; the facts read there (the
#: pre_transcription fields and return, no child timeout, the heartbeat stale cycles) are unchanged at the new place.
MOVED = {
    "agent/gemini_native_adapter.py": "plugins/model-providers/google/native_adapter.py",   # Hermes v0.23.5
    "tools/transcription_command.py": "speech/transcription/command.py",                   # Hermes v0.23.6
    "tools/delegate_tool_config.py": "agent/subagents/config.py",                          # Hermes v0.23.6
    "tools/delegate_tool_child_run.py": "agent/subagents/child_run.py",                    # Hermes v0.23.6
}


#: Hermes 1.0.0 (2e0157dd): Gemini left the source tree for the catalog plugin ``google``, installed in the home.
#: The value is an absolute path, so ``AGENT / resolved(...)`` reads it as is.
HOME_MOVED = {
    "agent/gemini_native_adapter.py": str(HERMES_HOME / "plugins" / "google" / "native_adapter.py"),
}


def resolved(relative: str) -> str:
    """Where a host file is on this host: its old place, where Hermes moved it in its tree (MOVED), or the home
    plugin that now carries it (HOME_MOVED). The facts read from it are the same checks either way."""
    if (AGENT / relative).is_file():
        return relative
    moved = MOVED.get(relative)
    if moved and (AGENT / moved).is_file():
        return moved
    home = HOME_MOVED.get(relative)
    return home if home and Path(home).is_file() else relative


def missing_source(relative: str) -> str:
    """Why ``relative`` cannot be read on this host, or ``""`` when it can."""
    if (AGENT / relative).is_file():
        return ""
    moved = MOVED.get(relative)
    if moved and (AGENT / moved).is_file():
        return f"{relative} is not on this host; it moved to {moved}: re-check this fact there"
    if Path(resolved(relative)).is_absolute():
        return ""  # Hermes 1.0.0: the file now lives in a home plugin (HOME_MOVED), read there
    return f"{relative} is not on this host"


def find(lines: List[str], pattern: str, *, start: int = 0) -> Optional[int]:
    """1-based line number of the first match at or after ``start``."""
    rx = re.compile(pattern)
    for index in range(start, len(lines)):
        if rx.search(lines[index]):
            return index + 1
    return None


def find_all(lines: List[str], pattern: str) -> List[int]:
    rx = re.compile(pattern)
    return [i + 1 for i, line in enumerate(lines) if rx.search(line)]


def enclosing_def(lines: List[str], line_number: int) -> str:
    for index in range(line_number - 1, -1, -1):
        stripped = lines[index].lstrip()
        if stripped.startswith("def "):
            return stripped.split("(")[0][4:].strip()
    return ""


# ── the assumptions ───────────────────────────────────────────────────────


def the_empty_retry_never_asks_the_pool(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("empty_retry")


def the_only_outside_selection_is_per_turn(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("pool_selection")


def the_key_only_changes_on_the_error_path(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("credential_swap")


def a_content_refusal_never_reaches_the_hook(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("content_refusal")


def the_hook_still_carries_the_two_counts(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("success_fields")


def most_error_reports_never_reach_the_classifier(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("error_classification")


def every_api_hook_the_host_offers_is_accounted_for(
    names: Optional[set] = None,
) -> Tuple[object, object]:
    """No API-side hook exists that KAME has never looked at.

    The host dispatches two dozen hook names. Most are about tools, skills,
    sessions and the gateway and have nothing to do with a credential, but
    the ones naming an API request are exactly this plugin's business, and a
    new one appearing is the shape "we left something on the table" takes.

    Three of the four are registered. The fourth, ``api_request_error``, is
    read-only reporting whose two most common sites never run
    ``classify_api_error`` at all — see the check above and section 6.10.23.
    """
    dispatch = re.compile(
        r"(?:invoke_hook|run_hook|has_hook|_invoke_hook)\(\s*\n?\s*['\"]([a-z_]+)['\"]"
    )
    if names is None:
        names = set()
        names.update(_dispatched_hook_names(dispatch))
    return _api_hooks(names), [
        "api_request_error",
        "post_api_request",
        "pre_api_request",
        "transform_api_error_classification",
    ]


def _dispatched_hook_names(dispatch) -> set:
    names = set()
    for path in AGENT.rglob("*.py"):
        parts = set(path.parts)
        if parts & {"venv", "site-packages", "tests", ".hermes-runtime"}:
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        names.update(dispatch.findall(source))
    return names


def _api_hooks(names) -> List[str]:
    # ``api`` as a word, not as a substring: ``api_request_error`` begins with
    # it, so an ``"_api_" in name`` test drops the very hook this check exists
    # to notice — which is what it did on the first run of this check.
    about_an_api_call = re.compile(r"(?:^|_)api(?:_|$)")
    return sorted(name for name in names if about_an_api_call.search(name))


def kame_needs_no_capability_the_host_could_deny(
    text: Optional[str] = None,
) -> Tuple[object, object]:
    """Nothing KAME does sits behind a permission the user must grant.

    Hermes gates seven host surfaces behind declared capabilities, and the
    live logs show it checking ``tools.override`` against this plugin and
    denying it. That deny costs nothing: KAME registers no tools, overrides
    no provider, model, agent, profile or task, and takes no gateway action.
    It reaches the credential pool by wrapping the class, which the registry
    says outright is not what capabilities govern.

    So the plugin installs with no consent prompt and no grant — and this
    check is here for the day that stops being true. A capability naming
    credentials, the pool, or key selection would mean a gate KAME must
    either declare or be silently degraded by, and it would show up as a new
    id here rather than as an error anywhere.
    """
    if text is None:
        registry = AGENT / "hermes_cli" / "plugin_capabilities.py"
        text = registry.read_text(encoding="utf-8", errors="replace")
    ids = set(re.findall(r"[\"']([a-z_]+\.[a-z_]+)[\"']", text))
    about_our_business = re.compile(r"credential|pool|api_key|rotation|quota")
    return sorted(i for i in ids if about_our_business.search(i)), []


# --- 1.9.0.6 (decisions/0037 C6, C8): the host facts "KAME never makes Hermes end a reply" rests on -------------------


def _source_has(relative: str, pattern: str, *, flags: int = re.S) -> bool:
    try:
        return re.search(pattern, "\n".join(read(relative)), flags) is not None
    except OSError:
        return False


def hermes_counts_restarts_since_the_last_response(_=None):
    """A fallback activation is a restart; past api_max_retries the turn ends; a response zeroes the count."""
    return all([
        _source_has("agent/turn_iteration_prep.py",
                    r"if _retry\.restart_with_rebuilt_messages:\s+restart_count \+= 1\s+if restart_count > max_retries"),
        _source_has("agent/turn_iteration_prep.py", r"^\s+restart_count = 0\s*$", flags=re.M),
        _source_has("agent/conversation_loop.py",
                    r"def _arm_fallback_restart\(.*?_retry\.restart_with_rebuilt_messages = True"),
    ]), True


def hermes_api_max_retries_defaults_to_three(_=None):
    """The default KAME's switch budget is sized for (core/fallback_chain.HOST_SWITCH_LIMIT_DEFAULT)."""
    return all([
        _source_has("agent/agent_init.py", r'_agent_section\.get\("api_max_retries", 3\)'),
        _source_has("hermes_cli/config_defaults.py", r'"api_max_retries": 3'),
    ]), True


def a_delegated_child_never_writes_the_process_environment(_=None):
    """So every subagent has its own task-local id (and its own switch budget)."""
    return _source_has(
        "gateway/session_context.py",
        r"def set_current_session_id\(.*?_SESSION_ID\.set\(session_id\).*?is_delegated_child_context\(\).*?"
        r"return.*?os\.environ\[\"HERMES_SESSION_ID\"\] = session_id"), True


def pre_llm_call_is_a_valid_hook_with_a_session_id(_=None):
    """The turn-start reset: the hook exists and is fired with ``session_id``."""
    return all([
        _source_has("hermes_cli/plugins.py", r"VALID_HOOKS.*?\"pre_llm_call\""),
        _source_has("agent/turn_context.py", r'"pre_llm_call",\s+session_id=agent\.session_id'),
    ]), True


def post_tool_call_names_the_tool(_=None):
    """1.9.1.6: the hook ``self_view.tool_used`` reads: the tool's name, and the ids it falls back to."""
    return all([
        _source_has("hermes_cli/plugins.py", r"VALID_HOOKS.*?\"post_tool_call\""),
        any(_source_has(where, r'"post_tool_call", tool_name=function_name') for where in
            ("tools/calls.py", "model_tools.py")),      # Hermes moved it between two builds of 2026-12-22
    ]), True


def the_stream_stale_timeout_is_180_seconds_and_kames_keepalive_is_far_inside_it(_=None):
    """KEEPALIVE_S must stay well under the host's silence watchdog."""
    found = _source_has("agent/chat_completion_helpers.py", r'env_float\("HERMES_STREAM_STALE_TIMEOUT", (?:get_provider_default_stale_timeout\(provider\) or )?180\.0\)')
    try:
        text = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "core" / "walk.py").read_text(
            encoding="utf-8")
        keepalive = float(re.search(r"^KEEPALIVE_S = ([0-9.]+)", text, re.M).group(1))      # 1.9.0.7: the walk's
    except Exception:
        return "KEEPALIVE_S unreadable", True
    return bool(found and keepalive * 4 <= 180.0), True


def a_subagent_has_no_time_cap_and_a_live_call_keeps_it_alive(_=None):
    """decisions/0037 C8: no child timeout by default; the heartbeat stale cycles KAME's keep-alive relies on."""
    return all([
        _source_has("tools/delegate_tool_config.py", r"DEFAULT_CHILD_TIMEOUT: Optional\[float\] = None"),
        _source_has("tools/delegate_tool_child_run.py", r"_HEARTBEAT_STALE_CYCLES_IDLE = 15"),
        _source_has("tools/delegate_tool_child_run.py", r"_HEARTBEAT_STALE_CYCLES_IN_TOOL = 40"),
    ]), True


def a_cron_job_is_killed_at_600_seconds_by_default(_=None):
    """KAME's own 300 s cron wait (settings.CRON_TOTAL_WAIT_DEFAULT_S) must stay under it."""
    ok = _source_has("cron/scheduler.py", r"def _cron_inactivity_seconds\(\).*?return 600\.0")
    try:
        text = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "settings.py").read_text(
            encoding="utf-8")
        bound = float(re.search(r"^CRON_TOTAL_WAIT_DEFAULT_S\s*=\s*([0-9.]+)", text, re.M).group(1))
    except Exception:
        return "CRON_TOTAL_WAIT_DEFAULT_S unreadable", True
    return bool(ok and bound < 600.0), True


def the_plugin_registers_the_four_it_should(
    text: Optional[str] = None,
) -> Tuple[object, object]:
    """And the manifest still claims exactly those, no more and no less."""
    if text is None:
        manifest = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "plugin.yaml"
        text = manifest.read_text(encoding="utf-8")
    block = text.split("provides_hooks:", 1)[-1].split("\nconfig_schema:", 1)[0]
    return sorted(re.findall(r"^\s*-\s*([a-z_]+)\s*$", block, re.M)), [
        # 1.8.1.9: three. ``pre_api_request`` only announced the call in
        # flight to the pool binding and is gone with it (the client knows its
        # own call). ``on_session_reset`` is back with the spinner line it
        # resets (``transport._Spinner``, drawn through notify_turn_status).
        # 1.9.1.8 (block A): what a request on another account said, for the events and the last replies (``chats.py``).
        "api_request_error",
        "on_session_reset",
        "post_api_request",
        # 1.9.1.6: the name of the tool a step used, for "which model did what" (``self_view.tool_used``).
        "post_tool_call",
        # 1.9.1.8 (block A): the model each chat is on, before its request leaves (``chats.py``).
        "pre_api_request",
        # 1.9.0.6 (decisions/0037 C2): a turn start resets the count of Hermes' model switches.
        "pre_llm_call",
        # 1.9.0.7 (H12 V1): the language of Hermes' own transcription.
        "pre_transcription",
        "transform_api_error_classification",
    ]


# --- 1.9.0.7 (H14): the facts the walk inside KAME's own call rests on -------------------------------------------

def the_inline_call_returns_a_response_completed_after_the_stale_timer(_=None):
    """H6: a non-streaming call whose stale timer already fired still returns the response that completed."""
    return all([
        _source_has("agent/chat_completion_helpers.py",
                    r"If a timer already won, the request still completed: return it.*?request\.mark_done\(\)"
                    r".*?_reset_stale_streak\(agent\).*?return response"),
    ]), True


def the_inline_path_pins_the_read_timeout_to_the_stale_budget(_=None):
    """H6: Hermes sets ``timeout`` read = its stale budget on an inline call (KAME reads it as the host's budget)."""
    return all([
        _source_has("agent/chat_completion_helpers.py",
                    r"hard_timeout = _inline_nonstream_hard_timeout\(stale_timeout\)\s+"
                    r"if hard_timeout is not None and \"timeout\" not in api_kwargs:\s+"
                    r"api_kwargs = \{\*\*api_kwargs, \"timeout\": hard_timeout\}"),
        _source_has("agent/chat_completion_helpers.py",
                    r"def _inline_nonstream_hard_timeout\(stale_timeout: float\).*?read == stale budget"),
    ]), True


def the_session_reader_is_public(_=None):
    """H8b: ``gateway.session_context.get_session_env`` (plugin_api.json), the reader KAME uses for the chat's id."""
    return all([
        _source_has("gateway/session_context.py", r"def get_session_env\(name: str, default: str = \"\"\) -> str:"),
        _source_has("hermes_cli/data/plugin_api.json", r"gateway\.session_context:get_session_env"),
    ]), True


def the_cron_identity_is_public_and_task_local(_=None):
    """H8b: ``cron.execution_identity.current_cron_execution()`` (plugin_api.json), a ContextVar."""
    return all([
        _source_has("cron/execution_identity.py", r"def current_cron_execution\(\)"),
        _source_has("cron/execution_identity.py", r"ContextVar\("),
        _source_has("hermes_cli/data/plugin_api.json", r"\"cron\.execution_identity\""),
    ]), True


def pre_transcription_is_valid_and_its_language_applies(_=None):
    """H12 V1: the hook exists, and a returned ``language`` overrides Hermes' own resolution."""
    return all([
        _source_has("hermes_cli/plugins.py", r"\"pre_transcription\""),
        _source_has("tools/transcription_command.py", r"_PRE_TRANSCRIPTION_MUTABLE_FIELDS = \(\"prompt\", \"language\""),
        _source_has("tools/transcription_command.py", r"return overrides\.get\(\"model\", model\), "
                                                     r"overrides\.get\(\"language\"\) or None, prompt"),
    ]), True


def the_provider_profile_seams_are_public(_=None):
    """H3/H4: get_provider_profile, the profile's keyword-only request builders, resolve_reasoning_config and
    ChatCompletionsTransport.build_kwargs, the public seams the walk reshapes a request through."""
    return all([
        _source_has("providers/__init__.py", r"def get_provider_profile\(name: str\)"),
        _source_has("providers/base.py", r"def build_extra_body\(\s+self, \*, session_id"),
        _source_has("providers/base.py", r"def build_api_kwargs_extras\(\s+self,\s+\*,\s+reasoning_config"),
        _source_has("providers/base.py", r"def get_model_context_length\(self, model: str\)"),
        _source_has("hermes_constants.py", r"def resolve_reasoning_config\(cfg: dict \| None, model: str = \"\"\)"),
        _source_has("agent/transports/chat_completions.py", r"def build_kwargs\("),
    ]), True


def a_chunk_resets_the_stream_stale_timer(_=None):
    """H5: every real chunk (a keep-alive included) stamps the stream's liveness, so KAME's keep-alives hold it."""
    return all([
        _source_has("agent/chat_completion_helpers.py",
                    r"def _count_chunk\(self, diag, chunk\) -> None:.*?self\.last_chunk_time\[\"t\"\] = time\.time\(\)"),
    ]), True


def fallback_activates_only_on_the_error_path(_=None):
    """H7: Hermes switches to the next entry only from its error, empty, invalid, truncated and recovery paths."""
    allowed = {"turn_api_call.py", "turn_api_error.py", "turn_empty_response.py", "turn_recovery.py",
               "turn_response_check.py", "turn_truncation.py"}     # errors, empty, invalid, cut answers
    found = set()
    for path in sorted((AGENT / "agent").glob("*.py")):
        try:
            if "agent._try_activate_fallback(" in path.read_text(encoding="utf-8", errors="replace"):
                found.add(path.name)
        except OSError:
            continue
    return bool(found) and found <= allowed and _source_has(
        "agent/chat_completion_helpers.py", r"def try_activate_fallback\(agent"), True


def _joined(text) -> str:
    return "\n".join(text) if isinstance(text, list) else (text or "")


def the_giveup_counter_is_per_session_not_per_key(
    text: Optional[str] = None,
) -> Tuple[object, object]:
    """v1.0.9's load-bearing fact: the host can refuse before the network.

    ``_check_stale_giveup`` raises once ``_consecutive_stale_streams`` reaches
    ``HERMES_STREAM_STALE_GIVEUP`` (5), and it raises *before* any request goes
    out. The counter lives on the agent, so it is per session and not per key,
    which means rotating into it spends the whole pool in milliseconds without
    a packet leaving the machine, and spends it again on the next turn.

    KAME does two things about it and both need this to stay true: it clears
    the counter on every rotation, which is what the host itself does on a
    provider swap, and it treats the breaker's own message as terminal if it
    fires anyway. If the counter ever becomes per key, the clearing becomes
    wrong -- it would be erasing a fact about a key rather than about a turn.
    """
    if text is None:
        text = read("agent/chat_completion_helpers.py")
    joined = _joined(text)
    return (
        "_consecutive_stale_streams" in joined
        and "HERMES_STREAM_STALE_GIVEUP" in joined
        and "agent._consecutive_stale_streams = 0" in joined
    ), True


def the_stream_retry_is_a_reconnect_not_a_second_go_at_a_spent_key(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("stream_retry")


def kame_never_writes_the_hosts_stream_variables(_=None):
    """The other half of the probe above, aimed at KAME rather than the host.

    A comment saying "we do not touch this" is not a check. This one reads the
    shipped plugin and fails if an assignment to one of the host's stream
    variables has come back.

    1.8.1.1 removes the old exception entirely. ``_SilenceTimeout`` now carries
    a ContextVar and KAME wraps the host's per-call ``env_float`` reader, so two
    simultaneous requests can have different silence budgets without either
    one changing process-global environment state. The explicit host variable
    still wins. This probe checks both halves of that contract.
    """
    plugin_dir = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
    names = (
        "HERMES_STREAM_RETRIES",
        "HERMES_STREAM_READ_TIMEOUT",
        "HERMES_STREAM_STALE_TIMEOUT",
        "HERMES_STREAM_STALE_GIVEUP",
    )
    for source in plugin_dir.rglob("*.py"):
        body = source.read_text(encoding="utf-8", errors="replace")
        for name in names:
            for hit in re.finditer(re.escape(name), body):
                line = body[body.rfind("\n", 0, hit.start()) + 1 : body.find("\n", hit.end())]
                if "os.environ[" in line or "setdefault" in line or "putenv" in line:
                    return f"{source.name}: {line.strip()}", True

    # 1.8.1.9: the silence budget is a per-request ``timeout`` on KAME's own
    # client (``transport.attempt_read_timeout``) -- nothing in the process
    # environment is touched, and an explicit host variable still wins.
    transport = plugin_dir / "transport.py"
    if not transport.is_file():
        return "transport.py not found", True
    body = transport.read_text(encoding="utf-8", errors="replace")
    required = (
        "def attempt_read_timeout(",
        'os.environ.get("HERMES_STREAM_READ_TIMEOUT") is not None',
        "_looks_local(base_url)",
    )
    for marker in required:
        if marker not in body:
            return f"per-request stream timeout contract moved ({marker})", True
    return True, True


def a_mid_stream_drop_is_returned_and_not_raised(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("partial_stream")


def a_tool_argument_drop_is_still_tagged_apart(text=None):
    """The one cut KAME hands back rather than continuing.

    A drop that happened while a tool call's arguments were still being
    written carries ``_dropped_tool_names``. Half-written JSON arguments are
    not something a second model call can be asked to finish, so
    ``dispatch_binding._partial_text`` returns ``None`` for it and the stub
    goes back to Hermes exactly as before. If the host stopped tagging it,
    KAME would start stitching answers it must not stitch.
    """
    body = read("agent/chat_completion_helpers.py") if text is None else text
    if isinstance(body, list):
        body = "\n".join(body)
    if not body:
        return "chat_completion_helpers.py not found", True
    if "_dropped_tool_names" not in body:
        return "the tool-argument drop is no longer tagged apart", True
    return True, True


def the_stream_read_timeout_is_read_inside_the_call(text=None):
    """Why ``stream_silence_timeout_seconds`` can be scoped to one attempt.

    ``env_float("HERMES_STREAM_READ_TIMEOUT", 120.0)`` is evaluated inside the
    call rather than at import, so KAME can wrap that reader and supply a
    ContextVar value for exactly one logical attempt. Read at import time, the
    scoped override would be a no-op that looked like a feature.
    """
    body = read("agent/chat_completion_helpers.py") if text is None else text
    if isinstance(body, list):
        body = "\n".join(body)
    if not body:
        return "chat_completion_helpers.py not found", True
    if 'env_float("HERMES_STREAM_READ_TIMEOUT"' not in body:
        return "the read timeout is no longer taken from the environment per call", True
    return True, True


def the_stream_worker_inherits_the_callers_context(text=None):
    """Why the 1.8.1.2 ContextVar timeout reaches the request at all.

    KAME sets ``stream_silence_timeout_seconds`` in a ContextVar around one
    attempt. The host runs the streaming request on a worker thread, and a new
    ``threading.Thread`` starts with an EMPTY context unless its target is
    wrapped. Hermes wraps every worker target in ``_context_thread_target``
    (``contextvars.copy_context().run``). If a release starts that thread
    without the wrapper, the scoped timeout silently stops existing.
    """
    body = read("agent/chat_completion_helpers.py") if text is None else text
    if isinstance(body, list):
        body = "\n".join(body)
    if not body:
        return "chat_completion_helpers.py not found", True
    if "def _context_thread_target" not in body:
        return "the host no longer defines _context_thread_target", True
    if "copy_context" not in body:
        return "_context_thread_target no longer copies the caller's context", True
    if body.count("target=_context_thread_target(") < 1:
        return "no worker thread is started through _context_thread_target", True
    return True, True

def the_agent_still_funnels_visible_text_through_one_method(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("visible_delivery")


def the_bridge_can_still_write_a_file(_=None):
    """How a switch in the panel reaches the plugin that has to act on it.

    A runtime Desktop plugin has no HTTP surface of its own, so the settings
    page writes ``control.json`` next to the snapshot and the Python half picks
    it up on its heartbeat. That rests on one bridge method,
    ``writeTextFile`` -- and on it refusing to create directories, which is why
    the request goes in the directory ``state.py`` already makes.
    """
    preload = AGENT / "apps/desktop/electron/preload.ts"
    if not preload.is_file():
        return "preload.ts not found", True
    body = preload.read_text(encoding="utf-8", errors="replace")
    if "writeTextFile" not in body:
        return "the desktop bridge no longer exposes writeTextFile", True
    return True, True


def the_desktop_shows_only_a_wait_notice_that_opens_the_right_way(_=None):
    """Desktop still has the slot KAME's status line is drawn in.

    Until 1.8.1.8 the line went through Hermes' spinner (``thinking.delta``)
    and had to pass ``providerWaitText``'s gate. 1.8.1.9 has no agent to write
    to -- the carousel runs inside the model client -- so the same words are a
    Desktop contribution in ``composer.top``: the SDK must still export the
    area, the composer must still render it, and the panel must still register
    there (read through a namespace import, so an older Desktop still loads).

    1.9.0.6: since 1.9.0.5 (C5) the live line is the status-bar chip, not a composer line (Desktop dropped
    ``composer.top``). The fact is now: the SDK still exports ``STATUSBAR_AREAS`` with ``right``, the status bar
    still renders plugin contributions there, and the panel registers its chip in it.
    """
    sdk = AGENT / "apps/desktop/src/sdk/index.ts"
    areas = AGENT / "apps/desktop/src/sdk/areas.ts"
    panes = AGENT / "apps/desktop/src/app/contrib/panes.tsx"
    for path in (sdk, areas, panes):
        if not path.is_file():
            return f"{path.name} not found", True
    if "from './areas'" not in sdk.read_text(encoding="utf-8", errors="replace"):
        return "the SDK no longer re-exports its areas", True
    if "right: 'statusBar.right'" not in areas.read_text(encoding="utf-8", errors="replace"):
        return "statusBar.right is no longer an area", True
    if "statusBar.right" not in panes.read_text(encoding="utf-8", errors="replace"):
        return "the status bar no longer renders plugin contributions", True
    panel = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "desktop" / "plugin.js"
    text = panel.read_text(encoding="utf-8", errors="replace")
    if "STATUSBAR_AREAS" not in text or "area: STATUSBAR_AREAS.right" not in text:
        return "the panel no longer registers its status-bar chip", True
    return True, True

def a_cut_answer_still_appends_a_row_the_client_never_sees(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("continuation_row")


def every_attempt_still_carries_its_own_timeout(
    text: Optional[str] = None,
) -> Tuple[object, object]:
    """v1.0.1's load-bearing fact: a hung socket errors instead of hanging.

    Agent Zero's ADR 0002 removed every artificial timeout and accepted one
    consequence it could not close: *"if a connection genuinely hangs (TCP-level
    stall, never errors, never completes), KAME will wait indefinitely."*

    1.0.1 removes the ceiling here too, and it is only safe to because Hermes
    puts a timeout on each attempt itself — ``_resolved_api_call_timeout()``,
    1800 s by default, passed as ``timeout=`` on the chat-completions call. A
    stalled socket therefore surfaces as an error the carousel rotates on.

    If this ever stops being passed, the unbounded wait becomes the unbounded
    hang the ADR warned about, and that has to fail loudly here rather than be
    discovered by a user whose turn never came back.
    """
    lines = read("agent/chat_completion_helpers.py") if text is None else text
    if isinstance(lines, str):
        lines = lines.splitlines()
    return bool(find(lines, r"timeout=agent\._resolved_api_call_timeout\(\)")), True


def the_agent_never_runs_on_the_event_loop(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("off_event_loop")


def the_status_channel_is_still_there_and_still_safe(_=None):
    """Legacy entrypoint; actual current-host behavior and negative control."""
    return _runtime_executed_contract("status_delivery")


def the_host_repairs_malformed_tool_arguments_itself(
    text: Optional[str] = None,
) -> Tuple[object, object]:
    """Why KAME-Hermes has no equivalent of Agent Zero's tool-argument heal.

    A0 ships ``_10_kame_heal_tool_args.py``: it runs before A0's validator and
    rescues a response call whose arguments came back null, or under a wrong
    key ("content", "answer", "response") instead of "text". On A0 that turns a
    wasted repair round-trip — a whole extra model call, on a rotated pool that
    KAME is trying to conserve — into the answer the model already wrote.

    Hermes does it itself. ``chat_completion_helpers`` tracks truncated tool
    arguments through the stream and decides what to do with them, and
    ``agent_runtime_helpers`` drops empty or malformed ``tool_calls`` arrays off
    assistant messages before they can reach anything. Porting the heal would
    put a second opinion in front of a repair the host already performs, and
    two repairers disagreeing about the same malformed payload is a worse
    failure than the one being fixed.

    If the host ever stops doing this, the port becomes worth making, and this
    is where that shows up.
    """
    lines = read("agent/chat_completion_helpers.py") if text is None else text
    if isinstance(lines, str):
        lines = lines.splitlines()
    return bool(find(lines, r"has_truncated_tool_args")), True


DESKTOP = "apps/desktop/src"


def _desktop(relative: str) -> str:
    path = AGENT / DESKTOP / relative
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def the_slash_row_still_renders_plain_text(_=None):
    """Why ``/kame`` is text and not markdown.

    A plugin command's reply arrives as a system message. Desktop matches it
    with ``SLASH_STATUS_RE`` and paints it with ``LinkifiedText ...
    pretty={false}`` inside a ``whitespace-pre-wrap`` block -- no markdown
    parser anywhere on that path, which is why v1.0.10's headings and tables
    reached the user as their own source.

    If Desktop ever starts rendering that row as markdown, this fails, and
    ``menu.py`` becomes free to use it.
    """
    body = _desktop("components/assistant-ui/thread/system-message.tsx")
    if not body:
        return "system-message.tsx not found", True
    if "SLASH_STATUS_RE" not in body:
        return "the slash reply is no longer matched by SLASH_STATUS_RE", True
    # The multiline branch is the one a panel lands in.
    if not re.search(r"whitespace-pre-wrap[^>]*pretty=\{false\}", body):
        return "the slash reply is no longer rendered with pretty={false}", True
    return True, True


def the_desktop_still_loads_a_standalone_runtime_plugin(_=None):
    """Why the chip installs to ``desktop-plugins/`` and not into the package.

    Both roots go through the same loader, but the unified one -- the desktop
    half of an agent-plugin package -- is loaded with ``defaultEnabled: false``
    to match the Python half's installed-but-inert posture. A status chip that
    only appears after someone finds a toggle is not a status chip, so KAME's
    Desktop half goes to the standalone door, which keeps its default-on
    trust.

    Two facts, both required: the standalone root is still scanned as
    ``<root>/plugin.js``, and the unified root still caps the default. If the
    second one ever changes, the install could move into the package and be
    one directory instead of two.
    """
    body = _desktop("contrib/runtime-loader.ts")
    if not body:
        return "runtime-loader.ts not found", True
    if "desktopPluginsRoot" not in body or "/plugin.js" not in body:
        return "the standalone desktop-plugins door is gone", True
    if not re.search(r"defaultEnabled:\s*false", body):
        return "the unified root no longer caps defaultEnabled", True
    return True, True


def the_sdk_still_exports_what_the_chip_imports(_=None):
    """Every name KAME's Desktop half imports, checked against the SDK.

    A runtime plugin may import ``@hermes/plugin-sdk`` and ``react`` and
    nothing else; the loader rejects anything else outright, and a name the
    SDK stopped exporting fails at import time with the plugin already half
    registered. Reading both sides here turns that into a check that runs
    before the deploy rather than a toast after it.
    """
    plugin = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation/desktop/plugin.js"
    if not plugin.is_file():
        return "desktop/plugin.js is missing", True
    source = plugin.read_text(encoding="utf-8")

    specifiers = set(re.findall(r"""from\s+['"]([^'"]+)['"]""", source))
    allowed = {"@hermes/plugin-sdk", "react", "react/jsx-runtime", "react/jsx-dev-runtime"}
    if not specifiers <= allowed:
        return f"imports the loader will refuse: {sorted(specifiers - allowed)}", True

    block = re.search(r"""import\s*\{([^}]*)\}\s*from\s*['"]@hermes/plugin-sdk['"]""", source)
    if not block:
        return "the plugin no longer imports the SDK", True
    wanted = {name.strip() for name in block.group(1).split(",") if name.strip()}

    sdk = _desktop("sdk/index.ts")
    if not sdk:
        return "sdk/index.ts not found", True
    # Hermes 0.23.0 moved area constants to sdk/areas.ts behind ``export *``.
    for barrel in re.findall(r"""export\s+\*\s+from\s+['"]\./([\w./-]+)['"]""", sdk):
        sdk += "\n" + (_desktop(f"sdk/{barrel}.ts") or "")
    exported = set(re.findall(r"\b([A-Za-z_$][\w$]*)\b", sdk))
    missing = sorted(name for name in wanted if name not in exported)
    if missing:
        return f"the SDK no longer exports: {missing}", True
    return True, True


def the_gemini_adapter_still_merges_parallel_tool_calls(_=None):
    """The bug the repair in ``gemini_slots.py`` exists to undo.

    ``translate_stream_event`` keys a tool-call slot on part index, name and
    thought signature. Two parallel calls to the same tool arrive as the same
    part index, under the same name, with no signature -- so they share a slot
    and their two complete JSON argument objects are concatenated into one
    string that parses as neither. Hermes cannot repair it, substitutes ``{}``,
    reads the empty call as truncated, retries four times and reports
    "Response truncated due to output length limit" on a turn nowhere near a
    length limit.

    ``gemini_slots`` re-checks all of this at runtime before it patches
    anything -- it reproduces the merge on a synthetic stream and proves its
    repair separates it. This static probe is the earlier warning: if the host
    fixes its own bug, the patch should be removed, and this is where that
    shows up.
    """
    path = AGENT / resolved("agent/gemini_native_adapter.py")
    if not path.is_file():
        return missing_source("agent/gemini_native_adapter.py"), True
    body = path.read_text(encoding="utf-8", errors="replace")
    if "def translate_stream_event" not in body:
        return "translate_stream_event is gone -- the patch no longer applies", True
    for marker in ("tool_call_indices", "last_arguments"):
        if marker not in body:
            return f"the merge no longer looks the way KAME patched it ({marker} missing)", True
    return True, True


def the_installer_still_stops_at_manifest_version_one(_=None):
    """Keep KAME's manifest generation aligned with the host installer.

    Older Hermes had a private installer cap of 1 while the loader understood
    2, so KAME deliberately declared v1. Current Hermes fixed that drift: the
    installer imports ``SUPPORTED_MANIFEST_VERSION`` from ``plugins_manifest``.
    This probe verifies that shared gate still exists and that KAME does not
    declare anything newer than the host accepts. KAME intentionally remains
    on v1 while it uses no v2-only syntax, preserving older installer support.
    The old private constant was named ``_SUPPORTED_MANIFEST_VERSION``; keeping
    that historical marker here also makes the invariant suite prove the old
    split-gate regression is still represented.
    """
    body = (AGENT / "hermes_cli/plugins_cmd.py").read_text(encoding="utf-8", errors="replace")
    # Two installer shapes are both real, released Hermes: the tagged 0.21.3
    # (v2026.9.14) still carries the private ``_SUPPORTED_MANIFEST_VERSION = 1``,
    # and 0.21.4+ imports the loader's shared constant. What the invariant
    # needs is not which shape the host has but that KAME's declaration fits
    # under whichever cap this installer enforces -- so each shape yields its
    # cap, and only a missing cap or a declaration above it fails.
    private = re.search(r"^_SUPPORTED_MANIFEST_VERSION\s*=\s*(\d+)", body, re.MULTILINE)
    # Hermes after 0.21.5 moved the installer's check into
    # ``pm/plugin_declarations.py::manifest_version_error``, which imports the
    # same shared constant -- a third shape of the one gate.
    declarations = AGENT / "pm/plugin_declarations.py"
    delegated = declarations.is_file() and (
        "from hermes_cli.plugins_manifest import SUPPORTED_MANIFEST_VERSION"
        in declarations.read_text(encoding="utf-8", errors="replace")
    )
    if delegated or "from hermes_cli.plugins_manifest import SUPPORTED_MANIFEST_VERSION" in body:
        manifest_body = (AGENT / "hermes_cli/plugins_manifest.py").read_text(
            encoding="utf-8", errors="replace"
        )
        match = re.search(r"^SUPPORTED_MANIFEST_VERSION\s*=\s*(\d+)", manifest_body, re.MULTILINE)
        if not match:
            return "the shared manifest-version constant moved", True
        supported = int(match.group(1))
    elif private:
        supported = int(private.group(1))
    else:
        return "the installer no longer shares the loader's manifest-version gate", True

    manifest = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation/plugin.yaml"
    declared = re.search(
        r"^manifest_version:\s*(\d+)", manifest.read_text(encoding="utf-8"), re.MULTILINE
    )
    if not declared:
        return "plugin.yaml no longer declares manifest_version", True
    if int(declared.group(1)) > supported:
        return (
            f"plugin.yaml declares manifest_version {declared.group(1)} and the "
            f"installer refuses anything above {supported}"
        ), True
    return True, True


def gemini_still_reads_an_assistant_turn_as_a_model_turn(_=None):
    """Exercise assistant-to-model conversion through the actual contents builder."""
    return _gemini_executed_contract("assistant_mapping")


def a_refusal_still_arrives_with_the_provider_words_in_it(_=None):
    """Exercise provider text and numeric status through the actual error factory."""
    return _gemini_executed_contract("refusal_fields")


def the_host_still_appends_its_own_guidance_to_a_429(_=None):
    """Exercise host guidance addition and KAME evidence separation."""
    return _gemini_executed_contract("guidance_separation")


def the_provider_error_still_carries_its_evidence(_=None):
    """The five fields ``core.evidence`` harvests off a failed call.

    Until 1.4.0 the binding read ``getattr(exc, "message", "")`` -- an
    attribute this class does not define -- and nothing else. The cascade in
    ``quota`` therefore had nothing to size from: ``reset_at`` was set on 0 of
    276 recorded blocks and 67 % of cooldowns were guesses. Every one of these
    fields was on the exception the whole time.

    If any of them is renamed, the harvest silently gets quieter rather than
    failing, which is the failure mode this whole release exists to end.
    """
    path = AGENT / resolved("agent/gemini_native_adapter.py")
    if not path.is_file():
        return missing_source("agent/gemini_native_adapter.py"), True
    body = path.read_text(encoding="utf-8", errors="replace")
    missing = [
        name
        for name in ("self.code", "self.status_code", "self.response",
                     "self.retry_after", "self.details")
        if name not in body
    ]
    if missing:
        return "the error no longer carries " + ", ".join(missing), True
    return True, True


def the_host_still_discards_retry_info(_=None):
    """Why ``evidence.retry_info_seconds`` reads the raw body.

    The adapter walks ``error.details`` and harvests **only**
    ``google.rpc.ErrorInfo``. ``google.rpc.RetryInfo`` -- the one member
    carrying ``retryDelay`` -- is dropped, and ``retry_after`` is populated
    only from a ``Retry-After`` header that Gemini does not send. That single
    omission is why ``reset_at`` was null on all 276 recorded blocks.

    The day the host harvests RetryInfo itself, reading the raw body becomes
    redundant rather than wrong -- so this check exists to say so, not to
    guard against breakage.
    """
    path = AGENT / resolved("agent/gemini_native_adapter.py")
    if not path.is_file():
        return missing_source("agent/gemini_native_adapter.py"), True
    body = path.read_text(encoding="utf-8", errors="replace")
    if "google.rpc.ErrorInfo" not in body:
        return "the details walk has changed shape entirely", True
    if "google.rpc.RetryInfo" in body:
        return "the host now reads RetryInfo itself -- evidence.retry_info_seconds may be redundant", True
    return True, True


def the_two_functions_the_carousel_wraps_still_exist(_=None):
    """The carousel rides unsupported surface. This makes that loud.

    ``dispatch_binding`` installs itself with ``setattr`` on
    ``agent.chat_completion_helpers``, over ``interruptible_streaming_api_call``
    and ``interruptible_api_call``. Nothing in Hermes' plugin API offers an
    alternative, and that was checked rather than assumed in 1.5.0: of the 33
    hooks in ``hermes_cli/plugins.py``'s ``VALID_HOOKS``, ``pre_llm_call``
    returns context injection only, the ``on_stream_*`` family is documented as
    observers that "cannot transform the stream", and ``ctx.llm`` is a facade
    for a plugin's *own* out-of-band calls. None of them can swap the
    credential and re-drive the request, which is the whole of what a carousel
    does. So the patch is necessary.

    What is not necessary is finding out it broke by noticing that rotation
    stopped. A rename upstream would leave KAME registered, reporting itself
    active, and choosing no keys at all -- the exact shape of the nine days
    that produced ``integrity.py``. This check turns that into a named failure
    the moment the host moves.
    """
    path = AGENT / "agent/chat_completion_helpers.py"
    if not path.is_file():
        return "chat_completion_helpers.py not found", False
    body = path.read_text(encoding="utf-8", errors="replace")
    missing = [
        name
        for name in ("interruptible_streaming_api_call", "interruptible_api_call")
        if f"def {name}" not in body
    ]
    if missing:
        return (
            "the carousel patches "
            + ", ".join(missing)
            + " and the host no longer defines it -- rotation is off until this is re-pointed",
            False,
        )
    return True, True


def the_error_hook_still_hands_over_type_and_code(_=None):
    """Why 1.5.0 stopped discarding two of the hook's arguments.

    ``error_classifier.py`` computes ``error_type`` as literally
    ``type(error).__name__`` and ``error_code`` through ``_extract_error_code``,
    then passes both to ``transform_api_error_classification``. KAME reads them
    now: the class name is the only evidence a transport failure carries, and
    the host's code extractor walks the exception's cause chain deeper than
    this plugin's own path list.

    If the host stops sending them, KAME does not break -- both default to
    empty and every other source still runs -- but it quietly loses the one
    signal that survives a payload with no status and no body, which is worth
    being told about.
    """
    path = AGENT / "agent/error_classifier.py"
    if not path.is_file():
        return "error_classifier.py not found", True
    body = path.read_text(encoding="utf-8", errors="replace")
    if "type(error).__name__" not in body:
        return "error_type is no longer the exception's class name", True
    if "_extract_error_code" not in body:
        return "the host no longer derives error_code", True
    return True, True


def every_safety_phrase_of_the_host_is_known(_=None):
    """Why a filtered prompt stops at one attempt (1.8.4.0, E7).

    KAME reads a 403 as auth first, so a safety refusal it does not recognise walks every key,
    and the host's own check never gets to run. The host keeps the list of provider wordings;
    KAME keeps a copy, because this hook has to decide before the host does. A phrase the host
    adds and KAME lacks is a prompt that burns the pool again.
    """
    import ast

    path = AGENT / "agent/error_classifier.py"
    if not path.is_file():
        return "error_classifier.py not found", True
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    theirs = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", "") == "_CONTENT_POLICY_BLOCKED_PATTERNS" for t in node.targets):
            theirs = ast.literal_eval(node.value)
    if theirs is None:
        return "the host's list of safety phrases moved", True
    ours_path = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation/core/carousel.py"
    ours = None
    for node in ast.parse(ours_path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", "") == "REQUEST_CONTENT_BLOCK_INDICATORS" for t in node.targets):
            ours = ast.literal_eval(node.value)
    missing = sorted(set(theirs) - set(ours or ()))
    if missing:
        return f"KAME does not know these safety phrases: {missing}", True
    return True, True


def the_error_factory_is_still_one_function(_=None):
    """Exercise both real client entrypoints with an unread simulated HTTP error body."""
    return _gemini_executed_contract("factory_paths")


# 1.8.1.9. The facts the provider route rests on.
def _text_of(text):
    return "\n".join(text) if isinstance(text, list) else (text or "")


def hermes_asks_the_profile_for_the_main_client_first(text=None):
    """The main client: a provider profile's ``create_client`` is asked first."""
    joined = _text_of(text)
    seam = joined.find("provider_client = _provider_supplied_client(agent, client_kwargs)")
    gemini = joined.find("if agent.provider in _GEMINI_NATIVE_PROVIDER_NAMES:")
    asks = "return profile.create_client(**client_kwargs)" in joined
    # 1.9.0.7 (P1 follow-up): Hermes v0.23.5 removed the Gemini branch this fact used as its anchor
    # (PR #160201). What KAME rests on is unchanged: the profile's client is returned before the
    # built-in ladder. So the Gemini branch, when it still exists, must come after the seam, and the
    # seam must return the profile's client at once.
    # 1.9.1.6: Hermes 1.1.0 hands the same client back through `install_llm_response_hook` (it adds a header listener to
    # the client's own httpx client when it has one, and returns the client itself).
    after = joined[seam:seam + 600] if seam != -1 else ""
    returns = "return provider_client" in after or "return install_llm_response_hook(provider_client)" in after
    return bool(asks and seam != -1 and returns and (gemini == -1 or seam < gemini)), True


def hermes_asks_the_profile_for_the_aux_client_unwrapped(text=None):
    """The auxiliary client: the profile is asked first and its client is used as-is.

    The second half is why KAME steps aside wherever another wire is possible
    (``facade._other_wire``): a profile's client skips ``_wrap_transport``.
    """
    joined = _text_of(text)
    first = joined.find("profile_client = _api_key_profile_supplied_client(provider, api_key=api_key, base_url=base_url)")
    gemini = joined.find('if provider == "gemini":', first if first != -1 else 0)
    used_as_is = "return _route_client(req, profile_client, final_model)" in joined
    # 1.9.0.7: v0.23.5 has no Gemini branch here any more (see the main-client fact); the profile is
    # still asked before the OpenAI ladder that follows it.
    ladder = joined.find("_create_openai_client(", first if first != -1 else 0)
    return bool(first != -1 and used_as_is and ladder > first and (gemini == -1 or first < gemini)), True


def a_home_provider_plugin_replaces_the_bundled_one(text=None):
    """A ``$HERMES_HOME`` provider plugin re-registering a bundled name wins in that home."""
    joined = _text_of(text)
    return bool("layer.registry[profile.name] = profile" in joined
                and "kind: model-provider" in joined), True


def a_home_plugin_after_google_replaces_its_profile_publicly(text=None):
    """1.9.1.4 (hermes-kame-provider): a flat ``kind: model-provider`` plugin of the home is imported in Hermes'
    scan after ``google`` (sorted by name), ``register_provider`` called from it lands in that home's layer (its
    public docstring says so), and the public ``bound_profile_resolver`` / ``refresh_bound_home`` /
    ``list_providers`` the companion and the main plugin use still exist."""
    joined = _text_of(text)
    return bool("A registration made while a\n    ``$HERMES_HOME`` plugin is being imported lands in that home's layer." in joined
                and "def bound_profile_resolver():" in joined
                and "def refresh_bound_home() -> None:" in joined
                and "def list_providers(" in joined
                and "for child in sorted(installed_dir.iterdir()):" in joined
                and "if _declares_model_provider_kind(child):" in joined
                and "return layer.registry.get(canonical) or _REGISTRY.get(canonical)" in joined), True


def a_plugin_carries_its_own_provider_package(text=None):
    """1.9.1.6: Hermes 1.1.0 loads the packages a plugin names in ``provides_model_providers`` in the same scan, in the
    plugin's place by name (after ``google``), while the plugin is on. A Hermes 1.0 has no such field and passes: there
    the separate companion does it."""
    joined = _text_of(text)
    if "provides_model_providers" not in joined:
        return True, True
    return bool("for companion in _companion_packages(layer, child):" in joined
                and '_scan_package(layer, companion, f"{child.name}/{companion.name}", key, live, incomplete)' in joined
                and "return [plugin_dir / name for name in manifest.provides_model_providers]" in joined), True


def the_guess_of_the_next_message_is_known_by_its_question(text=None):
    """1.9.1.6 (failure 0050): Hermes' guess of the next message carries no auxiliary marker; KAME knows it by the
    constant ``PROMPT``, sent as the last user message (``core.events.host_guess_task``). A Hermes without it passes."""
    joined = _text_of(text)
    if "ask_text_only(" not in joined:
        return True, True
    return bool("\nPROMPT = (" in joined and "answer = ask_text_only(capture, PROMPT, " in joined), True


def the_success_hook_still_carries_the_two_counts_1819(text=None):
    """``post_api_request`` still says how much text and how many tool calls came back."""
    joined = _text_of(text)
    return bool("assistant_content_chars=" in joined and "assistant_tool_call_count=" in joined), True


def a_stopped_background_job_still_moves_down_the_users_list(text=None):
    """1.8.2.9 (decisions/0032 A5): a timeout-shaped error from an aux call goes to Hermes' fallback.

    The type name "Timeout" makes ``_is_timeout_error`` true; the three critical tasks skip the
    same-provider retry; the credential rungs accept only auth, payment and rate-limit words; the
    request carries its own ``timeout`` (which KAME reads as the job's budget)."""
    joined = _text_of(text)
    tasks = '_TIMEOUT_NO_RETRY_TASKS = frozenset({"compression", "vision", "title_generation"})' in joined
    up_to_0230 = bool(
        tasks
        and '"Timeout" in type(exc).__name__ or "timed out" in str(exc).lower()' in joined
        and "return _is_auth_error(exc) or _is_payment_error(exc) or _is_rate_limit_error(exc)" in joined
        and "def _should_skip_same_provider_retry(task: Optional[str], exc: Exception) -> bool:" in joined
        and "_FALLBACK_REASONS" in joined)
    if up_to_0230:
        return True, True
    # v0.23.1 reads an auxiliary failure through the error classifier (agent/auxiliary_error_policy.py):
    # a TimeoutError is reason `timeout` with transport "timeout"; the three critical tasks skip the
    # same-provider retry on that transport; `fallback_label` sends a timeout to the next provider; a
    # timeout never rotates a credential. Measured with KAME's own KameAuxTimeout on v0.23.1 (2026-11-10).
    root = AGENT / "agent"
    try:
        policy = (root / "auxiliary_error_policy.py").read_text(encoding="utf-8")
        classifier = (root / "error_classifier.py").read_text(encoding="utf-8")
    except OSError:
        return False, True
    from_0231 = bool(
        tasks
        and "def _should_skip_same_provider_retry(task: Optional[str], failure: aux_errors.Failure) -> bool:" in joined
        and 'failure.verdict.error_context.get("transport") == "timeout"' in joined
        and 'if isinstance(c.error, TimeoutError) or "Timeout" in c.error_type or "timed out" in c.msg:' in classifier
        and 'extra["transport"] = "timeout"' in classifier
        and "if reason is _R.timeout:" in policy
        and '"request timed out"' in policy)
    return from_0231, True


def a_stop_reaches_kames_client_through_cancel(text=None):
    """A stop from a stranger thread still calls ``type(client).cancel()``, and KAME's clients answer it.

    1.9.0.2 (H1, audit F1). ``_abort_request_slot_client`` cancels an in-flight request from the
    interrupt thread: ``client.cancel()`` when the client's TYPE has one, else a socket shutdown that
    finds no sockets on KAME's client (they live in its per-key inner clients). Without ``cancel`` the
    owner's Stop left KAME rotating for minutes (2026-11-15: 282 attempts after Stop). If the host stops
    looking for ``cancel``, or KAME loses it, a Stop no longer reaches the key loop.
    """
    lines = text if text is not None else read("agent/client_lifecycle.py")
    body = "\n".join(lines)
    start = body.find("def _abort_request_slot_client")
    if start < 0:
        return "_abort_request_slot_client is gone from client_lifecycle.py", True
    end = body.find("\n    def ", start + 10)
    func = body[start:end if end > 0 else len(body)]
    if 'getattr(type(client), "cancel"' not in func or "client.cancel()" not in func:
        return "the host no longer stops a client through type(client).cancel()", True
    facade = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation/facade.py").read_text(encoding="utf-8")
    mixin = facade[facade.find("class _KameMixin"):facade.find("class _WithTimeout")]
    if "    def cancel(self) -> None:" not in mixin:
        return "KAME's client mixin has no cancel()", True
    return True, True


def the_reset_can_bind_this_profiles_secret_scope(text=None):
    """Reset pool can bind the profile's secret scope the way the host's own chores do.

    1.9.0.2 (H2b, audit F3). On a multiplexed gateway a credential read with no profile scope raises
    ``UnscopedSecretError``; the panel's Reset runs on KAME's heartbeat (a bare thread), so clearing
    Hermes' own marks failed on every press since 2026-10-19. ``control._ProfileScope`` retries inside
    ``set_secret_scope(build_profile_secret_scope(home), profile_home=...)`` / ``reset_secret_scope``.
    If the host renames any of them, Reset is back to failing on every press.
    """
    lines = text if text is not None else read("agent/secret_scope.py")
    body = "\n".join(lines)
    for needed in ("class UnscopedSecretError", "def build_profile_secret_scope(hermes_home",
                   "def set_secret_scope(secrets", "profile_home", "def reset_secret_scope(token",
                   "def get_secret(name"):          # 1.9.1.6: a list model's key (facade.profile_secret)
        if needed not in body:
            return f"agent/secret_scope.py lost {needed!r}", True
    control = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation/control.py").read_text(encoding="utf-8")
    if "class _ProfileScope" not in control or '"UnscopedSecretError"' not in control:
        return "KAME's Reset no longer retries an unscoped refusal inside the profile's scope", True
    return True, True


def a_lane_of_the_walk_is_not_held_out_as_a_provider_outage(text=None):
    """1.8.4.2 (A1): KAME's lane error is a plain failure of that lane; the host's walk quarantines nothing for it.

    The host decides what to hold out in ``fallback_candidate_unavailable_reason`` (v0.22.x,
    ``agent/auxiliary_health.py``, with a ten-minute default hold) or ``fallback_label`` (v0.23.x,
    ``agent/auxiliary_error_policy.py``). Both read the same capacity words. This check confirms the function
    still exists in the host and that a copy of its predicates (tests/fixtures/host_aux_predicates_20261015.py)
    gives "request timed out" for KAME's first stop and None for the lane error."""
    root = AGENT / "agent"
    found = False
    for name, needle in (("auxiliary_health.py", "def fallback_candidate_unavailable_reason"),
                         ("auxiliary_error_policy.py", "def fallback_label")):
        try:
            if needle in (root / name).read_text(encoding="utf-8"):
                found = True
        except OSError:
            pass
    if not found:
        return False, True
    here = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "host_aux_predicates_for_a1", here / "tests" / "fixtures" / "host_aux_predicates_20261015.py")
    replica = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replica)
    pkg = here / "hermes-kame-api-rotation" / "core" / "aux_budget.py"
    spec2 = importlib.util.spec_from_file_location("aux_budget_for_a1", pkg)
    budget = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(budget)

    class Timeout(Exception):
        pass

    first = replica.fallback_reason(Timeout(budget.stop_message("compression", "gemini-3-flash", 2, 12.0)))
    lane = replica.fallback_reason(RuntimeError(budget.lane_message("compression", "gemini-3-flash")))
    return (first, lane), ("request timed out", None)


def the_aux_request_still_carries_the_tasks_timeout(text=None):
    """1.8.2.9: the budget of a background job is the ``timeout`` Hermes puts in the request."""
    joined = _text_of(text)
    return bool("_DEFAULT_AUX_TIMEOUT" in joined and '"timeout": timeout' in joined
                and "def _effective_aux_timeout" in joined), True


#: 1.8.1.8 facts about the host surface its bindings wrapped. 1.8.1.9 wraps
#: nothing of Hermes', so these no longer bound a KAME decision; they are
#: reported, not counted. (They also fail for 1.8.1.8 itself against the
#: current host: the runtime contract runner has drifted from Hermes.)
RETIRED_1819 = {
    "an empty answer is retried on the same key": "dispatch-wrapper interplay; the client owns its own empty-answer budget",
    "primary restore selects once when needed, not every request": "pool binding removed",
    "credential swap updates the active key and client inputs": "1.8.1.8 placed keys on the agent; 1.8.1.9 never does",
    "a content refusal returns before the hook": "hook-ordering fact for the pool binding",
    "the success hook still carries what v0.3.1 reads": "replaced by a static 1.8.1.9 check of the same two fields",
    "only the exception path is classified": "pool binding removed",
    "the stream retry is a reconnect, not a second go at a spent key": "1.8.1.8 dispatch wrapper",
    "a cut answer appends a tagged continuation row (UI visibility separate)": "1.8.1.8 dispatch wrapper",
    "a mid-stream drop is returned, not raised": "1.8.1.8 read the host's stub; the client sees the provider stream itself",
    "the stream read timeout is read inside the call": "1.8.1.8 wrapped the host reader; 1.8.1.9 sets the request timeout",
    "the stream worker inherits the caller's context": "1.8.1.8 ContextVar timeout; gone",
    "the two functions the carousel wraps still exist": "1.8.1.9 wraps no host function",
    "the agent funnels visible text through one method": "1.8.1.8 delivery shim; gone",
    "a host that stopped sending the counts would be caught": "negative control of the retired runtime contract",
}


CHECKS = (
    ("agent/conversation_loop.py", "an empty answer is retried on the same key", the_empty_retry_never_asks_the_pool),
    ("agent/agent_runtime_helpers.py", "primary restore selects once when needed, not every request", the_only_outside_selection_is_per_turn),
    ("run_agent.py", "credential swap updates the active key and client inputs", the_key_only_changes_on_the_error_path),
    ("agent/conversation_loop.py", "a content refusal returns before the hook", a_content_refusal_never_reaches_the_hook),
    ("agent/conversation_loop.py", "the success hook still carries what v0.3.1 reads", the_hook_still_carries_the_two_counts),
    ("agent/conversation_loop.py", "only the exception path is classified", most_error_reports_never_reach_the_classifier),
    # v1.0.1. The three facts the unbounded wait rests on. Agent Zero could not
    # make these claims, which is why its own ADR had to accept the hang.
    ("agent/chat_completion_helpers.py", "every attempt carries its own timeout", every_attempt_still_carries_its_own_timeout),
    ("hermes_cli/web_server.py", "the agent runs off the event loop", the_agent_never_runs_on_the_event_loop),
    ("run_agent.py", "the wait can say it is a wait", the_status_channel_is_still_there_and_still_safe),
    # v1.0.2. Why the tool-argument heal on the Agent Zero side stays there.
    ("agent/chat_completion_helpers.py", "the host repairs malformed tool arguments itself", the_host_repairs_malformed_tool_arguments_itself),
    # v1.0.9. The three facts behind this release's refusals: the breaker
    # KAME must not rotate into, the retry KAME switches off, and the row
    # KAME refuses to try to rewrite.
    ("agent/chat_completion_helpers.py", "the give-up counter is per session, not per key", the_giveup_counter_is_per_session_not_per_key),
    ("agent/chat_completion_helpers.py", "the stream retry is a reconnect, not a second go at a spent key", the_stream_retry_is_a_reconnect_not_a_second_go_at_a_spent_key),
    ("agent/conversation_loop.py", "a cut answer appends a tagged continuation row (UI visibility separate)", a_cut_answer_still_appends_a_row_the_client_never_sees),
    # v1.1.1. The three facts the stream seam rests on: the drop is a return
    # value, the one cut that must not be continued is still tagged apart, and
    # the read timeout is still read per call.
    ("agent/chat_completion_helpers.py", "a mid-stream drop is returned, not raised", a_mid_stream_drop_is_returned_and_not_raised),
    ("agent/chat_completion_helpers.py", "a tool-argument drop is still tagged apart", a_tool_argument_drop_is_still_tagged_apart),
    ("agent/chat_completion_helpers.py", "the stream read timeout is read inside the call", the_stream_read_timeout_is_read_inside_the_call),
    ("agent/chat_completion_helpers.py", "the stream worker inherits the caller's context", the_stream_worker_inherits_the_callers_context),
    # v1.4.0. The three facts behind reading evidence off the exception: the
    # guidance the host appends and KAME has to take back off, the fields the
    # error carries, and the one member of `details` the host drops.
    ("agent/gemini_native_adapter.py", "the host still appends its own guidance to a 429", the_host_still_appends_its_own_guidance_to_a_429),
    ("agent/gemini_native_adapter.py", "the provider error still carries its evidence", the_provider_error_still_carries_its_evidence),
    ("agent/gemini_native_adapter.py", "the host still discards RetryInfo", the_host_still_discards_retry_info),
    # v1.5.0. The surface the carousel rides on, and the two hook arguments
    # this release stopped throwing away.
    ("agent/chat_completion_helpers.py", "the two functions the carousel wraps still exist", the_two_functions_the_carousel_wraps_still_exist),
    ("agent/error_classifier.py", "the hook still hands over error_type and error_code", the_error_hook_still_hands_over_type_and_code),
    # v1.7.0.1. The one function `quota_id_binding` wraps, and the argument
    # the streaming path hands it -- the two facts that let the quota window
    # be read at all.
    ("agent/gemini_native_adapter.py", "KAME's own client keeps the quota window on both paths", the_error_factory_is_still_one_function),
    ("agent/agent_runtime_helpers.py", "Hermes asks the provider profile for the main client first", hermes_asks_the_profile_for_the_main_client_first),
    ("agent/auxiliary_client.py", "Hermes asks the provider profile for the auxiliary client first, and uses it unwrapped", hermes_asks_the_profile_for_the_aux_client_unwrapped),
    ("providers/__init__.py", "a home provider plugin replaces the bundled profile in that home", a_home_provider_plugin_replaces_the_bundled_one),
    # 1.9.1.4 (Hermes 1.0): Gemini is a home plugin; the companion replaces it in that home through public names only.
    ("providers/__init__.py", "a home plugin after google replaces its profile through public names", a_home_plugin_after_google_replaces_its_profile_publicly),
    ("providers/__init__.py", "a plugin's own provider package is loaded with it (Hermes 1.1)", a_plugin_carries_its_own_provider_package),
    ("agent/prompt_suggestion.py", "the guess of the next message is known by its question (1.9.1.6)", the_guess_of_the_next_message_is_known_by_its_question),
    ("agent/turn_response_intake.py", "the success hook still carries the two counts (1.8.1.9)", the_success_hook_still_carries_the_two_counts_1819),
    # 1.8.2.9. A stopped background job: its error shape and its budget.
    ("agent/auxiliary_client.py", "a stopped background job still moves down the user's list", a_stopped_background_job_still_moves_down_the_users_list),
    # 1.8.4.0 (E7). A filtered prompt stops at one attempt only while KAME knows the wording.
    ("agent/error_classifier.py", "every safety phrase of the host is known to KAME", every_safety_phrase_of_the_host_is_known),
    ("agent/auxiliary_client.py", "the auxiliary request still carries the task's timeout", the_aux_request_still_carries_the_tasks_timeout),
    # 1.8.4.2 (A1). A lane of the host's own walk is a plain failure, not a provider outage.
    ("agent/auxiliary_health.py", "a lane of the host's walk is not held out as a provider outage", a_lane_of_the_walk_is_not_held_out_as_a_provider_outage),
    # 1.9.0.2 (H1). The owner's Stop and the host's own aborts reach KAME's key loop.
    ("agent/client_lifecycle.py", "a stop reaches KAME's client through cancel()", a_stop_reaches_kames_client_through_cancel),
    # 1.9.0.2 (H2b). Reset pool clears Hermes' own marks on a multiplexed gateway.
    ("agent/secret_scope.py", "Reset pool can bind the profile's secret scope", the_reset_can_bind_this_profiles_secret_scope),
)


def main() -> int:
    if not AGENT.is_dir():
        print(f"Hermes not found at {AGENT}")
        return 2

    print("the host facts KAME's non-decisions rest on\n")
    sources = {}
    for relative, label, probe in CHECKS:
        if label in RETIRED_1819:
            print(f"  ----  {label}  (retired in 1.8.1.9: {RETIRED_1819[label]})")
            continue
        if relative not in sources:
            where = resolved(relative)
            sources[relative] = None if missing_source(where) else read(where)
        if sources[relative] is None:
            check(label, missing_source(relative), True, meaning="the host file this fact is read from is gone")
            continue
        got, want = probe(sources[relative])
        check(label, got, want, meaning=(probe.__doc__ or "").strip().splitlines()[0])

    # These two read the whole tree rather than one file, so they sit outside
    # the table above.
    for label, probe in (
        ("every API-side hook the host offers is accounted for", every_api_hook_the_host_offers_is_accounted_for),
        ("KAME needs no capability the host could deny", kame_needs_no_capability_the_host_could_deny),
        ("and KAME registers exactly the hooks it should", the_plugin_registers_the_four_it_should),
        ("KAME writes no host stream variable outside one scoped exception", kame_never_writes_the_hosts_stream_variables),
        ("Desktop would actually show KAME's status line", the_desktop_shows_only_a_wait_notice_that_opens_the_right_way),
        # v1.1.0. The four facts the Desktop half and the Gemini repair rest on.
        ("a slash command's reply is still plain text", the_slash_row_still_renders_plain_text),
        ("the standalone desktop-plugin door is still default-on", the_desktop_still_loads_a_standalone_runtime_plugin),
        ("the SDK still exports what the chip imports", the_sdk_still_exports_what_the_chip_imports),
        ("Gemini's adapter still merges parallel tool calls", the_gemini_adapter_still_merges_parallel_tool_calls),
        # v1.1.1. The funnel the seam wraps, and the bridge the settings panel
        # writes back through.
        # "the agent funnels visible text through one method" -- retired in 1.8.1.9 (delivery shim gone)
        ("the desktop bridge can still write a file", the_bridge_can_still_write_a_file),
        # v1.1.2. The three facts behind the prefill refusal and the manifest
        # number: what the installer will accept, what an assistant turn
        # becomes, and where the provider's own words end up.
        ("the installer still stops at manifest_version 1", the_installer_still_stops_at_manifest_version_one),
        ("Gemini still reads an assistant turn as a model turn", gemini_still_reads_an_assistant_turn_as_a_model_turn),
        ("a refusal still arrives with the provider's words in it", a_refusal_still_arrives_with_the_provider_words_in_it),
        # 1.9.0.6 (decisions/0037 C6, C8): KAME never makes Hermes end a reply
        ("Hermes counts restarts since the last response, a fallback is one", hermes_counts_restarts_since_the_last_response),
        ("api_max_retries still defaults to 3", hermes_api_max_retries_defaults_to_three),
        # 1.9.0.7 (H8): the facts that pinned the three replacements (the non-stream guard, the quiet switch notice,
        # the switch room) and the private session reader are gone with them.
        ("a delegated child still never writes HERMES_SESSION_ID to os.environ", a_delegated_child_never_writes_the_process_environment),
        ("pre_llm_call is still a valid hook, fired with session_id", pre_llm_call_is_a_valid_hook_with_a_session_id),
        ("post_tool_call names the tool a step used", post_tool_call_names_the_tool),
        # 1.9.0.7 (H14): the walk inside KAME's own call
        ("an inline non-stream call returns a response completed after the stale timer", the_inline_call_returns_a_response_completed_after_the_stale_timer),
        ("the inline path pins the read timeout to the stale budget", the_inline_path_pins_the_read_timeout_to_the_stale_budget),
        ("get_session_env is public", the_session_reader_is_public),
        ("current_cron_execution is public and task-local", the_cron_identity_is_public_and_task_local),
        ("pre_transcription is valid and its language applies", pre_transcription_is_valid_and_its_language_applies),
        ("the provider profile seams the walk reshapes through are public", the_provider_profile_seams_are_public),
        ("a chunk resets the stream's stale timer", a_chunk_resets_the_stream_stale_timer),
        ("fallback activates only on the error path", fallback_activates_only_on_the_error_path),
        ("the stream stale timeout is still 180 s, far above KAME's keep-alive", the_stream_stale_timeout_is_180_seconds_and_kames_keepalive_is_far_inside_it),
        ("a subagent has no time cap by default; heartbeat stale cycles unchanged", a_subagent_has_no_time_cap_and_a_live_call_keeps_it_alive),
        ("a cron job is still killed at 600 s by default", a_cron_job_is_killed_at_600_seconds_by_default),
    ):
        got, want = probe()
        check(label, got, want, meaning=(probe.__doc__ or "").strip().splitlines()[0])

    # Decision 42: a harness that only ever passes has not been shown to
    # measure anything. Break one on purpose and confirm it notices.
    print("\n  -- and the checks themselves --")
    # The migrated check executes a deliberately broken callback, rather than
    # deleting a string from a source file the current host no longer uses.
    label = "a host that stopped sending the counts would be caught"
    print(f"  ----  {label}  (retired in 1.8.1.9: {RETIRED_1819[label]})")
    got, want = the_success_hook_still_carries_the_two_counts_1819("post_api_request(assistant_content_chars=1)")
    check(
        "a host that stopped sending the tool-call count would be caught",
        got == want,
        False,
        meaning="the 1.8.1.9 success-hook check does not read what it claims to read",
    )

    # The other two read the world rather than a file, so they are handed a
    # doctored world instead of a doctored file. A new API hook appearing in
    # the host is the whole point of the first one — it has to notice.
    got, want = every_api_hook_the_host_offers_is_accounted_for(
        {"pre_api_request", "post_api_request", "transform_api_error_classification",
         "api_request_error", "post_api_stream_chunk"}
    )
    check(
        "a new API hook in the host would be caught",
        got == want,
        False,
        meaning="the check would not notice a surface KAME has never seen",
    )
    got, want = the_plugin_registers_the_four_it_should(
        "provides_hooks:\n  - pre_api_request\n  - post_api_request\nconfig_schema:\n"
    )
    check(
        "a hook quietly dropped from the manifest would be caught",
        got == want,
        False,
        meaning="the check would not notice KAME unregistering itself",
    )

    print()
    if failures:
        print(f"{len(failures)} FAILED: {', '.join(failures)}")
        print("\nA failure here is not a bug in KAME. It means Hermes changed under")
        print("a decision KAME made about it — read DESIGN.md section 4 and decide again.")
        return 1
    print("all current host contracts passed; see HOST_ALERTS.md for scope and retained limitations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
