"""1.9.0.9 (owner, 2026-12-12): KAME's page spells its name out, and the mini menu has a small gear that opens the
page on its first tab, Overview. The sidebar keeps the short name."""
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")


def test_the_page_heading_is_the_full_name():
    assert "const PAGE_TITLE = 'Key-Aware Management Engine - API Rotation'" in SOURCE
    assert "key: 'name' }, PAGE_TITLE)" in SOURCE
    # the sidebar and the plugin list keep the short name
    assert "label: PRODUCT, path: ROUTE" in SOURCE
    assert "const PRODUCT = 'KAME API Rotation'" in SOURCE


def test_the_menu_gear_opens_the_overview_tab():
    start = SOURCE.index("className: 'kame-gear ")
    click = SOURCE[start:start + 600]
    assert "$tab.set('overview')" in click
    assert "host.navigate(ROUTE)" in click
    assert "$chipOpen.set(false)" in click
    assert "gear: 'Open API Rotation (Overview)'" in SOURCE
