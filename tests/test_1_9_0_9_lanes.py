"""1.9.0.9 (decisions/0009, RULES P17): one lane per role.

The owner's order (2026-12-07): a background task never uses the main model or the main list unless the user wrote
them in that task's own list. In Hermes a task with a model of its own (``auxiliary.<task>``) is a lane of its own:
it walks [its model] + the list KAME keeps for it (``lanes.json``); a task left on "auto" follows the main lane (Hermes
runs it on the main model, as before). Both lanes share the facts of a model:key (one ledger), so a model the user put
in two lists keeps H10's sharing rule. The per-model "no fallback" keeps a reply on its model (its keys still rotate).

The owner's config shape: hydrogen, 3.8, 3.7, 3.6, 3.5 for the chat; titles, vision and compression pinned to
gemini-3.5-flash-lite. Fake time where the job waits. No Hermes, no network."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import test_1_9_0_7_aux_buckets as B
from tests.test_1_9_0_7_aux_buckets import CHAT, LITE, Job, _spare, _stream, fake, real  # noqa: F401
from tests.test_1_9_0_7_walk_stream import Owner

R = B.R
transport = B.transport
lanes = importlib.import_module(f"{R.PACKAGE}.lanes")
OFF = "gemini-2.5-flash-lite"


@pytest.fixture(autouse=True)
def clean_lanes():
    lanes.forget()
    yield
    lanes.forget()


def _models(call):
    return {m for _t, m, _k in call.asked}


def test_a_title_walks_its_own_list_never_the_chat_list(fake):
    t, clock = fake
    ok, _ = lanes.set_secondary("title_generation", [f"gemini/{OFF}"])
    assert ok
    call = Job(LITE, "title_generation", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out) == f"{OFF} here", "its own list answered"
    assert _models(call) <= {LITE, OFF} and not (_models(call) & CHAT), call.asked


def test_an_important_job_with_no_list_of_its_own_stays_on_its_model_even_with_the_chat_list_free(fake, monkeypatch):
    """Before 1.9.0.9 a vision call walked the chat's list while those buckets had half their day (H10); the owner's
    order removes that walk: no list of its own, no other model."""
    t, clock = fake
    _spare(t, monkeypatch, 0.9)
    call = Job(LITE, "vision", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert err, "the job stops inside its own budget"
    assert _models(call) == {LITE}, call.asked


def test_hermes_hop_of_an_important_job_onto_the_main_model_is_stopped_before_any_request(fake):
    t, clock = fake
    call = Job("gemini-4-hydrogen", "vision", lambda model, n: ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert err and isinstance(err[0], transport.KameAuxStopped), (out, err)
    assert call.asked == [], "the main model is not in vision's lane"


def test_hermes_hop_onto_a_model_of_the_jobs_own_list_is_sent(fake):
    t, clock = fake
    lanes.set_secondary("vision", [f"gemini/{OFF}"])
    call = Job(OFF, "vision", lambda model, n: ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out) == f"{OFF} here"


def test_a_chat_model_the_user_put_in_a_jobs_list_is_shared_while_its_day_is_long(fake, monkeypatch):
    t, clock = fake
    lanes.set_secondary("vision", ["gemini/gemini-3.6-flash", "gemini/gemini-3.5-flash"])
    _spare(t, monkeypatch, 0.6)
    call = Job(LITE, "vision", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out).split(" ")[0] in {"gemini-3.6-flash", "gemini-3.5-flash"}
    assert not ({"gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash"} & _models(call)), call.asked


def test_a_chat_model_in_a_jobs_list_is_left_alone_while_its_day_is_short(fake, monkeypatch):
    t, clock = fake
    lanes.set_secondary("vision", ["gemini/gemini-3.6-flash"])
    _spare(t, monkeypatch, 0.3)
    call = Job(LITE, "vision", lambda model, n: ("503",) if model == LITE else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert err
    assert _models(call) == {LITE}, call.asked


def test_a_task_on_auto_follows_the_main_lane(fake, tmp_path):
    """No ``auxiliary`` block: Hermes runs the title on the main model, and a busy main model's free sibling answers
    it (1.9.0.6's walk, kept)."""
    t, clock = fake
    (tmp_path / "config.yaml").write_text(B.OWNER, encoding="utf-8")
    B.chain_mod.forget()
    call = Job("gemini-3.8-flash", "title_generation",
               lambda model, n: ("503",) if model == "gemini-3.8-flash" else ("fast", 0.0), clock)
    out, err = _stream(t, call)
    assert not err, err
    assert R.shown(out).split(" ")[0] in CHAT - {"gemini-3.8-flash"}


def test_the_chat_never_walks_a_jobs_list(real):
    t = real
    lanes.set_secondary("vision", [f"gemini/{OFF}"])
    assert OFF not in " ".join(B.chain_mod.ladder("gemini:gemini-4-hydrogen"))
    assert B.chain_mod.ladder(f"gemini:{LITE}", lane="vision") == [f"gemini:{LITE}", f"gemini:{OFF}"]


def test_a_model_marked_no_fallback_stays_on_its_keys(real):
    t = real
    lanes.set_no_fallback("gemini:gemini-4-hydrogen", True)
    script = {m: ("fast", 0.0) for m in CHAT}
    script[("gemini-4-hydrogen", B.KEYS[0])] = ("503",)
    call = Owner(script)
    out, err = _stream(t, call)
    assert not err, err
    assert _models(call) == {"gemini-4-hydrogen"}, call.asked
    assert len({k for _t, _m, k in call.asked}) >= 2 or call.asked[0][2] != B.KEYS[0], "its keys still rotate"
    walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")
    assert walk_mod._stays("gemini:gemini-4-hydrogen") and not walk_mod._stays("gemini:gemini-3.8-flash")
    lanes.set_no_fallback("gemini:gemini-4-hydrogen", False)
    assert not walk_mod._stays("gemini:gemini-4-hydrogen")


def test_clearing_a_jobs_list_keeps_it_for_undo():
    lanes.set_secondary("vision", [f"gemini/{OFF}"])
    lanes.clear_secondary("vision")
    assert lanes.secondary_list("vision") == []
    ok, _ = lanes.undo_secondary("vision")
    assert ok and lanes.secondary_list("vision") == [f"gemini:{OFF}"]


class _HermesConfig:
    def __init__(self, cfg):
        self.cfg = cfg
        self.saved = 0

    def load_config(self):
        return __import__("copy").deepcopy(self.cfg)

    def save_config(self, cfg):
        self.cfg = cfg
        self.saved += 1


def test_the_main_list_is_written_in_hermes_config_and_never_over_a_newer_one(monkeypatch):
    host = _HermesConfig({"fallback_providers": [{"provider": "gemini", "model": "gemini-3.8-flash", "api_mode": "x"}],
                          "fallback_model": {"provider": "gemini", "model": "gemini-3.5-flash"}})
    monkeypatch.setitem(sys.modules, "hermes_cli", SimpleNamespace(config=host))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", host)
    seen = lanes.main_list()
    assert [lanes.identity(r) for r in seen] == ["gemini:gemini-3.8-flash", "gemini:gemini-3.5-flash"]
    ok, _msg, now = lanes.set_main_list(["gemini/gemini-3.5-flash", "gemini/gemini-3.8-flash"], seen=seen)
    assert ok and host.saved == 1
    assert [r["model"] for r in host.cfg["fallback_providers"]] == ["gemini-3.5-flash", "gemini-3.8-flash"]
    assert "fallback_model" not in host.cfg
    assert host.cfg["fallback_providers"][1].get("api_mode") == "x", "Hermes' own keys of an entry are kept"
    ok, msg, now = lanes.set_main_list(["gemini/gemini-3.7-flash"], seen=seen)     # the page showed an old list
    assert not ok and host.saved == 1 and "changed" in msg
    assert [r["model"] for r in now] == ["gemini-3.5-flash", "gemini-3.8-flash"]


class _ModelSwitch:
    """Hermes' own ``hermes_cli.model_switch``, as ``/model --global`` uses it: resolve, then write config.yaml."""

    def __init__(self, ok=True):
        self.ok, self.asked, self.persisted = ok, [], []

    def switch_model(self, **kw):
        self.asked.append(kw)
        return SimpleNamespace(success=self.ok, new_model=kw["raw_input"], target_provider=kw["explicit_provider"],
                               error_message="" if self.ok else "model not found")

    def persist_model_selection(self, result, config_path=None):
        self.persisted.append((result.target_provider, result.new_model))


def _fake_hermes(monkeypatch, ms, cfg=None):
    host = _HermesConfig(cfg or {"model": {"default": "gemini-4-hydrogen", "provider": "gemini"}, "fallback_providers": []})
    monkeypatch.setitem(sys.modules, "hermes_cli", SimpleNamespace(config=host, model_switch=ms))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", host)
    monkeypatch.setitem(sys.modules, "hermes_cli.model_switch", ms)
    return host


def test_row_zero_changes_hermes_main_model_as_model_global_does(monkeypatch):
    """Owner point 90 (2026-12-07): row 0 is Hermes' own main model. Hermes refuses a model write through
    ``config.set`` (``use_session_mutation_model``, read in his installed v0.23.5), so it is changed as
    ``/model <m> --provider <p> --global`` changes it: switch_model with is_global, then persist_model_selection."""
    ms = _ModelSwitch()
    _fake_hermes(monkeypatch, ms)
    ok, msg = lanes.set_main_model("gemini-3.8-flash", "gemini")
    assert ok and "gemini/gemini-3.8-flash is your main model now" in msg
    asked = ms.asked[0]
    assert asked["is_global"] is True and asked["explicit_provider"] == "gemini"
    assert asked["current_model"] == "gemini-4-hydrogen" and asked["current_provider"] == "gemini"
    assert ms.persisted == [("gemini", "gemini-3.8-flash")]
    # a pick Hermes refuses is not written, and a bad shape never reaches Hermes
    bad = _ModelSwitch(ok=False)
    _fake_hermes(monkeypatch, bad)
    ok, msg = lanes.set_main_model("gemini-9", "gemini")
    assert not ok and "model not found" in msg and bad.persisted == []
    ok, _ = lanes.set_main_model("--global", "gemini")
    assert not ok and len(bad.asked) == 1


def test_a_preset_moves_hermes_main_model_too(monkeypatch):
    """Seen 2026-12-07: a preset's model went through ``config.set``, which Hermes refuses for a model; the model never
    moved (1.9.0.9's own code, caught before release). It goes through the backend now, with the preset's lists."""
    ms = _ModelSwitch()
    host = _fake_hermes(monkeypatch, ms)
    preset = {"model": {"model": "gemini-3.8-flash", "provider": "gemini"}, "fallbacks": ["gemini/gemini-3.7-flash"],
              "secondary": {}}
    assert lanes.save_preset("Daily", preset)[0]
    ok, msg = lanes.apply_preset("Daily")
    assert ok, msg
    assert ms.persisted == [("gemini", "gemini-3.8-flash")]
    assert [r["model"] for r in host.cfg["fallback_providers"]] == ["gemini-3.7-flash"]
    page = (Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation" / "desktop" / "plugin.js").read_text(encoding="utf-8")
    assert "request('lanes', 'main_model'" in page
    assert "host.request('config.set', params)" not in page and "--session` })" not in page.split("async function applyPreset", 1)[1][:600]


def test_the_panel_edits_a_jobs_list_through_the_control_file(real):
    control = importlib.import_module(f"{R.PACKAGE}.control")
    ok, detail = control._apply("lanes", "set_secondary", {"task": "vision", "rows": [f"gemini/{OFF}"]})
    assert ok, detail
    assert lanes.secondary_list("vision") == [f"gemini:{OFF}"]
    ok, _ = control._apply("lanes", "no_fallback", {"model": "gemini:gemini-4-hydrogen", "on": True})
    assert ok and lanes.pinned("gemini:gemini-4-hydrogen")
    ok, detail = control._apply("lanes", "rename_everything", {})
    assert not ok
    view = lanes.view()
    vision = next(r for r in view["secondary"] if r["task"] == "vision")
    assert vision["model"] == LITE and [r["model"] for r in vision["list"]] == [OFF]
    assert [r["model"] for r in view["main"]][:1] == ["gemini-3.8-flash"], "the main list as Hermes has it"
    assert view["no_fallback"] == ["gemini:gemini-4-hydrogen"]


def test_a_task_set_back_to_auto_loses_its_list_and_keeps_it_for_undo(real, tmp_path):
    lanes.set_secondary("title_generation", [f"gemini/{OFF}"])
    (tmp_path / "config.yaml").write_text(B.OWNER + "auxiliary:\n  title_generation:\n    provider: auto\n    model: ''\n",
                                         encoding="utf-8")
    B.chain_mod.forget()
    view = lanes.view()
    title = next(r for r in view["secondary"] if r["task"] == "title_generation")
    assert title["default"] and title["list"] == [] and title["undo"], title
    assert lanes.secondary_list("title_generation") == []
