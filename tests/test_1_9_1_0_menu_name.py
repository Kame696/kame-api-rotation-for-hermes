"""1.9.1.0 (owner point 114, 2026-12-13): the menu button in Hermes' left sidebar says only "API Rotation";
the page it opens spells the name out (Key-Aware Management Engine - API Rotation)."""
import re
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")


def test_the_sidebar_button_says_only_api_rotation():
    nav = re.search(r"area: SIDEBAR_NAV_AREA,.*?data: \{([^}]*)\}", SOURCE, re.S).group(1)
    assert "label: NAME" in nav
    assert "const NAME = 'API Rotation'" in SOURCE


def test_the_page_keeps_the_full_name():
    assert "const PAGE_TITLE = 'Key-Aware Management Engine - API Rotation'" in SOURCE
