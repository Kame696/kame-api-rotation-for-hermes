"""1.9.1.8 block F: an old list never comes back after a save; limits of the whole account are read as such."""
from __future__ import annotations

import importlib
import os
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provider_doc_gate as G  # noqa: E402

G.load_plugin(ROOT / "hermes-kame-api-rotation")
mod = lambda name: importlib.import_module(f"{G.PACKAGE}.{name}")  # noqa: E731
CHAIN, LANES, Q = mod("core.fallback_chain"), mod("lanes"), mod("core.provider_quirks")
OLD = "model: {provider: gemini, default: old}\n"
NEW = "model: {provider: gemini, default: new}\nfallback_providers: [{provider: gemini, model: two}]\n"


def while_reading(module, name, save, monkeypatch, read):
    """``read()`` in a thread that is held right after it took the old text; ``save()`` runs meanwhile; then it goes on."""
    took, go, real = threading.Event(), threading.Event(), getattr(module, name)

    def held(*a, **k):
        out = real(*a, **k)
        if threading.current_thread().name == "late":
            took.set()
            go.wait(5)
        return out

    monkeypatch.setattr(module, name, held)
    late = threading.Thread(target=read, name="late")
    late.start()
    assert took.wait(5)
    save()
    go.set()
    late.join(5)


def test_the_hermes_list_saved_while_it_was_read(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text(OLD, encoding="utf-8")
    CHAIN.forget()
    while_reading(CHAIN, "_load_yaml", lambda: (path.write_text(NEW, encoding="utf-8"), CHAIN.forget()), monkeypatch,
                  lambda: CHAIN.read(tmp_path))
    assert CHAIN.read(tmp_path) == ("gemini:new", ("gemini:two",))
    CHAIN.forget()


def test_kames_own_file_saved_while_it_was_read(tmp_path, monkeypatch):
    monkeypatch.setattr(LANES, "_path", lambda: tmp_path / "lanes.json")
    LANES.forget()
    LANES.set_reserve("gemini:old", True)
    LANES.forget()
    while_reading(LANES, "_normal", lambda: LANES.save({"reserve": ["gemini:new"]}), monkeypatch, LANES.load)
    assert LANES.load()["reserve"] == ["gemini:new"]
    LANES.forget()


def in_the_same_instant(path, save):
    """``save()`` with the file's old date kept: two saves within one tick of the clock, of the same size (GitHub's Windows,
    2026-12-30: the old list stayed until the next change)."""
    before = path.stat()
    save()
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    assert (after.st_mtime_ns, after.st_size) == (before.st_mtime_ns, before.st_size)


def test_kames_own_file_saved_twice_in_the_same_instant(tmp_path, monkeypatch):
    path = tmp_path / "lanes.json"
    monkeypatch.setattr(LANES, "_path", lambda: path)
    LANES.forget()
    LANES.set_reserve("gemini:old", True)
    LANES.forget()
    while_reading(LANES, "_normal", lambda: in_the_same_instant(path, lambda: LANES.save({"reserve": ["gemini:new"]})),
                  monkeypatch, LANES.load)
    assert LANES.load()["reserve"] == ["gemini:new"]
    LANES.forget()


def test_the_hermes_list_saved_twice_in_the_same_instant(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text(OLD, encoding="utf-8")
    CHAIN.forget()
    save = lambda: (path.write_text(OLD.replace("old", "new"), encoding="utf-8"), CHAIN.forget())  # noqa: E731
    while_reading(CHAIN, "_load_yaml", lambda: in_the_same_instant(path, save), monkeypatch, lambda: CHAIN.read(tmp_path))
    assert CHAIN.read(tmp_path) == ("gemini:new", ())
    CHAIN.forget()


@pytest.mark.parametrize("status,kind,text,means", [
    (429, "rate_limit", "Too many paid requests at the same time: your balance covers 40 at once", "account"),
    (429, "rate_limit", "This request would exceed your organization's rate limit for schema compilation", "account"),
    (429, "rate_limit", '{"limit_source": "openrouter_guardrail_rate_limit"}', "account"),
    (429, "rate_limit", "This request would exceed your organization's rate limit of 50,000 input tokens per minute", "unknown"),
])
def test_how_far_a_limit_reaches(status, kind, text, means):
    assert Q.quota_reach(kind, "unknown", text, None) == means


def test_a_budget_is_money_not_a_denial():
    text = "Org member budget limit exceeded (weekly limit). Contact your org admin."
    assert Q.reinterpret(403, "auth", text, {"error": {"metadata": {"limit_source": "openrouter_guardrail_budget"}}}) == "billing"


def test_the_event_of_a_list_or_a_preset_says_what_was_done(monkeypatch):
    """His real Events tab, 2026-12-29, read "lanes — apply_preset": the step's name in the code."""
    control, events = mod("control"), mod("core.events")
    told = []
    monkeypatch.setattr(events.EVENTS, "add", lambda kind, **row: told.append((kind, row["reason"])))
    monkeypatch.setattr(control, "_write_the_change_down", lambda *a: None)
    control._record({"action": "lanes", "key": "apply_preset", "ok": True, "detail": "preset Gemini in use"})
    control._record({"action": "set", "key": "KAME_LOG_LEVEL", "ok": True, "detail": "x"})
    assert told[0] == ("setting", "preset Gemini in use") and told[1][1].startswith("set — ")
