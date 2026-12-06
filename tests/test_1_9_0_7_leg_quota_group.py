"""1.9.0.7: a leg on the same model never goes to a key of the open leg's quota group (1.8.2.4's promise, kept).

1.8.2.4 (``key_quota_groups``): a backup never goes to a key the user grouped with the primary's project, because it
shares that project's quota and its refusals (``test_1_8_2_4_speed_paths.py::TestQuotaGroupsMatchWhatThePanelShows``).
1.9.0.6 filtered every backup, cross and replacement key by ``Pacer.same_scope`` (``transport.py`` 4413, 5053, 5193,
5852). The walk lost that filter when those paths were deleted (found by the 1.9.0.7 triage of the old suite); the
core's only same-model leg is L3 (no other model usable, the leader silent past its p95), and that is where it
matters."""
from __future__ import annotations

import importlib

from tests import test_1_8_2_5_stream_race as R
from tests import test_1_9_0_7_walk_stream as W

decide = W.decide
walk_mod = W.walk_mod
carousel_mod = R.carousel_mod
pacing_mod = R.pacing_mod
settings = R.settings
fresh = W.fresh

ONE_MODEL = "model:\n  provider: gemini\n  default: gemini-4-hydrogen\n"


class Warm(walk_mod.HealthStats):
    """Every model's first words are learned and short (p95 0.2 s), so L3 applies at once."""

    def first_word_q(self, entry, q):
        return 0.2


def _one_model(tmp_path):
    (tmp_path / "config.yaml").write_text(ONE_MODEL, encoding="utf-8")
    W.chain_mod.forget()
    settings.forget()


def _groups(monkeypatch, value):
    monkeypatch.setenv("KAME_KEY_QUOTA_GROUPS", value)
    settings.forget()
    pacing_mod.PACER._synced_at.clear()
    pacing_mod.PACER.sync_identity_settings("gemini:gemini-4-hydrogen")


def test_the_same_model_leg_skips_the_leaders_quota_group(fresh, monkeypatch, tmp_path):
    _one_model(tmp_path)
    monkeypatch.setattr(walk_mod, "HealthStats", Warm)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.3)
    k0, k1, k2 = W.KEYS[:3]
    _groups(monkeypatch, f"{carousel_mod.fingerprint(k0)}=proj1, {carousel_mod.fingerprint(k1)}=proj1")
    call = W.Owner({("gemini-4-hydrogen", k0): ("silent", 10.0), ("gemini-4-hydrogen", k1): ("fast", 0.05),
                    ("gemini-4-hydrogen", k2): ("fast", 0.05)})
    call._keys = [k0, k1, k2]
    out, err, stuck, _started, _ = W.run(fresh, call)
    assert not stuck and not err, err
    keys = [k for _t, _m, k in call.asked]
    assert keys[0] == k0, keys
    assert k1 not in keys, "a leg never goes to the leader's quota group"
    assert k2 in keys and R.shown(out) == "gemini-4-hydrogen here"


def test_without_groups_the_same_model_leg_takes_any_free_key(fresh, monkeypatch, tmp_path):
    _one_model(tmp_path)
    monkeypatch.setattr(walk_mod, "HealthStats", Warm)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.3)
    k0, k1 = W.KEYS[:2]
    _groups(monkeypatch, "")
    call = W.Owner({("gemini-4-hydrogen", k0): ("silent", 10.0), ("gemini-4-hydrogen", k1): ("fast", 0.05)})
    call._keys = [k0, k1]
    out, err, stuck, _started, _ = W.run(fresh, call)
    assert not stuck and not err, err
    assert [k for _t, _m, k in call.asked][:2] == [k0, k1]
    assert R.shown(out) == "gemini-4-hydrogen here"


# --- 1.8.4.0 E3 / E4, kept for the core's same-model leg (the old race tests needed a cold backup the core no longer
# sends: test_1_8_4_0_no_subscription_race, test_1_8_4_0_race_reserve, tests/RETIRED_1_9_0_7.md) ------------------

class Subscribed(W.Owner):
    """``sub`` is a subscription credential: never asked as a backup (``Call.may_back_up``)."""

    sub = ""

    def may_back_up(self, key):
        return key != self.sub


def test_the_same_model_leg_never_takes_a_subscription(fresh, monkeypatch, tmp_path):
    _one_model(tmp_path)
    monkeypatch.setattr(walk_mod, "HealthStats", Warm)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.3)
    _groups(monkeypatch, "")
    k0, k1, k2 = W.KEYS[:3]
    call = Subscribed({("gemini-4-hydrogen", k0): ("silent", 10.0), ("gemini-4-hydrogen", k1): ("fast", 0.05),
                       ("gemini-4-hydrogen", k2): ("fast", 0.05)})
    call._keys, call.sub = [k0, k1, k2], k1
    out, err, stuck, _started, _ = W.run(fresh, call)
    assert not stuck and not err, err
    keys = [k for _t, _m, k in call.asked]
    assert keys[0] == k0 and k1 not in keys and k2 in keys, keys


def test_the_same_model_leg_never_takes_a_reserve_key(fresh, monkeypatch, tmp_path):
    _one_model(tmp_path)
    monkeypatch.setattr(walk_mod, "HealthStats", Warm)
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.3)
    _groups(monkeypatch, "")
    k0, k1, k2 = W.KEYS[:3]
    monkeypatch.setenv("KAME_KEY_RESERVE", carousel_mod.fingerprint(k1))
    settings.forget()
    pacing_mod.PACER._synced_at.clear()
    call = W.Owner({("gemini-4-hydrogen", k0): ("silent", 10.0), ("gemini-4-hydrogen", k1): ("fast", 0.05),
                    ("gemini-4-hydrogen", k2): ("fast", 0.05)})
    call._keys = [k0, k1, k2]
    out, err, stuck, _started, _ = W.run(fresh, call)
    assert not stuck and not err, err
    keys = [k for _t, _m, k in call.asked]
    assert keys[0] == k0 and k1 not in keys and k2 in keys, keys
