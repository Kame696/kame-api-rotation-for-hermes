"""1.9.0.9 (decisions/0009): the lanes on Hermes' screens (``tests/ui_lanes_1909.mjs``, skipped without node), and the
page registering its three new SDK slots only where the Desktop has them."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this machine")
def test_the_lane_pieces_say_what_the_snapshot_holds():
    script = Path(__file__).with_name("ui_lanes_1909.mjs")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_new_slots_are_registered_only_where_the_desktop_has_them():
    assert "sdk.COMPOSER_AREAS?.actions" in SOURCE and "sdk.COMPOSER_AREAS?.modelPill" in SOURCE
    assert "sdk.MODEL_MENU_ROW_AREA" in SOURCE
    assert "...(composerActions ? [" in SOURCE and "...(pillArea ? [" in SOURCE and "...(menuRowArea ? [" in SOURCE


def test_the_page_edits_through_the_lanes_action_only():
    for op in ("main_list", "set_secondary", "no_fallback", "apply_preset", "save_preset", "delete_preset", "undo_secondary"):
        assert f"request('lanes', '{op}'" in SOURCE, op


def test_the_fallback_tab_reads_as_agent_zeros():
    """Owner point 93 (2026-12-07): both ports' Fallback models tab in one order - the fallback settings first (with
    the advanced switch), then a "Fallback models" card that shows one lane at a time: Main model | Auxiliary models
    (Hermes' own name, its Settings > Models), as Agent Zero's Main model | Utility model."""
    # Owner point 94 (2026-12-07) replaced the 1.9.0.9 draft layout with the approved mockup
    # (audit/2026-12-07-ui-review-mockups/hermes.png): preset at the top, one line per setting, the list once.
    cards = SOURCE.split("function settingCards(", 1)[1].split("\nfunction ", 1)[0]
    assert "h(LanesEditor" not in cards, "the lists are no longer inside the settings card"
    # Owner points 276 and 279 (2026-12-24): the presets are a card of their own, below the list they save.
    assert cards.index("...fallbackListsCards()") < cards.index("h(PresetsCard,")
    assert "Advanced (${folded}) ▸" in cards
    lists = SOURCE.split("function fallbackListsCards(", 1)[1].split("\nfunction ", 1)[0]
    assert "Card({ key: 'fallback-models' }, h(LanesEditor" in lists
    editor = SOURCE.split("function LanesEditor(", 1)[1].split("\nfunction ", 1)[0]
    assert "segment('main', 'Main model'," in editor and "segment('auxiliary', 'Auxiliary models'," in editor
    assert editor.index("'lane-switch'") < editor.index("            'Fallback',\n") < editor.index("kame-lane-main")


def test_the_overview_card_says_lanes_once():
    """Seen in the rendered overview (2026-12-07): the card's "Lanes" title and the block's own heading, twice."""
    assert "Card({ key: 'lanes', title: 'Lanes' }, h(ChipLanes, { snap, titled: false }))" in SOURCE
    assert "titled ? h('h3'" in SOURCE
