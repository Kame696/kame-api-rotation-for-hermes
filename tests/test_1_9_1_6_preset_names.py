"""Owner points 275 and 276 (2026-12-24): the presets offered are KAME's own *fallback* presets, the ones the person saved.
Each shows its models in order; one click uses all of it, another only its fallbacks (Hermes' own model picker changes the
main model alone); they can be updated, renamed and deleted where they are seen."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_1_9_0_9_lanes import clean_lanes, lanes  # noqa: F401  (the fixture is used by name)

ROOT = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
SOURCE = (ROOT / "desktop" / "plugin.js").read_text(encoding="utf-8")


def body(name: str) -> str:
    return SOURCE.split(f"\nfunction {name}(", 1)[1].split("\nfunction ", 1)[0]


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_a_preset_shows_its_models_in_order_and_whether_it_is_in_use():
    result = subprocess.run(["node", str(Path(__file__).with_name("ui_presets_1916.mjs"))], capture_output=True, text=True, timeout=120,
                            encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_same_rows_are_in_the_tab_and_in_both_small_menus():
    assert "h(PresetRows, { full: true," in body("PresetsCard")
    assert "h(PresetMenu," in body("ChipLanes") and "h(PresetMenu," in body("KameChipPopover")
    assert "'Fallback presets'" in body("PresetMenu") and "title: 'Fallback presets'" in body("PresetsCard")
    assert "'aria-label': 'Preset'," not in SOURCE and "'Preset…'" not in SOURCE


def test_a_preset_is_used_updated_renamed_and_deleted_on_its_row():
    rows = body("PresetRows")
    for call in ("applyPreset(name), {", "applyPreset(name, true), {", "'save_preset', { name, preset: currentPresetOf(snap) }",
                 "'save_preset', { name: typed, old_name: name, preset: row.preset }", "'delete_preset', { name }"):
        assert call in rows, call
    assert "!typed || taken || typed === name" in rows, "a rename never writes over another preset"
    assert rows.index("'Yes, delete'") > rows.index("own?.kind === 'delete'"), "a delete asks first"


@pytest.fixture
def no_presets():
    for name in list(lanes.load()["presets"]):
        lanes.delete_preset(name)


def test_only_the_fallbacks_of_a_preset(no_presets, monkeypatch):
    wrote = []
    monkeypatch.setattr(lanes, "set_main_model", lambda model, provider: (wrote.append(("model", model)), (True, "ok"))[1])
    monkeypatch.setattr(lanes, "set_main_list", lambda rows, seen=None: (wrote.append(("list", [r["model"] for r in rows])), (True, "ok", rows))[1])
    preset = {"model": {"model": "gemini-3.8-flash", "provider": "gemini"}, "fallbacks": ["gemini/gemini-3.7-flash"],
              "secondary": {"title_generation": ["gemini/gemini-3.1-flash-lite"]}}
    assert lanes.save_preset("Daily", preset)[0]
    assert lanes.load()["active_preset"] == "Daily", "what is saved is the setup in use"
    ok, said = lanes.apply_preset("Daily", lists_only=True)
    assert ok and "main model stays" in said
    assert wrote == [("list", ["gemini-3.7-flash"])]
    assert lanes.load()["secondary"]["title_generation"][0]["model"] == "gemini-3.1-flash-lite"
    assert lanes.apply_preset("Daily")[0]
    assert wrote[1:] == [("model", "gemini-3.8-flash"), ("list", ["gemini-3.7-flash"])], "the main model first: refused, nothing else moves"


def test_a_rename_does_not_say_the_preset_is_in_use(no_presets):
    assert lanes.save_preset("A", {"fallbacks": ["gemini/a"]})[0] and lanes.save_preset("B", {"fallbacks": ["gemini/b"]})[0]
    assert lanes.save_preset("A2", {"fallbacks": ["gemini/a"]}, old_name="A")[0]
    data = lanes.load()
    assert list(data["presets"]) == ["A2", "B"], "it keeps its place"
    assert data["active_preset"] == "B"


def test_the_page_sends_only_the_fallbacks_when_asked():
    control = (ROOT / "control.py").read_text(encoding="utf-8")
    assert 'lanes.apply_preset(name, bool(v.get("lists_only")))' in control
    assert "{ lists_only: listsOnly, name }" in SOURCE


def test_no_text_says_every_reply_starts_on_the_best_model():
    """Not true since 1.9.1.3: a main model back slow does not lead the next replies."""
    settings = (ROOT / "settings.py").read_text(encoding="utf-8")
    for text in (SOURCE, settings):
        assert "Every reply starts on" not in text
