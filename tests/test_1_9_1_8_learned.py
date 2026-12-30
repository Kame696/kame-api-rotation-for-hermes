"""1.9.1.8 block E, the firm part: a provider that refuses to continue its own turn is asked in the right shape after a restart."""
import json
import time

import pytest

from test_1_9_1_8_chats import mod

L, T = mod("learned"), mod("transport")
WHO = "gemini:gemini-3.6-flash"


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(mod("state"), "state_dir", lambda *a, **k: tmp_path)
    return tmp_path


def test_a_new_process_still_knows(folder):
    L.Learned("x.json").add(WHO)
    assert WHO in L.Learned("x.json") and "gemini:other" not in L.Learned("x.json")
    assert [p.name for p in folder.iterdir()] == ["x.json"], "nothing half written is left"


def test_after_a_month_it_is_asked_again(folder):
    (folder / "x.json").write_text(json.dumps({WHO: time.time() - L.KEEP_S - 1, "gemini:new": time.time()}))
    fresh = L.Learned("x.json")
    assert WHO not in fresh and "gemini:new" in fresh


@pytest.mark.parametrize("text", ["", "[]", "{broken", '{"a": "b"}'])
def test_a_broken_file_costs_nothing(folder, text):
    (folder / "x.json").write_text(text)
    one = L.Learned("x.json")
    assert WHO not in one
    one.add(WHO)
    assert WHO in one and WHO in L.Learned("x.json")


def test_no_folder_to_write_in(monkeypatch):
    monkeypatch.setattr(mod("state"), "state_dir", lambda *a, **k: None)
    one = L.Learned("x.json")
    one.add(WHO)
    assert WHO in one


def test_the_transport_uses_it():
    assert isinstance(T._NO_PREFILL, L.Learned)
