"""1.9.1.5 in Hermes: the fan through the real walk and transport (the core's own rules: test_1_9_1_5_fan.py).

The owner's shape: one main, fourteen free Gemini keys, a list of four more models. Each fake request knows which copy it
is by what KAME changed in it (the newlines in front of the first tool's description), so a script can make the request
itself silent and a copy of it quick. Real time, short delays."""
from __future__ import annotations

import importlib
import json
import os
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_7_walk_stream import OWNER, Owner, run

transport = R.transport
settings = R.settings
decide = importlib.import_module(f"{R.PACKAGE}.core.decide")
kinds = importlib.import_module(f"{R.PACKAGE}.core.kinds")
walk_mod = importlib.import_module(f"{R.PACKAGE}.core.walk")
store_mod = importlib.import_module(f"{R.PACKAGE}.core.ledger_store")
chain_mod = importlib.import_module(f"{R.PACKAGE}.core.fallback_chain")
timings = importlib.import_module(f"{R.PACKAGE}.timings")
fingerprint = R.carousel_mod.fingerprint

MAIN = "gemini-4-hydrogen"
ENTRY = "gemini:" + MAIN
NEW = "gemini-3.8-flash"            # the first model of his list after the main
NEW_ENTRY = "gemini:" + NEW
KEYS = [f"AIzaSyFAN{i:02d}" + "0" * 29 for i in range(14)]
SILENT = ("silent", 12.0)
ABOUT = "Looks at the weather."
# Google's words on the route Hermes uses, from his logs (the fixtures of test_1_9_1_5_fan.py)
FREE_DAY = ("Rate limit exceeded for model gemini-4-hydrogen (limit: 20 requests per day on Free Tier). Please retry in "
            "9h29m31s or upgrade your tier at https://ai.studio")
FREE_MINUTE = "Rate limit exceeded for model gemini-4-hydrogen (limit: 250000 input tokens per minute on Free Tier)"
HERMES_ADVICE = ("\n\nYour Google API key is on the free tier (a few hundred requests/day for Gemini Flash models). "
                 "Hermes typically makes 3-10 API calls per user turn, so the free tier is exhausted in a handful of "
                 "messages and cannot sustain an agent session.")


def copy_of(request):
    said = request["tools"][0]["function"]["description"]
    return len(said) - len(said.lstrip("\n"))


class GeminiSays(Exception):
    """Hermes' GeminiAPIError: the message with Hermes' own paragraph behind it, the provider's in ``details``."""

    def __init__(self, message, status=429, advice=""):
        super().__init__(f"Gemini HTTP {status} (too_many_requests): {message}{advice}")
        self.status_code, self.code, self.response, self.retry_after = status, "gemini_rate_limited", None, None
        self.details = {"status": "too_many_requests", "message": message}


class Fan(Owner):
    """``script[(model, n)]`` for copy ``n`` (0: the request itself), else ``script[model]``; a list is a stream's steps."""

    def __init__(self, script, *, main=MAIN, keys=KEYS, text="oi"):
        super().__init__(script, main=main)
        self._keys = list(keys)
        self.kwargs["messages"][-1]["content"] = text
        self.kwargs["tools"] = [{"type": "function", "function": {"name": "weather", "description": ABOUT,
                                                                  "parameters": {"type": "object"}}}]
        self.copies = []         # (t, model, n, key)

    def _create(self, key):
        base = super()._create(key)

        def create(**request):
            model, n = request["model"], copy_of(request)
            how = self.script.get((model, n)) or self.script.get(model) or SILENT
            with self.lock:
                self.copies.append((time.monotonic(), model, n, key))
            if isinstance(how, list):
                stream = R.FakeStream(list(how))
                with self.lock:
                    self.asked.append((time.monotonic(), model, key))
                    self.streams.append((model, key, stream))
                return stream
            if isinstance(how[0], BaseException):
                with self.lock:
                    self.asked.append((time.monotonic(), model, key))
                raise how[0]
            self.script[(model, key)] = how
            return base.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def ns(self, model=MAIN):
        return sorted(n for _t, m, n, _k in self.copies if m == model)

    def at(self, n, model=MAIN):
        return next(t for t, m, i, _k in self.copies if m == model and i == n)


