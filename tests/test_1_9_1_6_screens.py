"""Owner points 278 to 280 (2026-12-24): what each screen shows first, how much room it takes, and a fallback switch that
says the truth. Until 1.9.1.5 the switch read only the model's own "no fallback": with Fallback on Never, or "Ignore my
fallback list" on, it showed ON while every reply stayed on model 0."""
from __future__ import annotations

import importlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_1_9_0_9_lanes import clean_lanes, lanes  # noqa: F401  (the fixture is used by name)
from tests.test_1_9_1_6_preset_names import SOURCE, body

PACKAGE = lanes.__name__.rsplit(".", 1)[0]
control = importlib.import_module(f"{PACKAGE}.control")
settings = importlib.import_module(f"{PACKAGE}.settings")
state = importlib.import_module(f"{PACKAGE}.state")

HEAD = "gemini:gemini-3.8-flash"
HOLDS = {
    "ignore my list": {settings.NO_MODEL_FALLBACK: "true"},
    "never": {settings.MODEL_SWITCH: "never"},
    "a time of 0": {settings.MODEL_SWITCH: "timed", settings.FAILOVER_AFTER: "0"},
    "two at once": {settings.NO_MODEL_FALLBACK: "true", settings.MODEL_SWITCH: "never"},
}


@pytest.fixture(autouse=True)
def his_env(monkeypatch):
    """The settings live in the environment and in ``.env``: this process' environment comes back after each test."""
    for key in (settings.NO_MODEL_FALLBACK, settings.MODEL_SWITCH, settings.FAILOVER_AFTER):
        monkeypatch.setenv(settings.env_name(key), "")
        monkeypatch.delenv(settings.env_name(key))
    yield
    for key in (settings.NO_MODEL_FALLBACK, settings.MODEL_SWITCH, settings.FAILOVER_AFTER):
        control._apply("reset", key, None)


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_what_the_screens_say():
    result = subprocess.run(["node", str(Path(__file__).with_name("ui_screens_1916.mjs"))], capture_output=True, text=True, timeout=120,
                            encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("held", list(HOLDS.values()), ids=list(HOLDS))
def test_turning_the_switch_on_undoes_whatever_held_the_list(clean_lanes, held):
    """``control._release_fallback``, through the page's own request."""
    for key, value in held.items():
        assert control._apply("set", key, value)[0]
    lanes.set_no_fallback(HEAD, True)
    assert settings.switching_off() and lanes.pinned(HEAD)
    ok, _said = control._lanes("no_fallback", {"model": HEAD, "on": False, "release": True})
    assert ok and not settings.switching_off() and not lanes.pinned(HEAD)


def test_turning_it_off_or_a_rows_own_mark_touches_no_setting(clean_lanes):
    control._apply("set", settings.MODEL_SWITCH, "never")
    assert control._lanes("no_fallback", {"model": HEAD, "on": True, "release": False})[0]
    assert control._lanes("no_fallback", {"model": "gemini:gemini-3.7-flash", "on": False})[0]
    assert settings.text_value(settings.MODEL_SWITCH) == "never", "only the list's own switch undoes a setting"


def test_every_switch_of_the_main_list_is_the_same_one():
    for name in ("LanesEditor", "ChipLanes", "KameChipPopover"):
        assert "switchMainFallback(snap)" in body(name), name
    assert "release: off" in body("switchMainFallback")


def test_the_presets_are_one_line_until_clicked_and_lead_to_creating_one():
    menu = body("PresetMenu")
    assert "const [open, setOpen] = useState(false)" in menu, "folded each time the menu opens"
    assert menu.index("setOpen(!open)") < menu.index("h(PresetRows,") < menu.index("'+ Create a preset'")
    assert "onClick: openNewPreset" in menu
    opened = body("openNewPreset")
    assert "$tab.set('fallback')" in opened and "$newPreset.set(true)" in opened
    assert "getElementById('kame-new-preset')" in body("PresetsCard") and "id: 'kame-new-preset'" in body("PresetsCard")


def test_the_fallback_tab_shows_the_list_then_the_presets_then_the_fine_settings():
    cards = body("settingCards")
    assert cards.index("...fallbackListsCards()") < cards.index("h(PresetsCard,") < cards.index("When your model cannot answer")


def test_the_settings_tab_puts_the_settings_before_what_clears_or_resets():
    page = body("SettingsPage")
    assert page.index("key: 'toolbar'") < page.index("...settingCards(") < page.index("title: 'Maintenance'")
    top = page[page.index("key: 'toolbar'"):page.index("...settingCards(")]
    assert "'Refresh'" in top and "Clear pool" not in top and "Reset to defaults" not in top


def test_a_settings_long_text_is_behind_its_i():
    shell = body("SettingShell")
    assert "const details = why || (quick && !compact)" in shell
    assert "!quick && !why ? h('p'" in shell, "one short sentence until it is asked for"


def test_the_lists_warnings_are_on_the_screen_again():
    """Drawn since 1.8.2.7 by a card that 1.9.0.9 stopped drawing: a model the provider does not know was said nowhere."""
    assert "snap.fallback?.warning, ...(snap.fallback?.missing ?? [])" in body("LanesEditor")
    assert "function FallbackList" not in SOURCE


def test_in_a_narrow_window_a_row_wraps_instead_of_cutting_the_models_name():
    assert "'flex flex-wrap items-center gap-2', key: 'row'" in body("HeadRow")
    assert "'flex flex-wrap items-center gap-2', key: `${index}`" in body("LaneRows")


def test_a_link_far_down_the_page_opens_the_other_tab_from_its_top():
    page = body("KamePage")
    assert "document.getElementById('kame-tabs')?.scrollIntoView?.({ block: 'nearest' })" in page and "id: 'kame-tabs'" in page
    assert "document.activeElement?.id !== 'kame-new-preset'" in page, "the menu's \"+ Create a preset\" keeps its field in sight"


def test_no_text_is_painted_with_a_see_through_colour():
    """His Hermes, 2026-12-24 13:05: after a move in the fallback list, Save was a white box without its word. Hermes' fills
    (``--ui-bg-primary`` to ``-quinary``) are washes, 90 % transparent; only ``--ui-bg-elevated`` is a whole colour."""
    source = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")
    assert not re.findall(r"text-\(--ui-bg-(?:primary|secondary|tertiary|quaternary|quinary)\)", source)
    assert "bg-(--ui-text-primary) text-(--ui-bg-elevated)" in source
    assert ".text-\\\\(--ui-bg-elevated\\\\){color:var(--ui-bg-elevated)}" in source, "Hermes has no such class of its own"


def test_a_saved_list_never_jumps_back_to_the_old_order():
    """Same minute: after Save the old order came back for the second or two Hermes takes to write it, as if nothing was saved.
    The rows sent stay on screen while that very request is out; a refusal shows what is really saved."""
    rows = body("LaneRows")
    assert "const waiting = sent?.id && pending?.id === sent.id ? sent.rows : null" in rows
    assert "const shown = rows ?? waiting ?? savedText" in rows
    assert "setSent({ id: $pending.get()?.id, rows: next })" in rows


# -- owner point 281 (2026-12-24): Fallback is on or off; the wait belongs to "Wait for the first token" ------------------

def test_fallback_is_no_row_of_the_page_and_an_older_value_is_still_read(clean_lanes):
    """It was "Automatic / Set time / Never", and a set time had worked as Automatic since 1.9.0.7."""
    shown = {row["key"] for row in settings.describe_all()}
    assert not {settings.MODEL_SWITCH, settings.FAILOVER_AFTER} & shown and settings.FIRST_TOKEN_WAIT in shown
    assert "model_switch" not in body("QuickControls") and "failover_after_seconds" not in body("QuickControls")
    ok, _said = control._apply("set", settings.MODEL_SWITCH, "timed")
    assert ok and settings.effective(settings.MODEL_SWITCH) == "timed", "an older configuration still loads"


@pytest.mark.parametrize("held", list(HOLDS.values()), ids=list(HOLDS))
def test_the_page_is_told_when_a_setting_holds_the_list(clean_lanes, held):
    for key, value in held.items():
        assert control._apply("set", key, value)[0]
    assert state._fallback_view([])["held"] is True
    control._lanes("no_fallback", {"model": HEAD, "on": False, "release": True})
    assert state._fallback_view([])["held"] is False


# -- seen in his real Hermes 1.1.0, a half-screen window, 2026-12-24 13:35 to 13:44 ------------------------------------

def test_the_small_menu_is_never_higher_than_the_room_it_opened_in():
    """In a new chat (composer in the middle) it opened below the chip and its end was cut: its height was counted from the
    chip's top, not from the side Radix had chosen."""
    menu = body("KameChipPopover")
    assert "maxHeight: `var(--radix-popover-content-available-height, ${place.maxHeight}px)`" in menu


def test_a_setting_of_the_fallback_tab_keeps_its_name_whole_and_its_i_beside_the_sentence():
    row = body("SettingShell").split("if (row) {", 1)[1].split("return h(\n    'div',", 1)[0]
    assert "whiteSpace: 'nowrap'" in row and "w-56" not in row
    line = row.split("key: 'line'", 1)[1].split("why\n", 1)[0]
    assert "settingLine(setting)" in line and "about" in line
