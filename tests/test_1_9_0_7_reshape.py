"""1.9.0.7 H3: the request for each model (``core/reshape.py``), on fake profiles. The same against Hermes' own
profiles and ``build_kwargs`` is ``test_1_9_0_7_reshape_host.py``."""
from __future__ import annotations

import copy
import importlib

from tests import test_1_8_2_5_stream_race as R

reshape = importlib.import_module(f"{R.PACKAGE}.core.reshape")
Spot = reshape.Spot

NATIVE = "https://generativelanguage.googleapis.com/v1beta"
H = Spot("gemini:gemini-4-hydrogen", "gemini", "gemini-4-hydrogen", NATIVE)
M36 = Spot("gemini:gemini-3.6-flash", "gemini", "gemini-3.6-flash", NATIVE)
OTHER = Spot("nvidia:z-ai/glm-5.3", "nvidia", "z-ai/glm-5.3", "https://integrate.api.nvidia.com/v1")


class FakeGemini:
    base_url = NATIVE

    def build_extra_body(self, *, session_id=None, **context):
        model = context.get("model")
        level = "high" if model == "gemini-4-hydrogen" else "low"
        body = {"thinking_config": {"thinking_level": level}}
        if model == "gemini-4-hydrogen":
            body["max_output_tokens"] = 65536                    # only hydrogen's build has it
        return body

    def build_api_kwargs_extras(self, *, reasoning_config=None, **context):
        top = {"hydrogen_only": 1} if context.get("model") == "gemini-4-hydrogen" else {"flash_only": 2}
        return {}, top

    def get_max_tokens(self, model):
        return None


class FakeNvidia:
    base_url = "https://integrate.api.nvidia.com/v1"

    def get_max_tokens(self, model):
        return 16384


PROFILES = {"gemini": FakeGemini(), "nvidia": FakeNvidia()}


def profiles(name):
    return PROFILES.get(name)


def reasoning(model):
    return {"enabled": True, "effort": "medium"}


HOME_KWARGS = {
    "model": "gemini-4-hydrogen",
    "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "oi"}],
    "tools": [{"type": "function", "function": {"name": "terminal", "parameters": {}}}],
    "timeout": 180.0,
    "hydrogen_only": 1,
    "user_override": "kept",
    "extra_body": {"thinking_config": {"thinking_level": "high"}, "max_output_tokens": 65536},
}


def test_same_profile_sets_the_model_and_rebuilds_the_profiles_parts():
    original = copy.deepcopy(HOME_KWARGS)
    out = reshape.for_entry(HOME_KWARGS, H, M36, profiles=profiles, reasoning=reasoning)
    assert HOME_KWARGS == original, "Hermes' own dict is never changed"
    assert out["model"] == "gemini-3.6-flash"
    assert out["extra_body"] == {"thinking_config": {"thinking_level": "low"}}, "hydrogen's keys out, 3.6's in"
    assert "hydrogen_only" not in out and out["flash_only"] == 2
    assert out["messages"] == HOME_KWARGS["messages"] and out["tools"] == HOME_KWARGS["tools"]
    assert out["timeout"] == 180.0 and out["user_override"] == "kept", "what Hermes added itself stays"


def test_native_gemini_keeps_only_the_keys_it_reads():
    kwargs = dict(HOME_KWARGS, extra_body={"thinking_config": {"thinking_level": "high"}, "tags": ["x"]})
    out = reshape.for_entry(kwargs, H, M36, profiles=profiles, reasoning=reasoning)
    assert set(out["extra_body"]) <= set(reshape.NATIVE_GEMINI_BODY)


def test_a_seam_that_fails_changes_the_model_alone():
    def broken(name):
        raise RuntimeError("no profiles")
    out = reshape.for_entry(HOME_KWARGS, H, M36, profiles=broken, reasoning=reasoning)
    assert out == dict(HOME_KWARGS, model="gemini-3.6-flash")


def test_the_same_entry_is_the_request_as_hermes_built_it():
    assert reshape.for_entry(HOME_KWARGS, H, H, profiles=profiles, reasoning=reasoning) == HOME_KWARGS


def test_another_profile_is_built_by_hermes_own_build_kwargs():
    seen = {}

    def build(**params):
        seen.update(params)
        return {"model": params["model"], "messages": params["messages"], "tools": params["tools"],
                "extra_body": {"nvidia": True}}
    kwargs = dict(HOME_KWARGS, stream=True)
    out = reshape.for_entry(kwargs, H, OTHER, profiles=profiles, reasoning=reasoning, build=build)
    assert seen["provider_profile"] is PROFILES["nvidia"]
    assert seen["base_url"] == OTHER.base_url and seen["model"] == "z-ai/glm-5.3"
    assert seen["messages"] == HOME_KWARGS["messages"] and seen["timeout"] == 180.0
    assert out["extra_body"] == {"nvidia": True} and out["stream"] is True
    assert "max_tokens" not in out, "Hermes' build applies the profile's max tokens itself (profile_max)"
    assert "hydrogen_only" not in out and "thinking_config" not in out.get("extra_body", {})


def test_another_profile_that_cannot_be_built_is_foreign():
    def build(**params):
        raise TypeError("build_kwargs() missing a parameter KAME does not hold")
    assert reshape.for_entry(HOME_KWARGS, H, OTHER, profiles=profiles, reasoning=reasoning, build=build) is None
    assert reshape.for_entry(HOME_KWARGS, H, Spot("x:y", "x", "y"), profiles=profiles, reasoning=reasoning,
                             build=lambda **p: {}) is None, "no profile: foreign"


def test_a_responses_or_messages_call_serves_same_profile_entries_only():
    h = Spot(H.entry, "gemini", H.model, NATIVE, wire="codex_responses")
    m = Spot(M36.entry, "gemini", M36.model, NATIVE, wire="codex_responses")
    o = Spot(OTHER.entry, "nvidia", OTHER.model, OTHER.base_url, wire="codex_responses")
    assert reshape.for_entry(HOME_KWARGS, h, m, profiles=profiles, reasoning=reasoning)["model"] == M36.model
    assert reshape.for_entry(HOME_KWARGS, h, o, profiles=profiles, reasoning=reasoning, build=lambda **p: {}) is None


def test_the_lock_domain_is_the_endpoint_host():
    assert reshape.domain_of(NATIVE) == "generativelanguage.googleapis.com"
    assert reshape.domain_of("", "gemini") == "generativelanguage.googleapis.com"
    assert reshape.domain_of(OTHER.base_url) == "integrate.api.nvidia.com"


def test_it_never_raises():
    assert reshape.for_entry(None, H, M36, profiles=profiles, reasoning=reasoning) is not None
    assert reshape.for_entry(object(), H, OTHER, profiles=profiles, reasoning=reasoning) is None
