"""1.9.0.7 (hermes/STATE item 3): Hermes v0.23.5 moved its Gemini adapter, and the paragraphs it appends to a
provider's error, from ``agent/gemini_native_adapter.py`` to ``plugins/model-providers/google/native_adapter.py``.

``host_text`` imported only the old module, so the installed plugin ran on its fallback openings (``/kame`` said
``fallback``): stripping still worked because both openings still match, one Hermes reword away from benching keys
for a day on the host's own "/day" words again. A bundled provider plugin loads as ``plugins.model_providers.<dir>``
(``providers/__init__.py`` ``_import_plugin_dir`` at the installed commit a428f534; Hermes' own tests import the
adapter by that name), so the blocks are read there too. The host side is ``tools/host_gemini_contracts.py``
(``guidance_separation``), run against the installed source by the host gates."""
from __future__ import annotations

import importlib
import sys
import types

import pytest

from tests import test_1_8_2_5_stream_race as R

host_text = importlib.import_module(f"{R.PACKAGE}.host_text")
OLD = "agent.gemini_native_adapter"
NEW = "plugins.model_providers.google.native_adapter"
FREE = ("\n\nYour Google API key is on the free tier, which caps you at a few hundred requests/day for Gemini "
        "Flash models (the moved adapter's paragraph).")
STANDARD = "\n\nGoogle Gemini rejected this API key's type (the moved adapter's paragraph)."


@pytest.fixture()
def fresh(monkeypatch):
    monkeypatch.setattr(host_text, "_resolved", False)
    monkeypatch.setattr(host_text, "_cache", [])
    monkeypatch.setattr(host_text, "_source", "")
    for name in (OLD, NEW):
        monkeypatch.delitem(sys.modules, name, raising=False)
    yield monkeypatch
    host_text._resolved = False


def test_the_moved_adapters_paragraphs_are_read_where_hermes_loads_them(fresh):
    adapter = types.ModuleType(NEW)
    adapter._FREE_TIER_GUIDANCE, adapter._STANDARD_KEY_GUIDANCE = FREE, STANDARD
    fresh.setitem(sys.modules, NEW, adapter)
    assert host_text.guidance_source() == "host:2"
    blocks = host_text.guidance_blocks()
    assert FREE in blocks and STANDARD in blocks
    said = "429 Quota exceeded for generate_content_free_tier_requests. Please retry in 7s." + FREE
    assert host_text.without_advice(said).strip() == "429 Quota exceeded for generate_content_free_tier_requests. " \
                                                     "Please retry in 7s."


def test_an_older_hermes_is_still_read_at_the_old_place(fresh):
    adapter = types.ModuleType(OLD)
    adapter._FREE_TIER_GUIDANCE, adapter._STANDARD_KEY_GUIDANCE = FREE, STANDARD
    fresh.setitem(sys.modules, OLD, adapter)
    assert host_text.guidance_source() == "host:2"


def test_with_neither_module_loaded_the_openings_are_the_floor(fresh):
    assert host_text.guidance_source() == "fallback"
    assert list(host_text.guidance_blocks()) == list(host_text._FALLBACK_BLOCKS)
