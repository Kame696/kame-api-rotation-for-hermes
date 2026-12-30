"""1.9.1.9 (owner points 420, 421): whatever is picked in the chat, the settings' main is its first fallback.

His evening of 2026-12-29: at 22:32 he picked Gemini 4 Neon, a model of no list here. Its fourteen keys were refused one after
the other ("limit: 0 ... per minute", back in six hours), 7.6 s with nothing asked beside them. At 22:33 his Nous login had no
credit: Hermes goes from an account to the first model of the list, and the reply went on from there, the main only second.

Through the real walk and transport, his list and his number of keys. Real time, short delays."""
from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest

from tests.test_1_9_1_5_walk_fan import KEYS, MAIN, NEW, OWNER, THE_RULE, Fan, R, chain_mod, fresh, run  # noqa: F401

transport = R.transport
chats = importlib.import_module(f"{R.PACKAGE}.chats")
lanes = importlib.import_module(f"{R.PACKAGE}.lanes")
state = importlib.import_module(f"{R.PACKAGE}.state")
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
CLAUDE, NEON = "anthropic:claude-fable-5", "gemini-4-neon"
SECOND = "gemini-3.7-flash"
NOT_FREE = ("Rate limit exceeded for model gemini-4-neon (limit: 0 input tokens per minute on Free Tier). Please upgrade your "
            "tier at https://aistudio.google.com/rate-limit.")


class NotFree(Exception):
    """Google's refusal of a model the free tier does not have, as Hermes hands it over (his refusals.jsonl, 22:32:49)."""

    def __init__(self):
        super().__init__(f"Gemini HTTP 429 (too_many_requests): {NOT_FREE}")
        self.status_code, self.code, self.retry_after = 429, "gemini_rate_limited", 23230.0
        self.response = SimpleNamespace(status_code=429, headers={"retry-after": "23230"}, text="")
        self.details = {"status": "too_many_requests", "message": NOT_FREE}


@pytest.fixture(autouse=True)
def his_chat(fresh, monkeypatch, tmp_path):  # noqa: F811
    chats.CHATS.clear()
    monkeypatch.setattr(decide, "_race_leg", THE_RULE)      # the core's own rule, not the timetable of the fan's tests
    monkeypatch.setattr(state, "session_id", lambda: "his")
    monkeypatch.setattr(lanes, "_path", lambda: tmp_path / "lanes.json")
    lanes.forget()
    yield
    chats.CHATS.clear()
    lanes.forget()


def asks(entry, turn="t1", chat="his"):
    provider, model = entry.split(":", 1)
    chats.on_pre_api_request(session_id=chat, provider=provider, model=model, turn_id=turn)


def refuses(entry, chat="his"):
    provider, model = entry.split(":", 1)
    chats.on_error(session_id=chat, provider=provider, model=model, started_at=1.0, ended_at=2.0, status_code=429, reason="rate_limit")


def picked(model, script):
    """The request of a chat on ``model``, named as Hermes' Gemini route names it."""
    call = Fan(script, main=model)
    call.identity = f"gemini:{model}:global"
    asks(f"gemini:{model}")
    return call


def models(call):
    return [m for _t, m, _n, _k in call.copies]


FAST = ("fast", 0.05)


# ------------------------------------------------------------------------------------------- a model of no list, picked in the chat
def test_his_neon_is_refused_and_the_main_answers_at_once(fresh):
    call = picked(NEON, {NEON: (NotFree(),), MAIN: FAST, NEW: FAST})
    out, err, stuck, _started, _times = run(fresh, call)
    assert not stuck and not err, err
    asked = models(call)
    assert R.shown(out) == MAIN + " here", asked
    assert asked[0] == NEON, "the model he picked is asked first"
    others = [m for m in asked if m != NEON]
    assert set(others) == {MAIN}, f"the settings' main is the first fallback: {asked}"
    assert asked.index(MAIN) <= 2, f"beside his model's next key, at once (D1): {asked}"
    assert asked.count(NEON) <= decide.DAY_WALK_KEYS, f"never its fourteen keys in a row: {asked}"


def test_a_picked_model_that_answers_answers_alone(fresh):
    call = picked(NEON, {NEON: FAST, MAIN: FAST})
    out, err, stuck, _started, _times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEON + " here" and models(call) == [NEON]


def test_a_picked_model_overloaded_goes_to_the_list(fresh):
    call = picked(NEON, {NEON: ("503",), MAIN: FAST})
    out, err, stuck, _started, _times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here", models(call)


def test_the_pools_keep_their_one_name(fresh):
    """The list's models are asked under the name every other chat uses (``...:global``), or the panel shows each one twice."""
    run(fresh, picked(NEON, {NEON: (NotFree(),), MAIN: FAST}))
    pools = set(fresh.engine._pools)
    assert f"gemini:{NEON}:global" in pools and f"gemini:{MAIN}:global" in pools, pools


