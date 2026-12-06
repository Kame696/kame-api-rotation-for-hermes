"""1.9.0.7 - older tests whose subject the plan deletes, each with the rule that replaced it and the new test that
keeps the product promise (PLAN_1.9.0.7.md section 2: "An old test whose assertion encodes a mechanism this plan
deletes is retired, with one row in RETIRED_1_9_0_7.md").

The table a reviewer reads is ``tests/RETIRED_1_9_0_7.md``; the exact node ids, each with its reason's name,
are ``retired_1907_ids.txt``.
``conftest.py`` skips them; ``KAME_RUN_RETIRED=1`` runs them (how a retirement is checked to still be needed).
Anything failing that is NOT listed here is a real failure.
"""
from __future__ import annotations

from pathlib import Path

# --- the rules that replaced each deleted mechanism ---------------------------------------------------------------

HEDGE = ("the hedge triggers, budget and token bucket (should_hedge, stream_triggers, may_start_backup, the Saver / "
         "Balanced / Faster legs, the backup at twice the usual first word) are deleted (H8); legs come from the "
         "decision core L1-L9 (core/decide.py) - test_1_9_0_7_decide_legs.py, test_1_9_0_7_walk_stream.py, "
         "test_1_9_0_7_calls_every_leg.py")
HANDOVER = ("handing a reply to Hermes' fallback while KAME could still serve it (_maybe_hand_over, the hand-over "
            "memo, walk permits, the hand-over text) is deleted: KAME walks the whole list inside its own call and "
            "hands over only for an entry it cannot serve, with no text (H5, H7) - test_1_9_0_7_walk_stream.py, "
            "test_1_9_0_7_foreign_handover.py, test_1_9_0_7_walk_replay.py")
STANDIN = ("the stand-in circle, the slow bound and the wrap-around (_StandIn, _KameCircle, _stand_in_for, the slow "
           "hand-over, the circle back to the best model) are deleted: the core ranks the list at every step "
           "(R1-R6, R1a for a slow main) - test_1_9_0_7_decide_rank.py, test_1_9_0_7_decide_slow_main.py, "
           "test_1_9_0_7_walk_stream.py")
BUSY = ("the per-model busy window and its timers (the knock, the start probe, the storm tail, the busy cross, the "
        "reopen, the two-keys-busy rule) are replaced by the core's model state: a 503 moves the reply to the next "
        "ranked model at once with no other key of that model, and the busy model is probed beside a working reply "
        "on PROBE_S or retried on ONLY_RETRY_S - test_1_9_0_7_decide_table.py, test_1_9_0_7_decide_rank.py (R6), "
        "test_1_9_0_7_decide_wait.py, test_1_9_0_7_walk_stream.py::test_a_503_moves_the_model_with_no_second_key_of_it")
RETEST = ("remembered trouble's start rule and retest schedule (risky, retest_due, risky_entry, the retest beside, "
          "the judged start probe) are deleted (H8): warm sick models rank last by answer rate (R4) and busy ones "
          "are probed on PROBE_S (R6) - test_1_9_0_7_decide_rank.py")
RESCUE = ("the quiet guard and the rescue legs (a reply silent mid-thought asked again on another key, then the "
          "next model) are replaced by the core: the provisional winner at a reasoning chunk, a silent leg is "
          "never cut while no leg won (L7) and is dead only past LEG_CEILING_S - test_1_9_0_7_decide_legs.py::"
          "test_l7_a_silent_leg_is_never_cut_while_no_leg_won, test_1_9_0_7_walk_stream.py::"
          "test_a_silent_leader_keeps_its_leg_until_the_second_leg_answers")
PACE = ("the payload pace (failures/0034) is deleted: the identical-payload refusal is the core's lock per "
        "conversation and domain (LOCK_HOLD_S, MIN_COPY_GAP_S) - test_1_9_0_7_decide_lock.py, "
        "test_1_9_0_7_walk_stream.py::test_an_identical_refusal_holds_google_while_another_provider_answers_at_once")
NONSTREAM = ("core/nonstream_guard.py is deleted (catalog review: KAME replaces no part of Hermes): a non-streaming "
             "call is walked inside the call and Hermes' timer stays as Hermes set it (H6) - "
             "test_1_9_0_7_nonstream_host.py")
SESSION = ("core/session_key.py, the private session reader, is deleted: the conversation id is the public "
           "get_session_env and the cron bound current_cron_execution (H8b) - test_1_9_0_7_public_seams.py")
SWITCH_ROOM = ("core/switch_room.py is deleted (catalog review): KAME never hands Hermes a reply it can serve, so "
               "Hermes needs no extra room for switches - test_1_9_0_7_foreign_handover.py, "
               "test_1_9_0_7_no_core_replacement.py")
QUIET = ("core/fallback_quiet.py is deleted (catalog review): Hermes never switches for a reply KAME carries, so it "
         "posts no notice to quiet - test_1_9_0_7_foreign_handover.py, test_1_9_0_7_no_core_replacement.py")

