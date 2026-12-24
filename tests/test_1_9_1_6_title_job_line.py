"""1.9.1.6: the job that names a new chat does not take the live line of the reply it runs beside.

Hermes starts the title job at the first message of every chat, in that chat's own context, while the reply is awaited. KAME
showed it as the chat's activity ("Answering with gemini-3.5-flash-lite", the owner's Hermes, 2026-12-23) and, a second
later, its end cleared the line: the page said "Ready" for as long as the first word was awaited. A job that runs with no
reply on its way (a compression before it) keeps its line, and the page calls it a background job.
"""
from __future__ import annotations

import importlib

import pytest

from tests import test_1_8_2_5_stream_race as R
from tests.test_1_9_0_6_activities import host, in_session  # noqa: F401

state = importlib.import_module(f"{R.PACKAGE}.state")
transport = R.transport


@pytest.fixture()
def quiet(host):
    state._started.clear()
    yield host
    state._started.clear()


def title_job(answers=("A title",)):
    side = R.FakeCall(R.Pool({k: [list(answers)] * 4 for k in R.KEYS}))
    side.channel, side.task = "secondary", "title_generation"
    return side


def run(sid_var, call, chat="A"):
    """The call driven by the real transport in that chat; every line the chat had while it ran."""
    t, lines = transport.KameTransport(engine=R.carousel_mod.Carousel()), []
    real = transport._publish

    def spy(binding, activity=None):
        real(binding, activity)
        lines.append(state._activities_view().get(chat))

    transport._publish = spy
    try:
        in_session(sid_var, chat, lambda: list(t.stream(call)))
    finally:
        transport._publish = real
    return lines


def reply_awaited(sid_var, chat="A"):
    in_session(sid_var, chat, state.note_reply_start)
    in_session(sid_var, chat, state.request_publish, None, activity={"kind": "calling", "model": "the-main"})


def test_the_title_job_leaves_the_line_of_the_reply_alone(quiet):
    reply_awaited(quiet)
    lines = run(quiet, title_job())
    assert all(x and x["model"] == "the-main" for x in lines), lines
    assert state._activities_view()["A"]["model"] == "the-main"


def test_a_job_that_began_before_the_reply_does_not_clear_it_at_its_end(quiet):
    in_session(quiet, "A", transport._show, None, title_job(), {"kind": "calling", "model": "the-title-model"})
    reply_awaited(quiet)
    in_session(quiet, "A", transport._show, None, title_job(), None)
    assert state._activities_view()["A"]["model"] == "the-main"


def test_with_no_reply_on_its_way_a_job_has_its_line_and_clears_it(quiet):
    lines = run(quiet, title_job())
    assert lines[0]["kind"] == "calling" and lines[0]["background"] is True, lines
    assert "A" not in state._activities_view()


def test_another_chats_reply_does_not_hide_it(quiet):
    reply_awaited(quiet, "B")
    lines = run(quiet, title_job())
    assert lines[0]["background"] is True and state._activities_view()["B"]["model"] == "the-main"


def test_the_reply_itself_is_shown_and_ends_as_before(quiet):
    lines = run(quiet, R.FakeCall(R.Pool({k: [["hello"]] * 4 for k in R.KEYS})))
    assert lines[0]["kind"] == "calling" and "background" not in lines[0]
    assert "A" not in state._activities_view()