def test_no_fallback_on_the_picked_model_is_obeyed(fresh):
    lanes.set_no_fallback(f"gemini:{NEON}", True)
    call = picked(NEON, {NEON: (NotFree(),), MAIN: FAST})
    walk = importlib.import_module(f"{R.PACKAGE}.core.walk")
    built = walk.Walk(fresh, call, stream=True, identity=call.identity, keys=call.keys())
    assert [e for e in built.order] == [f"gemini:{NEON}"], "never another model"


def test_with_no_list_the_picked_model_stays_alone(fresh, tmp_path):
    (tmp_path / "config.yaml").write_text(f"model:\n  provider: gemini\n  default: {MAIN}\n", encoding="utf-8")
    chain_mod.forget()
    walk = importlib.import_module(f"{R.PACKAGE}.core.walk")
    call = picked(NEON, {})
    assert len(walk.Walk(fresh, call, stream=True, identity=call.identity, keys=call.keys()).order) == 1


# --------------------------------------------------------------------------------------------------------- an account in the chat
def after_the_account(script, entry=CLAUDE):
    """The account refused; Hermes goes on to the first model of its list, in the same turn."""
    asks(entry), refuses(entry), asks(f"gemini:{NEW}")
    call = Fan(script, main=NEW)
    call.identity = f"gemini:{NEW}:global"
    return call


def test_after_an_account_the_former_main_answers(fresh):
    call = after_the_account({MAIN: FAST, NEW: FAST})
    out, err, stuck, _started, _times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here", f"the settings' main is the first fallback, not the list's first: {models(call)}"


def test_an_account_passed_by_goes_where_the_menu_said(fresh):
    """His Hermes, 2026-12-30 13:46: an Anthropic account at its limit. Before the message the menu reads the account, the main, the
    list: the main answers. Hermes' button then shows the list's first, and so does the menu: the next message starts there."""
    for turn, first in (("t1", MAIN), ("t2", NEW), ("t3", NEW)):
        chats.CHATS.passed_by("his", {"entry": CLAUDE, "to": f"gemini:{NEW}", "why": "its limit was reached", "until": None})
        asks(f"gemini:{NEW}", turn)
        call = Fan({MAIN: FAST, NEW: FAST}, main=NEW)
        call.identity = f"gemini:{NEW}:global"
        out, err, stuck, _started, _times = run(fresh, call)
        assert not stuck and not err and R.shown(out) == first + " here", (turn, models(call))
        assert chats.CHATS.handed_from("his")[0] == CLAUDE, "the reply still stands in for the account"


def test_the_answer_s_event_names_the_account_it_stands_in_for(fresh):
    events = importlib.import_module(f"{R.PACKAGE}.core.events").EVENTS
    for script, who in (({MAIN: FAST, NEW: FAST}, MAIN), ({MAIN: FAST, NEW: FAST}, NEW)):
        events.clear()
        call = after_the_account(script)
        if who == NEW:
            chats.CHATS.refused("his", CLAUDE, "its limit was reached", again=True)
        _out, err, _stuck, _started, _times = run(fresh, call)
        told = [e for e in events.recent(20) if e["kind"] == "answered"]
        assert not err and len(told) == 1 and who in told[0]["identity"], told
        assert told[0]["reason"].endswith(", for claude-fable-5"), told[0]["reason"]


def test_after_an_account_with_the_main_overloaded_the_list_goes_on(fresh):
    call = after_the_account({MAIN: ("503",), NEW: FAST})
    out, err, stuck, _started, _times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here", models(call)


def test_the_next_turn_on_a_list_model_is_its_own(fresh):
    after_the_account({})
    asks(f"gemini:{NEW}", "t2")                 # picked by hand, or Hermes keeps it while the account rests: the button says it
    call = Fan({MAIN: FAST, NEW: FAST}, main=NEW)
    call.identity = f"gemini:{NEW}:global"
    out, err, _stuck, _started, _times = run(fresh, call)
    assert not err and R.shown(out) == NEW + " here", models(call)


@pytest.mark.parametrize("main", ["  provider: ollama\n  default: qwen3:8b\n  base_url: http://localhost:11434/v1\n",
                                  "  provider: openai-codex\n  default: gpt-6.1-sol\n"], ids=["a local main", "an account as main"])
def test_a_main_nobody_can_ask_there_is_passed(fresh, tmp_path, main):
    text = OWNER.replace(f"  provider: gemini\n  default: {MAIN}\n", main, 1)
    assert main in text
    (tmp_path / "config.yaml").write_text(text, encoding="utf-8")
    chain_mod.forget()
    call = after_the_account({NEW: FAST, SECOND: FAST})
    out, err, stuck, _started, _times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here", models(call)


# ----------------------------------------------------------------------------------------- a pick made right after a hand-over
def test_a_model_picked_after_a_hand_over_is_the_one_asked(fresh):
    """The hand-over of one message lasts 90 s; a model picked meanwhile was walked as one of the older pick's list."""
    import time
    fresh._walk_permits[("his", f"gemini:{SECOND}")] = (time.time() + 60.0, f"gemini:{NEON}")
    call = picked(SECOND, {SECOND: FAST, MAIN: FAST})
    assert fresh._origin_of(call) == f"gemini:{SECOND}:global"