WAIT = ("the give-up exits of a capacity refusal are deleted (the recovery wait's `_wait_for_recovery` seam, the "
        "pool-resting raise, the 5xx storm that ended the call): PLAN rule 3, never ending a reply for capacity - the "
        "core waits and asks again, keeping the model while text is shown. The exits that remain keep what was "
        "shown (an interrupt: test_v1_8_0_0_invariants::TestI3::test_an_interrupt_after_a_cut_keeps_what_was_shown, "
        "green) and never say 'try again' - test_1_9_0_7_walk_replay.py, test_1_9_0_6_never_end.py storms (green), "
        "test_1_9_0_7_decide_wait.py")
AUX = ("H10 replaced when a background job stops: the job rides the walk, so a busy or refused key no longer stops "
       "it while another model can take it (two busy keys, a dry key, a busy window and quota pressure were the "
       "old stop triggers); a cosmetic job never waits for a busy, resting or spent list, an important one never "
       "past its time, the 30 s memo and the lane stop are kept - test_1_9_0_7_aux_buckets.py")
CATALOG = ("Kame696/kame-api-rotation-for-hermes#3 (Hermes catalog): the default speech and transcription models were "
           "read from Hermes internals (tools.tts_tool_providers.DEFAULT_GEMINI_TTS_MODEL, agent.auxiliary_client."
           "_API_KEY_PROVIDER_AUX_MODELS); KAME uses constants of its own, the user's model setting still wins - "
           "test_1_9_0_7_catalog_review3.py")
COPIES = ("L5 (B0.4 C4): a copy of a conversation goes to a lock domain at least MIN_COPY_GAP_S after the last one, "
          "and a leg needs fewer than MAX_COPIES_60S copies of its own call on that domain in 60 s (the identical-"
          "payload lock's measured trigger), so a list on one provider is walked at that pace and identical payloads "
          "of several sessions are spaced - test_1_9_0_7_decide_legs.py::test_l5_legs_are_spaced_and_capped_per_60_s, "
          "test_1_9_0_7_walk_replay.py")
PICKERS = ("the transport's pickers (_entry_free, _entry_busy, _refused_widely, _hermes_has_free_after) are deleted: "
           "the core ranks and excludes with a reason (R5: busy, missing, spent, resting, refused, lock) - "
           "test_1_9_0_7_decide_rank.py::test_r5_every_exclusion_has_its_reason, "
           "test_1_9_0_7_decide_table.py::test_model_missing_skips_the_model_for_six_hours")
DEAD = ("repeated timeouts are the core's dead_connection: the next key at once, the key rests DROP_REST_S (5 s under "
        "3 keys), no growing rest ladder - test_1_9_0_7_decide_table.py::"
        "test_dead_connection_takes_the_next_key_at_once_and_the_key_rests; the promise that they never reach "
        "Hermes: test_1_9_0_6_never_end.py::test_repeated_timeouts_on_a_chat_reply_never_reach_hermes (green)")
E34 = ("the race legs these tests built (a cold same-model backup, the cross / probe / widen legs) are deleted "
       "(HEDGE, BUSY); E3 and E4 are kept for every non-lead request of the walk - test_1_9_0_7_leg_quota_group.py::"
       "test_the_same_model_leg_never_takes_a_subscription, ::test_the_same_model_leg_never_takes_a_reserve_key")
MOVED = ("the code this test reads in transport.py's text moved to core/walk.py, which serves every call (H5); the "
         "promise is kept there - test_1_9_0_7_kept_rows.py (the rung on the refusal row, the switch event)")
LEG_GROUP = ("the backup at the race trigger is deleted (HEDGE); the quota-group promise it carried is kept for the "
             "core's same-model leg - test_1_9_0_7_leg_quota_group.py")
# 2026-12-03 (the last red of the 1.9.0.7 suite, each run alone and classified):
RESCUE_MATRIX = (RESCUE + "; the matrix row's 1.5-2 s bound measured the 0.2 s quiet guard. On the core a stall or "
                 "silence gets one same-model backup at the cold trigger (L3, decisions/0004) or the next model at "
                 "its trigger; with one key L8 never puts two legs on it, so the reply waits (PLAN 1.4, B0.4 N4) - "
                 "test_1_9_0_7_matrix.py")
HANDOVER_MATRIX = (HANDOVER + "; the matrix row expected KamePoolResting within 1-2 s - test_1_9_0_7_matrix.py "
                   "(KAME serves the stall itself, a 503 is retried on its schedule)")
BUSY_MATRIX = (BUSY + "; the matrix row expected a key rotation on a 503 (or a third request) - "
               "test_1_9_0_7_matrix.py (a 503 goes to the next model at once, or to the same model on ONLY_RETRY_S)")
COPIES_WATCHDOG = ("L5 (decisions/0003): two copies of one call's request on one model leave MIN_COPY_GAP_S apart, so "
                   "under the old test's 0.5 s quiet bound a continuation waits for the gap (in real use the bound is "
                   "45 s and the gap has long passed) and a tool call asked again whole goes to the list's next model "
                   "at once, where the old test gave no plan - test_1_9_0_7_answer_watchdog.py")
