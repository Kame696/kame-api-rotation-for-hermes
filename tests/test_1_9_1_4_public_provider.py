"""1.9.1.4: Gemini of the Hermes home rotated with Hermes' public names only, checked in a real Hermes.

The catalog review (PR 168809, 2026-12-15) asked API Rotation to stop using ``providers._home_layer`` and
``providers._REGISTRATION_TARGET``. The companion ``hermes-kame-provider`` (a model-provider plugin of the home,
installed beside ``google``) now takes the home's profiles inside Hermes' own scan; the main plugin only reports.
These run ``tests/h1914_host_home_gemini.py`` in Hermes' venv against its source, with a stand-in google plugin.
"""
from __future__ import annotations

import pytest

from tests import h1905
from tests.h1905 import needs_host


@needs_host
class TestInARealHermes:
    @pytest.fixture(scope="class")
    def both(self, tmp_path_factory):
        home = h1905.make_home(tmp_path_factory.mktemp("kame1914a"), "home", plugin=True)
        return h1905.run_host("h1914_host_home_gemini.py", home, "1")

    @pytest.fixture(scope="class")
    def alone(self, tmp_path_factory):
        home = h1905.make_home(tmp_path_factory.mktemp("kame1914b"), "home", plugin=True)
        return h1905.run_host("h1914_host_home_gemini.py", home, "0")

    def test_with_the_companion_gemini_asks_kame(self, both):
        assert both["profile_class"] == "KameGeminiProfile"
        assert both["provider_source"] == "user"
        assert both["status"]["home"] == ["gemini"] and both["status"]["not_rotated"] == []
        assert both["problems"] == []
        assert both["ensure"] == []

    def test_without_rotation_keys_the_plugins_own_client_still_answers(self, both):
        assert both["client_native_untouched"] is True

    def test_without_the_companion_gemini_is_hermes_own_and_said_so(self, alone):
        assert alone["profile_class"] == "GeminiProfile"
        assert alone["status"]["not_rotated"] == ["gemini"]
        assert any("NOT rotated" in text and "hermes-kame-provider" in text for text in alone["problems"])

    def test_the_bundled_providers_are_rotated_either_way(self, both, alone):
        for result in (both, alone):
            assert "openrouter" in result["status"]["installed"]