def timetable(copies=(), others=()):
    """The core's race (``decide._race_leg``) on a timetable: what the port does with each request is tested here, not when
    one is worth sending (``test_1_9_1_5_fan``, ``_race``). ``copies``: seconds after the reply's request for each copy of
    its model; ``others``: the same for another model of the list, each once."""
    def leg(cs, pool, ledger, stats, now, schedule, waits):
        if not cs.legs or not cs.fan:
            return None
        first = min(cs.legs, key=lambda x: x.asked_at)
        sent = sum(cs.fans.values()) - cs.raced
        rest = [c for c in pool if c.entry != first.entry and c.entry not in set(cs.fans) | cs.skipped]
        rest.sort(key=lambda c: stats.answer_rate(c.entry)[1] > 0)            # a model nobody has judged goes first
        plan = [(others[cs.raced], c) for c in rest[:1] if cs.raced < len(others)]
        plan += [(copies[sent], c) for c in pool if c.entry == first.entry and c.entry not in cs.skipped
                 and sent < len(copies)]
        for at, c in sorted(plan, key=lambda x: x[0]):
            free = decide._free_of(c, ledger, now, cs)[1]
            if free and first.asked_at + at <= now:
                return decide._send(c, free, decide.FAN, decide.FAN if c.entry == first.entry else decide.WHY_TRY, ledger)
            waits.append(first.asked_at + at)
        return None
    return leg


COPIES = (0.0, 0.0, 0.0, 0.6, 1.2)
THE_RULE = decide._race_leg


