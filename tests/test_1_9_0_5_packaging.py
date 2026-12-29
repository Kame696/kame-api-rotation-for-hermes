"""1.9.0.5 (A5, H) - one package ships; the version and the words agree everywhere."""
from __future__ import annotations

import importlib.util
import re
import zipfile

from tests.h1905 import ROOT, PLUGIN_DIR

VERSION = "1.9.1.8"  # the current version (this file pins the packaging rules since 1.9.0.5)
DESCRIPTION = ("Rotates many API keys per provider so rate limits and quota errors never stop your agent: the "
               "healthiest key for every call, the next model when one is busy, and a live line in the chat "
               "showing what it did.")


def _packager():
    spec = importlib.util.spec_from_file_location("kame_packager_1905", ROOT / "tools" / "package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_build_ships_the_rotation_plugin_and_its_companion():
    # 1.9.1.4: on Hermes 1.0 Gemini is rotated by the companion again (public names only), so the zip carries both.
    pk = _packager()
    assert [p.name for p in pk.SOURCES] == ["hermes-kame-api-rotation", "hermes-kame-provider"]
    assert list(pk.OPTIONAL) == []
    companion = (ROOT / "hermes-kame-provider" / "plugin.yaml").read_text(encoding="utf-8")
    assert re.search(rf'^version: "{re.escape(VERSION)}"$', companion, re.M)
    assert (ROOT / "hermes-kame-bridge" / "plugin.yaml").exists()        # kept in the repo, not shipped


def test_no_all_in_one_archive_is_built():
    assert not hasattr(_packager(), "build_all_in_one")


def test_the_version_is_the_same_everywhere():
    manifest = (PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
    assert re.search(rf'^version: "{re.escape(VERSION)}"$', manifest, re.M)
    core = (PLUGIN_DIR / "core" / "__init__.py").read_text(encoding="utf-8")
    assert f'__version__ = "{VERSION}"' in core
    assert f"badge/version-{VERSION}-blue" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"## [{VERSION}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_the_description_is_the_planned_sentence():
    manifest = (PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
    assert f'description: "{DESCRIPTION}"' in manifest


def test_the_catalog_entry_is_one_entry_with_the_same_words():
    entry = ROOT / "deliverables" / VERSION / "catalog-entry.yaml"
    if not entry.is_file():
        import pytest
        pytest.skip("the catalog entry draft lives in the development tree only")
    text = entry.read_text(encoding="utf-8")
    assert len(re.findall(r"^name:", text, re.M)) == 1 and "hermes-kame-provider" not in text
    assert f'description: "{DESCRIPTION}"' in text
    assert f'version: "{VERSION}"' in text
    assert re.search(r"^sha: (TBD-at-release|[0-9a-f]{40})$", text, re.M)   # filled at release time


def test_the_readme_has_the_keys_tutorial_in_the_panels_words():
    # the README is one short page since 2026-12-27; its older parts are, word for word, in these two
    readme = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "DETAILS.md", "HISTORY.md"))
    panel = (PLUGIN_DIR / "desktop" / "plugin.js").read_text(encoding="utf-8")
    assert "What's new in 1.9.0.5" in readme
    for words in ("Paste all your keys, separated by commas, into the key field of that provider in Hermes settings.",
                  "API Rotation checks them."):
        assert words in readme and words in panel
