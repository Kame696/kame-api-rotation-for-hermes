"""1.9.0.8 - two threads closing one call write one closing row (STATE open item 3, CI 47716870784).

``transport._close_row`` read ``_kame_closed`` and then set it, without a lock: a walk thread and the caller's
thread ending the same call at once could both read ``False`` and both write a ``record_type: close`` row (a log
row only; no reader counts it, but ``calls.jsonl`` then says the call ended twice). This call makes both threads
read ``_kame_closed`` before either sets it, which is the interleaving a lock rules out.
"""
from __future__ import annotations

import threading
import time

from tests import test_1_9_0_2_closing_row as CR

fresh = CR.fresh
rows = CR.rows


class RacingCall(CR.C.RefusingCall):
    """Both threads read ``_kame_closed`` together and act on what they read a moment later, as a busy CPU can."""

    def __init__(self):
        super().__init__()
        self._kame_call_id = "race-1"
        self.identity = CR.R.IDENTITY
        self.__dict__["_closed"] = False
        self.__dict__["_meet"] = threading.Barrier(2)

    @property
    def _kame_closed(self):
        try:
            self.__dict__["_meet"].wait(timeout=0.5)
        except threading.BrokenBarrierError:
            pass
        seen = self.__dict__["_closed"]
        time.sleep(0.05)          # the gap between the check and the set, held open
        return seen

    @_kame_closed.setter
    def _kame_closed(self, value):
        self.__dict__["_closed"] = value


def test_two_threads_closing_one_call_write_one_row(fresh, rows):
    call = RacingCall()
    threads = [threading.Thread(target=fresh._close_row, args=(call, ValueError(f"end {i}"))) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert len(CR.closes(rows, call)) == 1