STOP = ("the 1.8.1.8 dispatch shim (tools/legacy_dispatch.py) runs the request on the caller's thread; in 1.9.0.7 "
        "requests run on leg threads, a stop is Hermes' cancel() (InterruptedError) that ends the walk and every leg, "
        "and the shim then calls the host once more (a fourth request it counts); a KeyboardInterrupt inside a leg "
        "thread reads as that stop - test_1_9_0_7_walk_stream.py::test_a_stop_ends_the_walk_and_every_leg")
CHAIN_SIM = ("the 1.8.2.7 chain simulation drives Hermes' own walk by a KamePoolResting raised per resting model (the "
             "pool-resting raise is deleted: WAIT) and puts core/switch_room 'in place' (deleted: SWITCH_ROOM), so its "
             "fixture cannot set up. In 1.9.0.7 KAME ranks the whole list at every step - the main model first and "
             "back the moment it may be asked (R1-R6) - and hands an entry on another provider to Hermes only after "
             "60 s blocked (H7) - test_1_9_0_7_decide_rank.py, test_1_9_0_7_walk_replay.py, "
             "test_1_9_0_7_foreign_handover.py::test_with_an_oauth_entry_a_hand_over_comes_only_after_60_s_blocked_"
             "and_at_most_twice")
KEEPALIVE = ("the two-hour wait drove the deleted recovery wait through a fake-clock seam (WAIT); the walk sends a "
             "keep-alive every KEEPALIVE_S while it waits and never cuts a wait - test_1_9_0_7_walk_stream.py::"
             "test_keep_alives_never_leave_a_longer_gap_than_keepalive_s, test_1_9_0_7_decide_wait.py")
GAP_NEXT_MODEL = ("decisions/0003: two copies of one call's request on one model leave MIN_COPY_GAP_S (2 s) apart, and "
                  "another model leaves at once. After a fast failure on the main that reached Google (a dead "
                  "connection, an empty 200) the list's next model answers at once instead of the main's next key "
                  "2 s later (never idle, P2), and the main is not marked busy: the next reply starts on it (R1). An "
                  "empty 200 on the main is no longer passed on as nothing while the list has a model that answers - "
                  "test_1_9_0_7_fast_failure_hop.py (and its one-model cases: the main's next key after the gap, an "
                  "empty 200 on every key passed on without an error)")
QUOTA_LIVE = ("2026-12-05: /kame-quota's footer said one reading acts, \"longer, never shorter\": a bench widened "
              "after two short readings (escalate.stretch), which nothing has called since 1.8.1.9. The report now "
              "reads the carousel (what rotation acts on, as the panel) and its footer says only what runs, still "
              "separating what acts from the observed tally - test_1_9_0_7_quota_live.py::"
              "test_the_help_and_the_footer_promise_nothing_that_no_longer_runs, "
              "::test_a_resting_key_is_listed_where_the_old_report_said_nothing")
SPEED_WORDS = ("2026-12-06: the Speed labels and help promised a cap from hedge_budget_pct ('Balanced up to 1.1x', "
               "'Faster up to 1.3x', 'at most about 10% / 30% more requests') and a Faster that races sooner and "
               "steps back for 10 minutes. Since 1.9.0.7 nothing reads the budget (HEDGE): the decision core keeps "
               "its charged late-reply legs within a tenth of a model's requests and also sends speed, stall and "
               "probe legs, and one rule sets when a late reply is raced for Balanced and Faster alike. The words "
               "now say what each mode does and the panel's counter shows what was really spent - "
               "test_1_9_0_7_speed_words.py")

# --- whole modules that cannot import (their subject is deleted) --------------------------------------------------

COLLECT_IGNORE = {
    "test_1_9_0_6_non_stream.py": NONSTREAM,
    "test_1_9_0_6_session_key.py": SESSION,
    "test_1_9_0_6_switch_room.py": SWITCH_ROOM,
    "test_1_9_0_6_fallback_quiet.py": QUIET,
    "test_1_9_0_6_identical_payload.py": PACE,   # imports the deleted core.payload_pace (retired whole, PACE)
}

# --- the exact node ids, one per line: ``<node id><TAB><REASON NAME>`` (retired_1907_ids.txt) -----------------------

_REASONS = {name: value for name, value in globals().items() if name.isupper() and isinstance(value, str)}


def _rows() -> dict:
    path = Path(__file__).resolve().parent / "retired_1907_ids.txt"
    if not path.is_file():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        node, _tab, reason = line.partition("\t")
        out[node.strip()] = _REASONS.get(reason.strip(), reason.strip())
    return out


RETIRED: dict = _rows()


def reason_for(nodeid: str) -> str:
    """The 1.9.0.7 retirement reason for ``nodeid`` (or its unparametrized id), or ``""``."""
    return RETIRED.get(nodeid) or RETIRED.get(nodeid.split("[")[0], "")


def ids() -> set:
    return set(RETIRED)
