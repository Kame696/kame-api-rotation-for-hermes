"""Real snapshots for looking at the rotation page (1.8.2.9, decisions/0031 2.10).

Drives the REAL ``state.snapshot()`` with a scripted carousel and transport (no Hermes import, a
throwaway ``HERMES_HOME``), and writes one JSON per situation into
``tools/panel_preview/fixtures/``. ``tools/panel_preview.mjs --fixture <file>`` draws the page from
one. Used by the contract test too: every path the page reads must exist in these snapshots.

Run:  uv run --with pyyaml python tools/panel_fixtures.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "hermes-kame-api-rotation"
OUT = ROOT / "tools" / "panel_preview" / "fixtures"

MODELS = ["gemini:gemini-3.8-flash", "gemini:gemini-3.7-flash", "gemini:gemini-3.6-flash", "gemini:gemini-3.5-flash"]
CHAIN = ("model:\n  provider: gemini\n  default: gemini-3.8-flash\nfallback_providers:\n"
         + "".join(f"  - provider: gemini\n    model: {m.split(':')[1]}\n" for m in MODELS[1:]))


def load(home: Path):
    os.environ["HERMES_HOME"] = str(home)
    for name in list(os.environ):
        if name.startswith("KAME_"):
            del os.environ[name]
    os.environ["KAME_RECORDER_DISABLED"] = "1"
    name = "kame_panel_fixtures"
    spec = importlib.util.spec_from_file_location(name, PLUGIN / "__init__.py", submodule_search_locations=[str(PLUGIN)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    mods = SimpleNamespace(
        state=importlib.import_module(f"{name}.state"),
        carousel=importlib.import_module(f"{name}.core.carousel"),
        events=importlib.import_module(f"{name}.core.events"),
        facade=importlib.import_module(f"{name}.facade"),
        chain=importlib.import_module(f"{name}.core.fallback_chain"),
        settings=importlib.import_module(f"{name}.settings"),
        lifetime=importlib.import_module(f"{name}.core.lifetime"),
        pacing=importlib.import_module(f"{name}.core.pacing"),
    )
    return mods


def keys(n: int, tag: str = "A") -> list:
    return [f"AIzaSy{tag}{i:03d}" + "0" * 26 for i in range(n)]


def build(name: str, home: Path, m) -> dict:
    """One situation -> one real snapshot document."""
    engine, transport = m.carousel.ENGINE, m.facade.TRANSPORT
    engine.forget()
    m.events.INFLIGHT.clear()
    m.events.EVENTS.clear()
    # 1.9.0.7 (H8): the busy and slow windows live in the decision core's ledger, not in the transport's dicts
    ledger = transport.ledger_store.ledger()
    ledger.clear_pool()
    transport._speed.clear(); transport._speed_total[:] = [0] * max(7, len(transport._speed_total))
    transport.replies.clear()
    transport.aux_replies.clear()
    transport._requests.clear(); transport._request_tasks.clear(); transport._aux_stopped.clear(); transport._aux_memo.clear()
    long_list = CHAIN + "".join(f"  - provider: gemini\n    model: gemini-3.{n}-flash-extra\n" for n in (4, 3, 2))
    config = ("model:\n  provider: gemini\n  default: gemini-3.8-flash\n" if name == "no-fallback-list"
              else long_list if name == "long-list" else CHAIN)
    (home / "config.yaml").write_text(config, encoding="utf-8")
    pool_keys = keys(14)
    activity = None
    # 1.8.4.0: the lifetime counters and the reserve list belong to one situation each, never leak into
    # the next. The counters are written to a throwaway home; the real ones are never touched.
    life = m.lifetime.LIFETIME
    life.reset_for_tests()
    for stale in (home / "plugin-data").rglob("lifetime.json"):
        stale.unlink()
    os.environ.pop("KAME_KEY_RESERVE", None)
    if name == "healthy-idle":
        os.environ["KAME_KEY_RESERVE"] = m.carousel.fingerprint(pool_keys[13])
    m.settings.forget(); m.chain.forget()
    m.pacing.PACER.clear(); m.pacing.PACER._synced_at.clear()

    # 1.9.0.9: "restarted" is Hermes just restarted (its update does that): the pool binding has seen the 14 keys,
    # no call went out yet, so no pool row (his Hermes 1.0.0, 2026-12-11, read "0 of 0 keys ready" here)
    m.state.set_pool_binding(SimpleNamespace(
        installed=True, splitting_multikey=True, guarding_current=True,
        seen_pools={"gemini": {"provider": "gemini", "rows": 14, "keys": 14, "benched": 0, "origin": "manual",
                               "split": False}}) if name == "restarted" else None)
    if name not in ("first-run", "restarted"):
        for model in MODELS:
            engine.select(model, pool_keys)
        for model in MODELS:
            transport._tally(0)

    now = time.time()
    if name == "healthy-idle":
        for _ in range(46):
            transport._tally(0)
        for _ in range(3):
            transport._tally(1)
        transport.replies.append({"at": now - 20, "model": "gemini-3.8-flash", "for": "", "first_s": 1.9, "total_s": 2.4})
        # 1.8.4.0 (E5, E6, U6): what KAME did over time, and the provider's own daily number
        life._clock = lambda: now - 26 * 86400        # the counters began 26 days ago
        for index in range(1240):
            life.reply(saved=index < 96, key_switches=1 if index < 96 else 0)
        life._clock = time.time
        for _ in range(143):
            life.sent(MODELS[0])
        life.note_limit(MODELS[0], {"error": {"details": [{"violations": [{
            "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]}]}})
    elif name == "answering":
        call = SimpleNamespace(channel="main", task="", identity=MODELS[0])
        m.events.INFLIGHT.start(call)
        m.events.INFLIGHT.note(call, "sent", "14 of 14 key(s) ready", identity=MODELS[0],
                               fingerprint=m.carousel.fingerprint(pool_keys[3]))
        activity = {"kind": "calling", "identity": MODELS[0], "model": "gemini-3.8-flash", "attempt": 1,
                    "healthy": 14, "keys": 14, "started_at": now - 2.4, "key": m.carousel.fingerprint(pool_keys[3])}
    elif name == "all-busy-circle":
        decide = importlib.import_module(transport.__module__.rsplit(".", 1)[0] + ".core.decide")
        for model in MODELS:
            ledger.refused(decide.Refusal(decide.MODEL_BUSY, model, "fixture"), "fixture",
                           "generativelanguage.googleapis.com")
        for key in pool_keys[:3]:
            engine.mark(MODELS[1], key, False, 30.0, "per_minute")
        m.events.EVENTS.add("handover", identity=MODELS[0], reason="gemini-3.8-flash is busy - trying gemini-3.7-flash (your list, best first)")
        m.events.EVENTS.add("handover", identity=MODELS[1], reason="gemini-3.7-flash is busy - trying gemini-3.8-flash (your list, best first)")
        activity = {"kind": "calling", "identity": MODELS[3], "model": "gemini-3.5-flash", "attempt": 4,
                    "healthy": 14, "keys": 14, "started_at": now - 9.8, "key": m.carousel.fingerprint(pool_keys[7])}
    elif name == "racing":
        call = SimpleNamespace(channel="main", task="", identity=MODELS[0])
        m.events.INFLIGHT.start(call)
        activity = {"kind": "calling", "identity": MODELS[0], "model": "gemini-3.8-flash", "attempt": 1,
                    "healthy": 14, "keys": 14, "started_at": now - 21.0, "key": m.carousel.fingerprint(pool_keys[3]),
                    "racing": ["gemini-3.7-flash", "gemini-3.6-flash"]}
    elif name == "probing":
        call = SimpleNamespace(channel="main", task="", identity=MODELS[0])
        m.events.INFLIGHT.start(call)
        activity = {"kind": "calling", "identity": MODELS[1], "model": "gemini-3.7-flash", "attempt": 1,
                    "healthy": 14, "keys": 14, "started_at": now - 0.8, "key": m.carousel.fingerprint(pool_keys[3]),
                    "racing": [], "probe": "gemini-3.8-flash"}
    elif name == "side-jobs":
        for _ in range(77):
            transport._count_request(SimpleNamespace(channel="main", task="chat"), MODELS[0])
        for task, n in (("title_generation", 20), ("compression", 3)):
            for _ in range(n):
                transport._count_request(SimpleNamespace(channel="secondary", task=task), MODELS[0])
        transport._aux_stopped["title_generation"] = 4
        # 1.9.1.4: the background jobs' own last replies (the menu's Auxiliary switch)
        transport.aux_replies.append({"at": now - 40, "model": "gemini-3.7-flash", "for": "gemini-3.8-flash",
                                      "first_s": None, "total_s": 3.2, "task": "title_generation"})
        transport.aux_replies.append({"at": now - 5, "model": "gemini-3.8-flash", "for": "", "first_s": None,
                                      "total_s": None, "failed": True, "reason": "the provider answered 503",
                                      "task": "compression"})
    elif name == "long-list":
        for _ in range(5):
            transport._tally(0)
    elif name == "out-for-today":
        for key in pool_keys[:12]:
            engine.mark(MODELS[0], key, False, 3600.0 * 5, "daily")
        engine.mark(MODELS[0], pool_keys[12], False, 40.0, "per_minute")
        transport.replies.append({"at": now - 8, "model": "gemini-3.7-flash", "for": "gemini-3.8-flash", "first_s": 1.6, "total_s": 2.3,
                                  "main": {"provider": "gemini", "model": "gemini-3.8-flash"},
                                  "back_to": {"provider": "gemini", "model": "gemini-3.8-flash"}})
        # 1.8.3.1 (D3): the facts a reply row can carry besides the model and the time
        transport.replies.append({"at": now - 30, "model": "gemini-3.8-flash", "for": "", "first_s": 2.0, "total_s": 4.1,
                                  "attempts": 2, "backup": True, "cut": True, "waited_s": 40.0})
        transport.replies.append({"at": now - 12, "model": "gemini-3.7-flash", "for": "gemini-3.8-flash", "first_s": 1.6,
                                  "total_s": 3.0, "why": "busy"})
        transport.replies.append({"at": now - 3, "model": "gemini-3.8-flash", "for": "", "first_s": None, "total_s": None,
                                  "failed": True, "reason": "the request failed"})
        for _ in range(30):
            transport._tally(0)
        for _ in range(5):
            transport._tally(1)
    elif name == "keys-to-replace":
        engine.mark(MODELS[1], pool_keys[0], False, 3600.0, "auth")
        engine.mark(MODELS[1], pool_keys[1], False, 3600.0, "auth")
        engine._pools[MODELS[1]][pool_keys[1]]["retired"] = True
        engine.mark(MODELS[0], pool_keys[5], False, 25.0, "per_minute")
    elif name == "sixty-keys":
        engine.select("gemini:gemini-big", keys(60, "B"))
        for key in keys(60, "B")[:9]:
            engine.mark("gemini:gemini-big", key, False, 3600.0, "daily")
        for key in keys(60, "B")[9:14]:
            engine.mark("gemini:gemini-big", key, False, 40.0, "per_minute")
    elif name == "all-resting":
        for model in MODELS:
            for key in pool_keys:
                engine.mark(model, key, False, 70.0 + pool_keys.index(key) * 5, "per_minute")
        activity = {"kind": "waiting", "eta_s": 70.0, "healthy": 0, "keys": 14}

    document = m.state.snapshot(transport, activity)
    document["updated_at"] = time.time()
    return document


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="kame-fixtures-"))
    m = load(home)
    names = ["healthy-idle", "answering", "all-busy-circle", "out-for-today", "keys-to-replace",
             "first-run", "sixty-keys", "no-fallback-list", "all-resting", "racing", "probing", "side-jobs", "long-list",
             "restarted"]
    for name in names:
        document = build(name, home, m)
        # The fixtures are published: a path of the machine that wrote them says whose machine it was.
        ui = document.get("desktop_ui")
        if isinstance(ui, dict) and ui.get("path"):
            ui["path"] = "hermes-kame-api-rotation/desktop/plugin.js"
        (OUT / f"{name}.json").write_text(json.dumps(document, indent=1, sort_keys=True), encoding="utf-8")
        print(f"{name:18s} {len(json.dumps(document)):7d} bytes")


if __name__ == "__main__":
    main()
