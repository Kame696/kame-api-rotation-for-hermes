"""1.9.0.7 S2 ``_parity``: one decision core, byte-identical in both ports, pure and standard-library only.

``hermes-kame-api-rotation/core/decide.py`` == ``agent-zero/current/kame_decide.py``. The byte comparison is skipped
when the other port's file is not beside this one (a public clone of one port's repository)."""
from __future__ import annotations

import ast

import pytest

from decide_under_test import A0_COPY, HERMES_COPY, PATH

#: 1.9.1.5: ``re`` joined (``quota_words`` reads "free tier" and the stated day in a refusal, the same in both ports).
ALLOWED = {"__future__", "dataclasses", "datetime", "hashlib", "json", "math", "re", "threading", "typing",
           "collections"}


def test_the_two_copies_are_byte_identical():
    if not (HERMES_COPY.is_file() and A0_COPY.is_file()):
        pytest.skip("the other port's copy is not beside this one")
    assert HERMES_COPY.read_bytes() == A0_COPY.read_bytes()


def test_the_core_imports_only_the_standard_library_and_nothing_relative():
    tree = ast.parse(PATH.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "a relative import would tie the file to one port's package"
            names.add((node.module or "").split(".")[0])
    assert names <= ALLOWED, names - ALLOWED


def test_the_core_does_no_io_no_logging_and_reads_no_clock_of_its_own():
    text = PATH.read_text(encoding="utf-8")
    tree = ast.parse(text)
    calls = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                calls.add(f.id)
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                calls.add(f"{f.value.id}.{f.attr}")
    banned = {"open", "print", "input", "time.time", "time.monotonic", "time.sleep", "os.environ"}
    assert not (calls & banned), calls & banned
    assert "import logging" not in text and "import os" not in text and "import time" not in text


def test_the_core_carries_no_line_ending_difference():
    data = PATH.read_bytes()
    assert b"\r\n" not in data
    data.decode("ascii")                         # plain ASCII: no encoding question between the two ports
