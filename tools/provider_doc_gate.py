r"""Grade the plugin against documented provider errors (1.8.2.7).

    python -I tools/provider_doc_gate.py [--key research/1.8.2.7/expected/verdicts-providers.jsonl]
                                         [--plugin-dir hermes-kame-api-rotation] [--out report.json]
                                         [--only <provider id>]

The answer key is written by a reviewer who never opened the plugin's code
(`research/1.8.2.7/expected/README.md`), in the 1.8.0.0 vocabulary
(`research/1.8.0.0/expected/vocabulary.md`). Each row carries the response a
provider documents — status, headers, body — and the verdict it deserves.

For every row this builds the exception Hermes would hand the plugin (the
openai-python SDK shape: ``status_code``, ``body``, ``response.headers`` /
``response.text``, ``str(exc) == "Error code: N - {...}"``) and runs it through
the **real** decision path a 1.8.2.x client uses —
``KameTransport._on_failure`` — on a fresh ``Carousel`` each time, then maps
what came out onto the vocabulary with the same table ``tools/expected_gate.py``
uses (imported, not copied). Fields graded: family, action, and — for
throttle/billing, where they mean something — window and scope. The rest is
graded only where the response states a number (``stated_seconds``): the hold
must equal it, capped at one hour. Every other hold is printed for a person.

Isolation: HERMES_HOME goes to a fresh temp dir before the plugin is imported;
nothing reads the owner's AppData, nothing touches the network.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import sys
import tempfile
import types
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KEY = ROOT / "research" / "1.8.2.7" / "expected" / "verdicts-providers.jsonl"
DEFAULT_PLUGIN = ROOT / "hermes-kame-api-rotation"
PACKAGE = "kame_provider_doc_gate_under_test"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expected_gate as eg  # noqa: E402  (vocabulary mapping only — no plugin import at module load)


class _Headers(dict):
    """Case-insensitive like ``httpx.Headers``."""

    def __init__(self, data=None):
        super().__init__({str(k).lower(): str(v) for k, v in (data or {}).items()})

    def get(self, key, default=None):
        return super().get(str(key).lower(), default)

    def __getitem__(self, key):
        return super().__getitem__(str(key).lower())

    def __contains__(self, key):
        return super().__contains__(str(key).lower())


def load_plugin(plugin_dir: Path):
    os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="kame-doc-gate-")
    spec = importlib.util.spec_from_file_location(
        PACKAGE, plugin_dir / "__init__.py", submodule_search_locations=[str(plugin_dir)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    transport = importlib.import_module(f"{PACKAGE}.transport")
    carousel = importlib.import_module(f"{PACKAGE}.core.carousel")
    return transport, carousel


def _strings(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _strings(value)
    elif isinstance(node, str) and node.strip():
        yield node.strip()


def _only_placeholders(body):
    """1.9.1.6: every string of the documented body is a "<text>" stand-in. The words the page gives are then only in
    ``message_template``; 37 rows were graded without them."""
    found = list(_strings(body))
    return bool(found) and all(s.startswith("<") and s.endswith(">") for s in found)


#: 1.9.1.6: a limit on the key and one on the account hold the same thing here, every model of that key: the engine
#: has one word for both.
_WHOLE_KEY = frozenset({"account", "credential"})


def _scope_agrees(expected, produced):
    if expected in _WHOLE_KEY:
        return produced in _WHOLE_KEY
    # "unknown" is no claim, and silence acts on the one model that was refused (RULES P6).
    return produced == "model"


def build_exception(row: dict) -> BaseException:
    name = str(row.get("exception_type") or "APIStatusError")
    cls = type(name, (Exception,), {})
    status = row.get("status")
    body = row.get("body")
    if isinstance(body, (dict, list)):
        text = json.dumps(body)
        message = f"Error code: {status} - {body!r}" if status is not None else str(row.get("message_template") or text)
        if _only_placeholders(body) and row.get("message_template"):
            message = f"Error code: {status} - {row['message_template']}"
    else:
        text = str(body or "")
        message = str(row.get("message_template") or text or name)
    exc = cls(message)
    if isinstance(status, int):
        exc.status_code = status
    if body is not None:
        exc.body = body
    if isinstance(body, dict):
        err = body.get("error") if isinstance(body.get("error"), dict) else body
        code = err.get("code") if isinstance(err, dict) else None
        if isinstance(code, str) and code.strip():
            exc.code = code.strip()
    headers = _Headers(row.get("headers") or {})
    exc.response = types.SimpleNamespace(text=text, status_code=status, headers=headers)
    if row.get("url"):  # the documented address, for a code that means that only there
        exc.request = types.SimpleNamespace(url=row["url"])
    return exc


def run_row(transport_mod, carousel_mod, row: dict) -> dict:
    engine = carousel_mod.Carousel()
    t = transport_mod.KameTransport(engine=engine)
    holds, told = [], []
    original_mark = engine.mark

    def capture_mark(*args, **kwargs):
        result = original_mark(*args, **kwargs)
        holds.append(result)
        told.append(kwargs.get("scope"))
        return result

    engine.mark = capture_mark
    captured = {}
    original_classify = getattr(transport_mod, "classify", None)

    def capture_classify(*args, **kwargs):
        verdict = original_classify(*args, **kwargs)
        captured["v"] = verdict
        return verdict

    if original_classify is not None:
        transport_mod.classify = capture_classify
    provider = str(row.get("provider") or "x").split(" ", 1)[0]
    identity = f"{provider}:doc-model"
    try:
        verdict, kind, status = t._on_failure(identity, "k-doc", build_exception(row), identity, 1, False)
    finally:
        if original_classify is not None:
            transport_mod.classify = original_classify
    cv = captured.get("v")
    hold = holds[-1] if holds else None
    try:
        hold = float(hold) if hold is not None else None
    except (TypeError, ValueError):
        hold = None
    return {
        "verdict": verdict, "kind": kind, "status": status, "hold_s": hold,
        "quota_window": getattr(cv, "quota_window", None) if cv else None,
        # 1.9.1.6: what the engine was told, not what the classifier thought. Money whose reach got lost on the way
        # was graded "account" while only one model rested.
        "quota_scope": ("account" if told[-1] == "account" else "per_model") if told else None,
    }


def grade(row: dict, out: dict) -> dict:
    family = eg.map_family(out["kind"], out["verdict"])
    produced = {
        "family": family,
        "action": eg.map_action(out["verdict"], out["kind"]),
        "window": eg.window_for_family(family, eg.map_window(out["kind"], out["quota_window"])),
        "scope": eg.map_scope(out["kind"], out["quota_scope"]),
    }
    exp_family = str(row.get("family") or "")
    result = {}
    for field in ("family", "action", "window", "scope"):
        if not eg.field_applies(field, exp_family):
            result[field] = None
            continue
        expected = row.get(field)
        same = _scope_agrees(expected, produced[field]) if field == "scope" else produced[field] == expected
        result[field] = None if expected in (None, "", "unclear") else same
    stated = row.get("stated_seconds")
    if isinstance(stated, (int, float)) and produced["action"] == "rotate_key":
        expected_hold = min(float(stated), 3600.0)
        result["rest"] = out["hold_s"] is not None and abs(out["hold_s"] - expected_hold) <= eg._tolerance(expected_hold)
    else:
        result["rest"] = None
    return {"produced": produced, "agree": result}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", type=Path, default=DEFAULT_KEY)
    ap.add_argument("--plugin-dir", type=Path, default=DEFAULT_PLUGIN)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--only")
    args = ap.parse_args(argv)

    rows = [json.loads(line) for line in args.key.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.only:
        rows = [r for r in rows if str(r.get("provider", "")).startswith(args.only)]
    transport_mod, carousel_mod = load_plugin(args.plugin_dir)

    report, tally, bad = [], Counter(), []
    for row in rows:
        out = run_row(transport_mod, carousel_mod, row)
        g = grade(row, out)
        entry = {"shape_id": row["shape_id"], "expected": {f: row.get(f) for f in ("family", "action", "window", "scope", "rest_rule")},
                 "stated_seconds": row.get("stated_seconds"), "produced": g["produced"], "kind": out["kind"],
                 "verdict": out["verdict"], "hold_s": out["hold_s"], "agree": g["agree"], "confidence": row.get("confidence")}
        report.append(entry)
        for field, ok in g["agree"].items():
            if ok is None:
                tally[(field, "n/a")] += 1
            else:
                tally[(field, "agree" if ok else "DISAGREE")] += 1
        if any(ok is False for ok in g["agree"].values()):
            bad.append(entry)

    print(f"{len(rows)} documented shapes graded on the real path (KameTransport._on_failure)")
    for field in ("family", "action", "window", "scope", "rest"):
        print(f"  {field:7} agree={tally[(field, 'agree')]:3}  DISAGREE={tally[(field, 'DISAGREE')]:3}  n/a={tally[(field, 'n/a')]:3}")
    print(f"\nshapes with a disagreement: {len(bad)}")
    for e in bad:
        diffs = [f"{f}: expected {e['expected'].get(f) if f != 'rest' else e['stated_seconds']} got "
                 f"{e['produced'].get(f) if f != 'rest' else e['hold_s']}" for f, ok in e["agree"].items() if ok is False]
        print(f"  {e['shape_id']:52} kind={e['kind']:<18} hold={e['hold_s']}  " + "; ".join(diffs))
    print("\nholds (for review):")
    for e in report:
        print(f"  {e['shape_id']:52} {e['produced']['family']:<14} {e['produced']['action']:<16} hold={e['hold_s']}  expected rest: {str(e['expected'].get('rest_rule'))[:70]}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