def test_a_background_job_of_that_chat_keeps_its_own_origin(fresh):
    call = after_the_account({})
    call.channel, call.task = "secondary", "title_generation"
    assert fresh._origin_of(call) == call.identity


# ------------------------------------------------------------------------------------------------ what the menu and the agent are told
def told(entry):
    view = state._fallback_view([])["entries"]
    return [(e["identity"], e["role"]) for e in state.headed(view, entry, [])]


def test_the_menu_shows_the_former_main_first_after_an_account(fresh):
    chats.CHATS.outside(CLAUDE)
    listed = told(CLAUDE)
    assert listed[:3] == [(CLAUDE, "primary"), (f"gemini:{MAIN}", "main"), (f"gemini:{NEW}", "fallback")]
    assert told(f"gemini:{NEON}")[:2] == [(f"gemini:{NEON}", "primary"), (f"gemini:{MAIN}", "main")]


@pytest.mark.parametrize("main", ["  provider: ollama\n  default: qwen3:8b\n  base_url: http://localhost:11434/v1\n",
                                  "  provider: openai-codex\n  default: gpt-6.1-sol\n"], ids=["a local main", "an account as main"])
def test_the_menu_never_shows_a_main_nobody_can_ask_there(fresh, tmp_path, main):
    (tmp_path / "config.yaml").write_text(OWNER.replace(f"  provider: gemini\n  default: {MAIN}\n", main, 1), encoding="utf-8")
    chain_mod.forget()
    for entry in (CLAUDE, f"gemini:{NEON}"):
        assert [role for _e, role in told(entry)].count("main") == 0, told(entry)


def test_with_no_list_nothing_follows_the_picked_model(fresh, tmp_path):
    (tmp_path / "config.yaml").write_text(f"model:\n  provider: gemini\n  default: {MAIN}\n", encoding="utf-8")
    chain_mod.forget()
    assert told(CLAUDE) == [(CLAUDE, "primary")] and told(f"gemini:{NEON}") == [(f"gemini:{NEON}", "primary")]


# ------------------------------------------------------------------------------------------------------- each piece by itself
walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")
kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")


@pytest.mark.parametrize("wait, kind", [(23230.0, decide.DAY_SPENT), (3600.0, decide.DAY_SPENT), (600.0, decide.MINUTE_SPENT),
                                        (39.0, decide.MINUTE_SPENT)])
def test_a_minute_never_lasts_an_hour(wait, kind):
    """``_as_stated``: of his nine true minute limits none came back later than 60 s; Neon's fourteen said 23230 s."""
    import time
    refused = kinds.Kind(decide.MINUTE_SPENT)
    me = SimpleNamespace(t=SimpleNamespace(_stated_back={("gemini:x", "k"): time.time() + wait}))
    got = walk_mod.Walk._as_stated(me, SimpleNamespace(ident="gemini:x"), "k", refused)
    assert got.kind == kind and got.retry_after_s == pytest.approx(wait, abs=2.0)


def test_who_began_the_turn():
    """``Chats.began_on``: the model of the turn Hermes named; a request with no turn says nothing."""
    assert chats.CHATS.began_on("his") == ""
    asks(CLAUDE)
    assert chats.CHATS.began_on("his") == CLAUDE
    refuses(CLAUDE), asks(f"gemini:{NEW}")
    assert chats.CHATS.began_on("his") == CLAUDE, "still the same turn"
    asks(f"gemini:{NEW}", "t2")
    assert chats.CHATS.began_on("his") == f"gemini:{NEW}"


@pytest.mark.parametrize("asked, origin", [((), ""), ((f"gemini:{NEW}",), f"gemini:{NEW}:global")])
def test_the_turn_s_origin(asked, origin):
    """``_turn_origin``: this very model when the turn began on it, nothing when Hermes said nothing, never for a job."""
    for entry in asked:
        asks(entry)
    call = SimpleNamespace(channel="main")
    assert transport._turn_origin(call, f"gemini:{NEW}:global") == origin
    assert transport._turn_origin(SimpleNamespace(channel="secondary"), f"gemini:{NEW}:global") == ""


def test_the_list_around_a_model_of_no_list(fresh):
    """``_around_unlisted``: the pool's suffix is carried to each model of the list for a chat; a job's names stay bare."""
    mine = f"gemini:{NEON}:global"
    siblings, ladder = walk_mod._around_unlisted(mine, mine, "", NEON, "gemini", "", False)
    assert [s[0] for s in siblings][:3] == [f"gemini:{NEON}", f"gemini:{MAIN}", f"gemini:{NEW}"]
    assert {s[2] for s in siblings} == {":global"} and ladder[0] == f"gemini:{NEON}"
    assert walk_mod._around_unlisted("deepseek:x", f"gemini:{NEON}", "", "x", "deepseek", "", False) == (None, []), "not its ladder"


def test_where_the_main_can_answer(fresh):
    """``_stands_in``: his Gemini main answers for any chat, since his list is of the same provider."""
    primary, chain = chain_mod.read()
    assert state._stands_in(primary, chain) == "all"
    chats.CHATS.outside(primary)
    assert state._stands_in(primary, chain) == "", "an account: KAME has no key for it"