@pytest.fixture()
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    host = types.ModuleType("hermes_constants")       # loaded in every Hermes; missing, each look for it costs 8 ms
    host.get_hermes_home = lambda: Path(os.environ["HERMES_HOME"])
    monkeypatch.setitem(sys.modules, "hermes_constants", host)
    for name in list(os.environ):
        if name.startswith("KAME_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "config.yaml").write_text(OWNER, encoding="utf-8")
    settings.forget()
    chain_mod.forget()
    timings.forget()
    store_mod.STORE.configure(tmp_path / "ledger")
    R.hedging_mod.HEDGE_TRACKER.clear()
    R.pacing_mod.PACER.clear()
    monkeypatch.setattr(decide, "_race_leg", timetable(COPIES))
    t = transport.KameTransport(engine=R.carousel_mod.Carousel())
    warm = Fan({MAIN: ("fast", 0.01)}, text="warm-up")      # the process's one-time imports are not a reply's
    run(t, warm)
    assert warm.ns() == [0], "no key was ever called free: one request"
    R.hedging_mod.HEDGE_TRACKER.clear()
    transport.HEALTH.forget(lambda _ident: True)
    t.recovered = t.rotations = 0
    yield t
    settings.forget()
    chain_mod.forget()
    timings.forget()
    store_mod.STORE.configure(tmp_path / "ledger-after")


def free(t, keys=KEYS, limit=20):
    """Yesterday's refusals called these keys free, in the form a restart reads them."""
    ldg = t.ledger_store.ledger()
    at = ldg.wall() - 3600.0
    ldg.from_json({"schema": decide.SCHEMA, "free": [[fingerprint(k), "*", at] for k in keys],
                   "day_limits": {ldg.bucket_of(ENTRY): [limit, at]}})
    return ldg


def usually(entry, seconds):
    """Ten first words of ``seconds``, each at a moment of its own (two of one millisecond and value are kept as one), after
    the fixture's ``forget``."""
    for n in range(10):
        transport.HEALTH.note_first_word(entry, True, seconds, now=time.time() + 0.002 * (n + 1))


def said(monkeypatch):
    rows, real = [], transport._emit

    def emit(call, kind, **fields):
        rows.append((kind, str(fields.get("reason") or "")))
        return real(call, kind, **fields)
    monkeypatch.setattr(transport, "_emit", emit)
    return rows


def rows_of(call):
    path = timings._destination()
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    return [r for r in rows if r.get("call_id") == call._kame_call_id and r.get("role")]


# ------------------------------------------------------------------------------------------------ the first word
def test_a_silent_request_is_answered_by_its_copy_on_another_free_key(fresh):
    free(fresh)
    call = Fan({MAIN: SILENT, (MAIN, 2): ("fast", 0.3)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here"
    assert times[-1] - started < 2.0, "the wait is the quickest copy's (0.3 s), not the request's (12 s)"
    assert call.ns() == [0, 1, 2, 3], "three copies leave with the request (a model never measured)"
    assert call.at(2) - call.at(0) < 0.5, "at about the same moment (0.06 to 0.2 s here: the live line is a file)"
    assert len({k for _t, _m, _n, k in call.copies}) == 4, "each on a key of its own"
    won = next(k for _t, _m, n, k in call.copies if n == 2)
    assert all(s.response.closed.is_set() for _m, k, s in call.streams if not s.raised and k != won), "the others close"


def test_later_copies_join_a_request_still_silent(fresh):
    free(fresh)
    call = Fan({MAIN: SILENT, (MAIN, 5): ("fast", 0.1)})
    out, err, stuck, started, _times = run(fresh, call)
    assert not stuck and not err, err
    assert call.ns() == [0, 1, 2, 3, 4, 5]
    assert 0.5 <= call.at(4) - call.at(0) <= 0.95 and 1.1 <= call.at(5) - call.at(0) <= 1.6
    assert set(call.models()) == {MAIN}, "no other model was needed"


def test_the_rule_asks_the_model_expected_to_speak_first(fresh, monkeypatch):
    """The main is usually much slower than another model of the list: that one is asked beside it. The reply it answers is
    its second request, under its own name. Nothing else of it is open, so its request keeps its own start (the cache)."""
    monkeypatch.setattr(decide, "_race_leg", THE_RULE)
    rows = said(monkeypatch)
    ldg = free(fresh)
    ldg._day_limits[ldg.bucket_of(NEW_ENTRY)] = [20.0, ldg.wall() - 3600.0, 0.0]
    usually(ENTRY, 12.0)
    usually(NEW_ENTRY, 2.0)
    call = Fan({MAIN: SILENT, NEW: ("fast", 0.3)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == NEW + " here" and times[-1] - started < 2.0
    assert call.ns() == [0] and call.ns(NEW) == [0], call.copies
    assert len({k for _t, _m, _n, k in call.copies}) == 2, "each on a key of its own"
    assert call._kame_facts["attempts"] == 2, "another model answered: the reply's second request"
    won = next(r for r in rows_of(call) if r.get("leg_outcome") == "won")
    assert (won["role"], won["entry"]) == ("fan", NEW_ENTRY), won
    assert len([r for _k, r in rows if "asked beside the reply" in r]) == 1, rows


def test_a_key_spent_for_its_day_is_asked_again_and_serves(fresh, monkeypatch):
    """Every key of the list was refused for its day a minute ago; the pool rests them for the hour. The core asks one of
    them again (``decide._spent_again``), it answers, and it is an ordinary key again: no hour of silence."""
    monkeypatch.setattr(decide, "_race_leg", THE_RULE)
    rows = said(monkeypatch)
    ldg = free(fresh)
    chain = [ENTRY] + ["gemini:" + m for m in (NEW, "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash")]
    for entry in chain:
        for k in KEYS:
            ldg.refused(decide.Refusal(decide.DAY_SPENT, entry, fingerprint(k), ldg.clock() - 60.0, free="*", limit=20,
                                       retry_after_s=36000.0), "old", "google")
            fresh.engine.mark(entry, k, False, 3600.0, "daily_quota", stated=True)
    call = Fan({MAIN: ("fast", 0.1)})
    real, refused = call._create, []

    def client_for(key, attempt):
        inner = real(key)

        def create(**request):
            if len(refused) < 3:
                refused.append(key)
                raise GeminiSays(FREE_DAY)
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    call.client_for = client_for
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here" and times[-1] - started < 2.5
    assert len(set(refused)) == 3 and len(call.copies) == 1, "one key at a time, each once"
    assert len([r for _k, r in rows if "looked used up" in r]) == 1, "one row for all of them"
    key = call.copies[0][3]
    assert key not in refused
    assert fresh.engine.healthy_count(ENTRY, [key]) == 1 and not ldg.spent(fingerprint(key), ldg.bucket_of(ENTRY))


def test_every_copy_starts_differently_and_hermes_own_request_stays_as_it_was(fresh):
    free(fresh)
    call = Fan({MAIN: SILENT, (MAIN, 2): ("fast", 0.2)})
    run(fresh, call)
    assert call.ns() == [0, 1, 2, 3]
    assert call.kwargs["tools"][0]["function"]["description"] == ABOUT


def test_a_request_without_tools_is_copied_as_it_is():
    plain = {"model": MAIN, "messages": [{"role": "user", "content": "oi"}]}
    assert walk_mod.reshape.vary_copy(plain, 2) == plain
    flat = {"tools": [{"type": "function", "name": "weather", "description": ABOUT}]}
    assert walk_mod.reshape.vary_copy(flat, 2)["tools"][0]["description"] == "\n\n" + ABOUT
    assert flat["tools"][0]["description"] == ABOUT
    for odd in ({"tools": []}, {"tools": None}, {"tools": ["x"]}, {"tools": [{"function": None}]}, {"tools": [{}]}):
        assert walk_mod.reshape.vary_copy(odd, 1) == odd


# ------------------------------------------------------------------------------------------------ nobody's bill
def test_keys_never_called_free_get_one_request(fresh):
    call = Fan({MAIN: ("fast", 0.8)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert call.ns() == [0]


@pytest.mark.parametrize("name, value", [("KAME_HEDGE_MODE", "off"), ("KAME_HEDGE_MAX_LEGS", "1"),
                                         ("KAME_HEDGE_MAX_LEGS", "2")])
def test_a_user_who_asked_for_fewer_requests_gets_no_copies(fresh, monkeypatch, name, value):
    free(fresh)
    monkeypatch.setenv(name, value)
    settings.forget()
    call = Fan({MAIN: ("fast", 0.8)})
    run(fresh, call)
    assert call.ns() == [0]


def test_a_background_job_gets_no_copies(fresh):
    free(fresh)
    call = Fan({MAIN: ("fast", 0.8)})
    call.channel, call.task, call.task_known = "secondary", "title_generation", True
    run(fresh, call)
    assert call.ns() == [0]


def test_a_subscription_is_never_copied_and_the_next_key_does_not_wait_for_it(fresh):
    """The walk may not race these keys. A copy that cannot leave is skipped: it must not hold the keys the reply needs
    next."""
    free(fresh)
    call = Fan({MAIN: ("fast", 0.1)})
    bad = []

    def may_back_up(key):
        return False
    call.may_back_up = may_back_up
    first = []
    real = call._create

    def create_for(key):
        inner = real(key)

        def create(**request):
            if not first:
                first.append(key)
                with call.lock:
                    call.copies.append((time.monotonic(), request["model"], copy_of(request), key))
                time.sleep(0.4)
                raise GeminiSays(FREE_DAY)
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    call.client_for = lambda key, attempt: create_for(key)
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here" and not bad
    assert call.ns() == [0, 0], "its own next key, no copy"
    assert call.copies[1][0] - call.copies[0][0] < 0.4 + 0.45, "the next key was asked at once"


# ------------------------------------------------------------------------------------------------ refusals
def test_a_copys_503_changes_nothing_while_the_request_is_out(fresh, monkeypatch):
    rows = said(monkeypatch)
    ldg = free(fresh)
    call = Fan({(MAIN, 0): ("fast", 0.9), (MAIN, 1): ("503",), (MAIN, 2): ("503",), (MAIN, 3): ("503",)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here"
    assert set(call.models()) == {MAIN}, "the next model is not asked for a copy's refusal"
    assert ldg.model_state(ENTRY)["state"] == "ok"
    assert fresh.rotations == 0, "the reply never left its key"
    assert not [r for k, r in rows if k == "switch"], rows


def test_a_request_refused_on_its_key_is_carried_on_by_a_copy_already_out(fresh):
    free(fresh)
    call = Fan({(MAIN, 0): (GeminiSays(FREE_MINUTE),), (MAIN, 1): ("fast", 0.5), (MAIN, 2): SILENT})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here"
    assert times[-1] - started < 1.1
    assert call.ns().count(0) == 1, "no new request took its place"
    assert set(call.models()) == {MAIN}


def test_a_503_of_the_request_itself_still_asks_the_next_model_at_once(fresh):
    ldg = free(fresh)
    call = Fan({(MAIN, 0): ("503",), (MAIN, 1): SILENT, (MAIN, 2): SILENT, "gemini-3.8-flash": ("fast", 0.3)})
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "gemini-3.8-flash here"
    assert times[-1] - started < 1.3, "the copies delay the next model by nothing (RULES R17)"
    assert ldg.model_state(ENTRY)["state"] == "busy"


def test_a_key_that_gives_no_client_costs_the_reply_nothing(fresh):
    """A copy that cannot even be built (no client for its key) is skipped: no refusal, no loop."""
    free(fresh)
    call = Fan({MAIN: ("fast", 0.5)})
    lead = []
    real = call._create

    def client_for(key, attempt):
        if lead and key != lead[0]:
            raise RuntimeError("no client for this key")
        lead.append(key)
        return real(key)
    call.client_for = client_for
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here" and times[-1] - started < 1.0
    assert fresh.rotations == 0


# ------------------------------------------------------------------------------------------------ what it teaches
def test_google_calls_a_key_free_and_the_mark_is_kept(fresh, tmp_path):
    fresh.ledger_store = store_mod.LedgerStore(directory=tmp_path / "ledger")   # a test's transport keeps no file
    ldg = fresh.ledger_store.ledger()
    call = Fan({MAIN: ("fast", 0.05)})
    told = []
    real = call._create

    def client_for(key, attempt):
        inner = real(key)

        def create(**request):
            if not told:
                told.append(key)
                raise GeminiSays(FREE_DAY, advice=HERMES_ADVICE)
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    call.client_for = client_for
    _out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    bucket = ldg.bucket_of(ENTRY)
    assert ldg.is_free(fingerprint(told[0]), bucket)
    assert ldg.to_json()["day_limits"][bucket][0] == 20
    other = next(k for k in KEYS if k != told[0])
    assert not ldg.is_free(fingerprint(other), bucket), "one key's plan says nothing of another's"
    fresh.ledger_store.flush()
    again = store_mod.LedgerStore(directory=tmp_path / "ledger")
    assert again.ledger().is_free(fingerprint(told[0]), bucket), "a restart keeps it"


def test_hermes_own_paragraph_about_the_free_tier_is_not_the_providers_word(fresh):
    """Hermes adds its advice ("Your Google API key is on the free tier ...") to a refusal; only Google's text counts."""
    clean = importlib.import_module(f"{R.PACKAGE}.host_text").without_advice
    assert kinds.quota_said(GeminiSays(FREE_DAY, advice=HERMES_ADVICE), clean) == ("*", 20)
    assert kinds.quota_said(GeminiSays("Resource has been exhausted (e.g. check quota).", advice=HERMES_ADVICE),
                            clean) == ("", 0)
    assert kinds.quota_said(None, clean) == ("", 0)


def test_two_saves_of_the_ledger_keep_what_either_was_told():
    mine = {"schema": decide.SCHEMA, "free": [["a", "*", 100.0], ["b", "*", -300.0]], "day_limits": {"m": [20, 50.0, 70.0]},
            "shares": {"m": "d"}}
    disk = {"schema": decide.SCHEMA, "free": [["b", "*", 200.0], ["c", "*", 10.0]],
            "day_limits": {"m": [500, 90.0, 130.0], "n": [7, 1.0]}, "shares": {"n": "d"}}        # "n": saved before its end was kept
    out = store_mod._merge(disk, mine)
    assert sorted(out["free"]) == [["a", "*", 100.0], ["b", "*", -300.0], ["c", "*", 10.0]], "the later word stands"
    assert out["day_limits"] == {"m": [500, 90.0, 130.0], "n": [7, 1.0, 0.0]}
    assert out["shares"] == {"m": "d", "n": "d"}, "which models share one day"


def test_the_first_word_of_a_late_copy_is_the_wait_the_reply_had(fresh, monkeypatch):
    free(fresh)
    taught = []
    monkeypatch.setattr(transport.HEALTH, "note_first_word", lambda ident, r, s, now=None: taught.append((ident, s)))
    call = Fan({MAIN: SILENT, (MAIN, 4): ("fast", 0.1)})
    run(fresh, call)
    assert len(taught) == 1 and taught[0][0] == ENTRY
    assert 0.6 <= taught[0][1] <= 1.1, "0.1 s from its own start, 0.7 s from the request it copies"
    won = next(r for r in rows_of(call) if r.get("leg_outcome") == "won")
    assert won["role"] == "fan"


def test_the_requests_that_lost_to_a_copy_are_no_sign_against_the_model(fresh, monkeypatch):
    free(fresh)
    noted = []
    monkeypatch.setattr(transport.HEALTH, "note", lambda ident, ok, **k: noted.append((ident, ok)))
    monkeypatch.setattr(decide, "trigger_s", lambda *a, **k: 0.2)        # every loser is "past its usual time"
    monkeypatch.setattr(decide, "late_s", lambda *a, **k: 30.0)
    monkeypatch.setattr(walk_mod.Walk, "_settings_over", lambda self, act, now: act if act.role in (
        decide.LEAD, decide.FAN, None) else decide.Action("wait", until=now + 0.1, why="legs"))
    call = Fan({MAIN: SILENT, (MAIN, 2): ("fast", 0.4)})
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert (ENTRY, False) not in noted and (ENTRY, True) in noted, noted


# ------------------------------------------------------------------------------------------------ what the user is told
def test_the_copies_are_one_row_in_events_and_no_rescue(fresh, monkeypatch):
    rows = said(monkeypatch)
    free(fresh)
    call = Fan({MAIN: SILENT, (MAIN, 4): ("fast", 0.1)})
    run(fresh, call)
    assert call.ns() == [0, 1, 2, 3, 4]
    about = [r for _k, r in rows if "free key" in r]
    assert len(about) == 1, rows
    assert call._kame_facts["attempts"] == 1, "answered on its first request: no 'answered on request 5'"
    assert call._kame_facts["sent"] == 5, "1.9.1.6: the agent is told every request that left"
    assert fresh.recovered == 0 and fresh.rotations == 0
    assert not [r for k, r in rows if k in ("switch", "recovery")], rows


def test_a_copy_that_answered_after_the_request_failed_is_the_replys_second_request(fresh):
    free(fresh)
    call = Fan({(MAIN, 0): (GeminiSays(FREE_MINUTE),), (MAIN, 1): ("fast", 0.4), (MAIN, 2): SILENT})
    run(fresh, call)
    assert call._kame_facts["attempts"] == 2


def test_a_copy_of_the_second_request_is_still_the_second_request(fresh, monkeypatch):
    """The first request is refused with no copy out; the next key is the second
    request, and the copy of that one that answers is no third."""
    free(fresh)
    monkeypatch.setattr(decide, "_race_leg", timetable((0.3,)))
    call = Fan({MAIN: SILENT})
    real, first = call._create, []

    def client_for(key, attempt):
        inner = real(key)

        def create(**request):
            if not first:
                first.append(key)
                with call.lock:
                    call.copies.append((time.monotonic(), request["model"], copy_of(request), key))
                raise GeminiSays(FREE_MINUTE)
            if copy_of(request):
                call.script[(MAIN, copy_of(request))] = ("fast", 0.1)
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    call.client_for = client_for
    out, err, stuck, _s, _t = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == MAIN + " here" and call.ns()[:2] == [0, 0] and len(call.ns()) >= 3, call.copies
    own = [r["role"] for r in rows_of(call) if r["role"] not in ("fan", "try")]
    assert own.count("lead") == 2 and call._kame_facts["attempts"] == len(own), f"the reply's own requests were {own}"


def test_the_agent_is_told_every_request_that_left(fresh, monkeypatch):
    """1.9.1.6: the number the agent reads is held against the requests the provider received, the copies too."""
    view = importlib.import_module(f"{R.PACKAGE}.self_view")
    times = importlib.import_module(f"{R.PACKAGE}.core.awareness").Turns()
    monkeypatch.setattr(view, "TURNS", times)
    monkeypatch.setattr(view, "_chat", lambda: "c")
    free(fresh)
    call = Fan({MAIN: SILENT, (MAIN, 4): ("fast", 0.1)})
    run(fresh, call)
    assert len(call.copies) > 3 and times.last("c")[0]["requests"] == len(call.copies), (len(call.copies), times.last("c"))


def test_the_panel_counts_the_copies_as_extra_requests(fresh):
    free(fresh)
    before = fresh.speed_view()["hour"]
    run(fresh, Fan({MAIN: SILENT, (MAIN, 2): ("fast", 0.2)}))
    hour = fresh.speed_view()["hour"]
    assert hour["backup"] - before["backup"] == 3 and hour["race"] == before["race"]


# ------------------------------------------------------------------------------------------------ after a cut
def test_a_cut_answer_is_continued_with_copies_of_its_own(fresh, monkeypatch):
    free(fresh)
    monkeypatch.setattr(decide, "CROSS_FAST_MIN_S", 0.01)    # its first answer was quick: else the copy waits for 2 s
    monkeypatch.setattr(decide, "MIN_COPY_GAP_S", 0.0)   # this cut comes 0.3 s after the request, within L5's gap
    cut = ConnectionError("peer closed connection without sending complete message body (incomplete chunked read)")
    call = Fan({(MAIN, 0): [0.05, R.chunk("The sky is blue because "), cut]})
    answers = {"n": 0}
    real = call._create

    def client_for(key, attempt):
        inner = real(key)

        def create(**request):
            if call.copies and copy_of(request) == 0:
                with call.lock:
                    call.copies.append((time.monotonic(), request["model"], 0, key))
                return R.FakeStream([12.0, R.chunk("late", finish="stop")])
            if call.copies:
                answers["n"] += 1
                with call.lock:
                    call.copies.append((time.monotonic(), request["model"], copy_of(request), key))
                return R.FakeStream([0.2, R.chunk("light scatters."), R.chunk(finish="stop")])
            return inner.chat.completions.create(**request)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    call.client_for = client_for
    out, err, stuck, started, times = run(fresh, call)
    assert not stuck and not err, err
    assert R.shown(out) == "The sky is blue because light scatters."
    assert answers["n"] >= 1 and times[-1] - started < 2.0
