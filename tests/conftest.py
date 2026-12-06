"""Do not write into the owner's evidence.

Every test module here loads the **real** plugin package, and the real plugin
writes beside the *installed* state file rather than beside the test that called
it: `recorder` appends to `refusals.jsonl`, `timings` to `calls.jsonl`, and
`state` publishes `state.json`, all under `state.state_dir()`. On this machine
that resolves through `HERMES_HOME` to the owner's live Hermes install.

Measured on 2026-09-07: one run of this suite wrote **116 synthetic attempts and
80 synthetic refusals** into his real logs, and twenty-five minutes of iterating
on 1.7.0.2 had put 1,131 of them there. It had happened before with the offline
tools, guarded on 2026-09-06 (`bf32143`); the tests were missed, so the same
file was lost the same way twice.

That is not cosmetic. `refusals.jsonl` has an 8 MB ceiling and stops writing
when it is reached, and the last time it filled with synthetic rows the raw body
of the one refusal he asked me to explain had never been captured.

Two guards, because one was not enough:

* `HERMES_HOME` is redirected to a throwaway directory. This is the
  load-bearing one — it moves the *destination*, so a test that legitimately
  turns the recorder on (there are several) still cannot reach his files. The
  switches below were tried first on their own and 5 of 45 test modules wrote
  anyway.
* The two record switches are set off, so the common case does not even open a
  file.

Set at import time rather than in a fixture: pytest imports this before any test
module, and therefore before the plugin reads either value. Nothing about the
installed plugin changes — this only affects this process.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

#: Kept for the life of the process and deliberately not cleaned up: a test that
#: fails while writing here leaves its evidence behind, which is the only reason
#: any of it is worth reading afterwards. The OS clears its own temp.
SANDBOX_HOME = Path(tempfile.mkdtemp(prefix="kame-tests-home-"))

os.environ["HERMES_HOME"] = str(SANDBOX_HOME)
os.environ.setdefault("KAME_RECORDER_DISABLED", "1")
os.environ.setdefault("KAME_CALL_TIMINGS_DISABLED", "1")
# 1.8.4.2: remembered trouble (core/model_health.py) is a process-wide memory; every older test file
# expects the 1.8.4.1 start decision. The 1.8.4.2 test files turn it on for themselves.
os.environ.setdefault("KAME_NO_REMEMBERED_TROUBLE", "1")
# 1.8.1.2: tools/clock_gate.py and tools/continuity_gate.py write their
# reports here instead of over the committed research/1.8.0.0 evidence.
os.environ.setdefault("KAME_GATE_OUT_DIR", str(SANDBOX_HOME / "gate-out"))


import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import legacy_dispatch  # noqa: E402  (tools/legacy_dispatch.py: the 1.8.1.8 suite against 1.8.1.9)

legacy_dispatch.enable()

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _hermes_home_stays_redirected():
    """Put the redirect back after every test, whatever the test did to it.

    Setting it once at import was enough while nothing in the suite moved it
    again. `tools/replay_timeline.py` does move it — it has to, it loads a
    whole plugin version of its own — and when a test drove that code the
    variable stayed moved for every test that ran afterwards. Nothing wrote
    to the owner's install (the replacement is another temp directory), but
    the guarantee this file exists to give had quietly stopped being true,
    and `test_v1_7_0_2::test_the_suite_cannot_reach_the_installed_state_directory`
    is what noticed: green alone, red in the full run.
    """
    yield
    if os.environ.get("HERMES_HOME") != str(SANDBOX_HOME):
        os.environ["HERMES_HOME"] = str(SANDBOX_HOME)


@pytest.fixture(autouse=True)
def _speed_singletons_start_empty():
    """1.8.2.4: the pacer, hedge tracker and latency tracker start every test empty.

    They are process-wide singletons (1.8.2.3) and the suite loads the plugin
    under several package names, so a test that taught one of them — a key
    paced after a per-minute refusal — left that lesson to every later test
    that reused the key name. ``test_v1_7_0_7_dispatch_recovery_loop`` was
    green alone and red after its own earlier parameters. In a real process
    that memory is the point; between tests it is leakage.
    """
    for name, module in list(sys.modules.items()):
        if module is None:
            continue
        for attr in ("PACER", "HEDGE_TRACKER", "LATENCY"):
            if name.rsplit(".", 1)[-1] in ("pacing", "hedging", "latency"):
                singleton = getattr(module, attr, None)
                clear = getattr(singleton, "clear", None)
                if callable(clear):
                    clear()
    # 1.9.0.6: the switch budget (core/switch_budget.py) is one process-wide table; a test that spent a
    # conversation's switches must not leave the shared key "" spent for the next one.
    for name, module in list(sys.modules.items()):
        if module is not None and name.rsplit(".", 1)[-1] in ("switch_budget", "model_missing"):
            reset = getattr(module, "reset_all", None) or getattr(module, "forget", None)
            if callable(reset):
                reset()
    # 1.9.0.7 (H8, tests/RETIRED_1_9_0_7.md "setup seams"): the hedge triggers ``stream_triggers`` and
    # ``may_start_backup`` are deleted; the walk's legs come from core/decide.py. Older fixtures still pin them
    # (monkeypatch.setattr raises on a missing name), so each tracker gets an inert stand-in that NOTHING in the
    # plugin reads: the old tests run against the real 1.9.0.7 legs, their assertions unchanged.
    for name, module in list(sys.modules.items()):
        if module is not None and name.rsplit(".", 1)[-1] == "hedging":
            tracker = getattr(module, "HEDGE_TRACKER", None)
            if tracker is not None:
                for seam in ("stream_triggers", "may_start_backup"):
                    if not hasattr(tracker, seam):
                        setattr(tracker, seam, _deleted_seam)
        # The same for ``note_host_fallback``'s ``_HOST_WALK_PERMITS`` (PLAN 2.1 H8 deletes it; the 1.9.0.6 fixtures
        # clear it, and PLAN H7 keeps test_1_9_0_6_never_end.py, whose fixture is one of them): an empty table
        # nothing in the plugin reads.
        if module is not None and name.rsplit(".", 1)[-1] == "transport" and hasattr(module, "KameTransport") \
                and not hasattr(module, "_HOST_WALK_PERMITS"):
            module._HOST_WALK_PERMITS = {}
        # ... and the transport's busy dicts (H8 moves them into the core's ledger), which 1.8.2.9 fixtures clear
        # before tests that are not about busy at all (key codes, Wake this model, the speed view).
        if module is not None and name.rsplit(".", 1)[-1] == "transport" and hasattr(module, "KameTransport"):
            for seam in ("_busy_until", "_busy_window", "_busy_kind", "_probed_at"):
                if not hasattr(module.KameTransport, seam):
                    setattr(module.KameTransport, seam, _DeletedTable())
    yield


def _deleted_seam(*_a, **_k):
    """1.9.0.7: what an old fixture patches in place of a deleted hedge trigger; never called by the plugin."""
    return None


class _DeletedTable(dict):
    """1.9.0.7: a deleted transport table an old fixture clears; the plugin never reads it, and a write to it is
    dropped, so a test that sets a busy window through it fails visibly instead of passing on a dead table."""

    def __setitem__(self, key, value):
        return None


# 1.8.1.9: 1.8.1.8 tests whose subject was removed are skipped with the reason
# and the test that now keeps the same promise (tests/legacy_1818_retired.py).
import legacy_1818_retired as _retired  # noqa: E402

collect_ignore = sorted(_retired.COLLECT_IGNORE)
_RETIRED_IDS = {
    line.strip()
    for line in (Path(__file__).resolve().parent / "legacy_1818_retired_ids.txt").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#")
}

# 1.9.0.7: tests whose subject PLAN_1.9.0.7 deletes, each with the rule that replaced it and the new test that keeps
# the promise (tests/RETIRED_1_9_0_7.md, tests/retired_1907.py).
import retired_1907 as _retired_1907  # noqa: E402

collect_ignore = sorted(set(collect_ignore) | set(_retired_1907.COLLECT_IGNORE))
_RETIRED_1907_IDS = _retired_1907.ids()


#: Tests of research tools and their data, which stay in the development tree and are not part of
#: the published repository. In a tree without them each file is skipped and says what it reads;
#: where they are present (the development tree) it runs as before. Found by the public CI of
#: 1.8.4.1, the first run that reached the end of the suite.
_DEV_ONLY_INPUTS = {
    "tests/test_1_8_2_7_provider_gate_floor.py": ("tools/provider_doc_gate.py", "research/1.8.2.7/expected"),
    "tests/test_provider_evidence_index.py": ("tools/provider_evidence_index.py",),
    "tests/test_research_1818.py": ("tools/latency_research_1818.py", "tools/selection_research_1818.py",
                                    "tools/summarize_research_1818.py"),
    "tests/test_v1_7_0_6_catalogue.py": ("tools/export_error_catalogue.py",),
    "tests/test_v1_7_0_7_audit.py": ("research/1.7.0.7/initial-cases.json",),
}


def _skip_dev_only(items) -> None:
    root = Path(__file__).resolve().parents[1]
    for item in items:
        nodeid = item.nodeid.replace("\\", "/")
        if not nodeid.startswith("tests/"):
            nodeid = "tests/" + nodeid
        needs = _DEV_ONLY_INPUTS.get(nodeid.split("::")[0])
        missing = [rel for rel in needs or () if not (root / rel).exists()]
        if missing:
            item.add_marker(pytest.mark.skip(
                reason="reads " + ", ".join(missing) + ", kept in the development tree, not published"))


def pytest_collection_modifyitems(config, items):
    _skip_dev_only(items)
    # KAME_RUN_RETIRED=1 runs the retired tests too: how a retirement is checked
    # to still be needed after its subject comes back.
    if os.environ.get("KAME_RUN_RETIRED") == "1":
        return
    for item in items:
        nodeid = item.nodeid.replace("\\", "/")
        if not nodeid.startswith("tests/"):
            nodeid = "tests/" + nodeid
        if nodeid in _RETIRED_IDS or nodeid.split("[")[0] in _RETIRED_IDS:
            reason = _retired.reason_for(nodeid) or "see tests/legacy_1818_retired.py"
            item.add_marker(pytest.mark.skip(reason="retired in 1.8.1.9: " + reason))
        elif nodeid in _RETIRED_1907_IDS or nodeid.split("[")[0] in _RETIRED_1907_IDS:
            reason = _retired_1907.reason_for(nodeid) or "see tests/RETIRED_1_9_0_7.md"
            item.add_marker(pytest.mark.skip(reason="retired in 1.9.0.7: " + reason))
