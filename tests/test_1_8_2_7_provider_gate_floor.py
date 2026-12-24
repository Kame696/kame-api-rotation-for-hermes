"""1.8.2.7: the provider answer-key gate is a regression floor, not a one-off.

``tools/provider_doc_gate.py`` grades the plugin's real failure path
(``KameTransport._on_failure``) against an independent answer key of documented
provider errors. The numbers below are what 1.8.2.7 reached; the floor stops a
later change from quietly losing them. Raise the floor when the plugin learns
more; never lower it to make a change pass - the disagreeing row names what
broke.

Known, intended divergences that keep the numbers under 100%: the timeout rows
(policy C, decisions/0024: the key expects `defer_host_retry`, the gate grades
one failure alone and sees `rotate_key`), upstream-vs-server and
model_not_ready-vs-request_fault labels (same behaviour), quota 429s filed as
billing by Cohere/SambaNova (same 3600 s hold).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "tools" / "provider_doc_gate.py"
KEYS = ROOT / "research" / "1.8.2.7" / "expected"

#: (key file, minimum rows agreeing on family, on action, and on how far the limit reaches). The reach is held since
#: 1.9.1.6: nothing held it before, so nobody saw that KAME read it in little more than half of the documents.
FLOORS = [
    ("verdicts-providers.jsonl", 120, 124, 30),
    ("verdicts-nvidia.jsonl", 17, 15, 4),
    ("verdicts-batch-a.jsonl", 118, 114, 24),
    ("verdicts-batch-b.jsonl", 96, 97, 20),
    ("verdicts-batch-c.jsonl", 138, 130, 14),
    ("verdicts-batch-d.jsonl", 109, 119, 26),
    ("verdicts-batch-e.jsonl", 80, 72, 4),
    ("../../1.9.1.6/official_limits.jsonl", 61, 63, 58),
]


def _score(key_file: str):
    proc = subprocess.run(
        [sys.executable, "-I", str(GATE), "--key", str(KEYS / key_file)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240, cwd=str(ROOT),
    )
    out = proc.stdout
    got = {}
    for field in ("family", "action", "scope"):
        match = re.search(rf"^\s*{field}\s+agree=\s*(\d+)", out, re.M)
        assert match, f"gate printed no {field} line:\n{out[-600:]}"
        got[field] = int(match.group(1))
    return got


@pytest.mark.parametrize("key_file,family_floor,action_floor,reach_floor", FLOORS)
def test_the_plugin_still_agrees_with_the_answer_key(key_file, family_floor, action_floor, reach_floor):
    got = _score(key_file)
    assert got["family"] >= family_floor, f"{key_file}: family {got['family']} < {family_floor}"
    assert got["action"] >= action_floor, f"{key_file}: action {got['action']} < {action_floor}"
    assert got["scope"] >= reach_floor, f"{key_file}: reach {got['scope']} < {reach_floor}"
