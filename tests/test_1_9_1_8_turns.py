"""1.9.1.8 (blocks B and C): models are asked in turns, and an account or a model on the user's machine is patient.

Block B (his Agent Zero with an account or a local server as main, found 2026-12-27): the main is *patient*: it is never
left for being slow, and nothing else is asked beside its request. The list (turn 1) is asked only when the main cannot be:
it refused, or it is out of the day. Block C ("Reserve"): the models the user marked are turn 1; they are asked when nobody
of turn 0 can be asked, or after RESERVE_S with every request silent. With no mark and no patient main nothing changes.

One reply through the real core in virtual time (the driver is ``proto/hard_cases.py`` of the study, made small).
"""
from __future__ import annotations

from decide_under_test import D, FakeStats, VClock

M, A, B, L1, L2 = "g:main", "g:good-a", "g:good-b", "g:lite-1", "g:lite-2"
FIRST = {M: 3.0, A: 6.0, B: 8.0, L1: 1.5, L2: 1.2}
BUSY, MUTE = ("503", 1.0), ("ok", 90.0)


def world(**kw):
    out = {e: ("ok", s) for e, s in FIRST.items()}
    out.update({{"main": M, "a": A, "b": B, "l1": L1, "l2": L2}[n]: v for n, v in kw.items()})
    return out


def run(wld, reserve=(), account=False, steps=1, keys=6, t_max=200, worlds=None, gap=2, hear=False):
    """Every request of ``steps`` replies: [(won_by, seconds, [(t, model, role)])]. ``hear``: a request sent to be heard
    (``WHY_TRY``) that lost shows its first word after the win, as in both ports."""
    clk = VClock()
    led = D.Ledger(clk, clk.wall)
    stats = FakeStats({e: (18, 20) for e in FIRST}, {e: [s * f for f in (.7, .8, .9, 1, 1, 1.1, 1.2, 1.5, 2, 2.5)] for e, s in FIRST.items()})
    ks = tuple(f"k{i}" for i in range(keys))
    cands = []
    for e in (M, A, B, L1, L2):
        own = account and e == M
        turn = (0 if e == M else 2 if e in reserve else 1) if account else int(e in reserve)
        cands.append(D.Candidate(entry=e, domain="acc" if own else "d", keys=("own",) if own else ks, main=(e == M),
                                 turn=turn, patient=own))
    out, heard = [], []

    def listen():
        for t, leg in [h for h in heard if h[0] <= clk()]:
            heard.remove((t, leg))
            D.note_heard(led, leg.entry, leg.key, D.HEARD_OK, "c", leg.domain, at=t, first_at=t, sent_at=leg.started_at)

    for i in range(steps):
        wld = worlds[i] if worlds else wld
        cs = D.CallState(conv="c", started_at=clk.t if hasattr(clk, "t") else clk(), fan=D.fan_copies(True, False, 3))
        t0, sent, pend, won = clk(), [], [], None
        while clk() - t0 < t_max and won is None:
            listen()
            act = D.next_action(cs, cands, led, stats, clk())
            if act.do == "raise":
                won = ("raise", clk() - t0)
                break
            if act.do == "send":
                n = sum(1 for x in sent if x[1] == act.entry)
                spec = wld[act.entry]
                kind, dt = spec(clk() - t0, n) if callable(spec) else spec
                leg = cs.open(act, act.key, clk())
                led.sent(act.entry, act.key, cs.conv, act.domain, at=clk(), role=act.role, bucket=act.bucket, lead=None)
                sent.append((round(clk() - t0, 1), act.entry, act.role))
                pend.append((clk() + dt, kind, leg))
                continue
            nxt = min([p[0] for p in pend] + [act.until if act.until is not None else 1e18])
            clk.advance(max(1e-6, nxt - clk()))
            for p in sorted([p for p in pend if p[0] <= clk()], key=lambda p: p[0]):
                pend.remove(p)
                _t, kind, leg = p
                if leg in cs.legs:
                    cs.legs.remove(leg)
                if kind == "ok":
                    D.note_win(cs, cands, led, stats, leg.entry, leg.key, clk())
                    won = (leg.entry, clk() - t0)
                    break
                k = {"503": D.MODEL_BUSY, "day": D.DAY_SPENT, "refuse": D.BILLING}[kind]
                r = D.Refusal(k, leg.entry, leg.key, at=clk(), retry_after_s=80000.0 if k != D.MODEL_BUSY else None)
                D.note_refusal(cs, led, r, leg, leg.domain)
        out.append((won or ("none", t_max), sent))
        heard += [(t, leg) for t, kind, leg in pend if hear and kind == "ok" and leg.why == D.WHY_TRY]
        clk.advance(gap)
        listen()
    return out


