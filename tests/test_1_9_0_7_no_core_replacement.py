"""1.9.0.7 (PLAN section 5, catalog review of NousResearch/hermes-agent#159044): KAME replaces no part of Hermes.

An AST scan of the package that fails on any write to a Hermes module or class: ``<host module or class>.<name> =``,
``setattr(<host module or class>, ...)``, ``delattr`` of one, or a property installed on one. A name is "host" when it
was bound by an import of a Hermes package (``agent``, ``hermes_cli``, ``gateway``, ``tools``, ``providers``,
``hermes_constants``, ``run_agent``, ``cron``) in that file. KAME's own subclasses and instances are not host objects.
The three 1.9.0.6 replacements (switch_room, fallback_quiet, nonstream_guard) are gone, and the scan proves nothing
took their place."""
from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
HERMES_ROOTS = ("agent", "hermes_cli", "gateway", "tools", "providers", "hermes_constants", "run_agent", "cron")


def _root(node):
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
        node = node.value if not isinstance(node, ast.Call) else node.func
    return node.id if isinstance(node, ast.Name) else None


def _host_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in HERMES_ROOTS:
                    names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module \
                and node.module.split(".")[0] in HERMES_ROOTS:
            for alias in node.names:
                names.add(alias.asname or alias.name)
    return names


def scan(source: str, path: str = "<source>"):
    """Every write to a host module or class in ``source``: ``[(path, line, what)]``."""
    tree = ast.parse(source)
    host = _host_names(tree)
    found = []
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        elif isinstance(node, ast.Delete):
            targets = node.targets
        for target in targets:
            if isinstance(target, ast.Attribute) and _root(target) in host:
                found.append((path, node.lineno, ast.unparse(target)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ("setattr", "delattr") and node.args and _root(node.args[0]) in host:
            found.append((path, node.lineno, ast.unparse(node)[:80]))
    return found


def test_no_file_of_the_package_writes_to_hermes():
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        found += scan(path.read_text(encoding="utf-8"), path.relative_to(PACKAGE).as_posix())
    assert found == [], found


def test_the_scan_catches_each_kind_of_write():
    assert scan("import run_agent\nrun_agent.AIAgent._api_max_retries = property(lambda s: 9)\n")
    assert scan("from agent import fallback_notice as f\nf.announce_fallback_switch = lambda *a: None\n")
    assert scan("from run_agent import AIAgent\nsetattr(AIAgent, '_compute_non_stream_stale_timeout', None)\n")
    assert scan("import agent.chat_completion_helpers as h\ndel h.try_activate_fallback\n")
    assert not scan("from agent.tts_provider import TTSProvider\nclass Mine(TTSProvider):\n    x = 1\n"
                    "m = Mine()\nm.y = 2\n"), "KAME's own subclass and instance are not Hermes"


def test_the_three_replacements_are_gone():
    for name in ("switch_room", "fallback_quiet", "nonstream_guard", "session_key", "payload_pace"):
        assert not (PACKAGE / "core" / f"{name}.py").exists(), name