def asked(res):
    return {e for _t, e, _r in res[0][1]}


# ---- with no mark and no patient main nothing changes -------------------------------------------------------------
def test_no_mark_a_calm_reply_is_answered_by_the_main_as_before():
    (won, sent), = run(world())            # 1.9.1.7 also races the quick Lite beside it: that is the speed rule, unchanged
    assert won[0] == M and asked([(won, sent)]) <= {M, L1, L2}


def test_no_mark_a_busy_main_goes_to_the_list_at_once():
    (won, sent), = run(world(main=BUSY))
    assert won[0] != M and won[1] < 6.0


# ---- block C: the Reserve ---------------------------------------------------------------------------------------
def test_reserve_is_not_asked_while_the_good_ones_answer():
    res = run(world(main=BUSY), reserve=(L1, L2))
    assert res[0][0][0] in (A, B) and not asked(res) & {L1, L2}


def test_reserve_opens_after_five_seconds_of_silence():
    (won, sent), = run(world(main=MUTE, a=MUTE, b=MUTE), reserve=(L1, L2))
    first = [t for t, e, _r in sent if e in (L1, L2)]
    assert first and 4.9 <= first[0] <= 5.6, sent
    assert won[0] in (L1, L2) and won[1] < 9.0


def test_reserve_opens_at_once_when_nobody_before_it_can_be_asked():
    (won, sent), = run(world(main=BUSY, a=BUSY, b=BUSY), reserve=(L1, L2))
    assert won[0] in (L1, L2) and won[1] < 5.0, (won, sent)


def test_reserve_opens_when_the_day_of_the_good_ones_is_over():
    (won, sent), = run(world(main=("day", .3), a=("day", .3), b=("day", .3)), reserve=(L1, L2), keys=2)
    assert won[0] in (L1, L2) and won[1] < 12.0, (won, sent)


def test_every_model_marked_is_as_if_none_were():
    plain = run(world())[0]
    marked = run(world(), reserve=(M, A, B, L1, L2))[0]
    assert [r for _t, _e, r in plain[1]] == [r for _t, _e, r in marked[1]] and plain[0][0] == marked[0][0]


def test_a_marked_model_is_back_in_turn_zero_of_the_next_step():
    res = run(world(main=BUSY, a=BUSY, b=BUSY), reserve=(L1, L2), steps=3)
    assert all(w[0] in (L1, L2) for w, _s in res)


# ---- block B: an account or a local model as the main ------------------------------------------------------------
def test_an_account_that_thinks_a_minute_keeps_its_turn_and_nothing_leaves_beside_it():
    (won, sent), = run(world(main=("ok", 60.0)), account=True)
    assert won[0] == M and {e for _t, e, _r in sent} == {M}, (won, sent)


def test_an_account_at_its_limit_hands_the_reply_to_the_list_at_once():
    (won, sent), = run(world(main=("refuse", .3)), account=True)
    assert won[0] in (A, B, L1, L2) and won[1] < 6.0, (won, sent)


def test_an_account_at_its_limit_and_a_silent_list_still_gets_a_reply():
    (won, sent), = run(world(main=("refuse", .3), a=MUTE, b=MUTE), account=True, reserve=(L1, L2))
    assert won[0] in (L1, L2) and won[1] < 12.0, (won, sent)


def test_an_account_at_its_limit_keeps_the_list_over_three_steps():
    res = run(world(main=("refuse", .3)), account=True, steps=3)
    assert all(w[0] != M and w[1] < 6.0 for w, _s in res), res


def test_an_account_that_answers_is_the_only_one_asked():
    (won, sent), = run(world(), account=True)
    assert won[0] == M and {e for _t, e, _r in sent} == {M}
