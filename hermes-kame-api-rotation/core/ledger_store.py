"""1.9.0.7 (H2): the decision core's state for this process, kept on disk, and the stats it reads.

``STORE.ledger()`` is the one ``decide.Ledger`` of the process (monotonic clock for windows and the re-test of a
daily refusal, wall clock for a provider's stated return, shown only). It is loaded from ``ledger.json`` beside ``model-health.json`` the first time it is asked for, and saved
off-thread at most every ``SAVE_EVERY_S`` after ``changed()`` (the pattern of ``model_health``): a reply never waits for
the disk. Hermes profiles share the file the way they share model health: a save merges what is on disk with what this
process knows (a count, a reset or a rest is never lowered by the merge), so a day spent in one profile is spent in the
other. A corrupt or foreign file reads as empty.

``HealthStats`` is the core's ``Stats`` protocol over ``model_health``: ``answer_rate(entry) -> (answered, tried)`` from
the judged outcomes, ``first_word_q(entry, q)`` from the remembered first words (``None`` under ``FIRST_WORDS_MIN``).

Never raises; nothing here sees a key (the core only ever holds fingerprints).
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import decide

logger = logging.getLogger(__name__)

FILE_NAME = "ledger.json"
#: At most one write per this many seconds, on a timer thread (``model_health.SAVE_EVERY_S``).
SAVE_EVERY_S = 2.0


def _merge(disk: Dict[str, Any], mine: Dict[str, Any]) -> Dict[str, Any]:
    """One document from what is on disk and what this process knows. A fact is never weakened: counts, resets,
    rests, missing marks and lock times keep the larger value; learned limits and buckets are joined; this
    process's own leg share wins where both name an entry. A busy state or slow window and its end (a row with n 0:
    an answer, a probe heard, Clear pool) keep whichever is later, so an ended state never comes back from the file;
    after Clear pool here, the rests of a file saved before it are not taken back (1.9.0.7, the owner's 2026-12-05
    "oi": every save brought 2026-12-01's busy rows back)."""
    if not isinstance(disk, dict) or disk.get("schema") != decide.SCHEMA:
        return mine
    out: Dict[str, Any] = dict(mine)

    def rows(doc, name):
        value = doc.get(name)
        return value if isinstance(value, list) else []

    def table(doc, name):
        value = doc.get(name)
        return value if isinstance(value, dict) else {}

    quota: Dict[Tuple[str, str], List[Any]] = {}
    for row in rows(disk, "quota") + rows(mine, "quota"):
        try:
            k, b, day, n, until = row
            key = (str(k), str(b))
            old = quota.get(key)
            if old is None or str(day) > old[2]:
                quota[key] = [key[0], key[1], str(day), int(n), float(until)]
            elif str(day) == old[2]:
                old[3] = max(old[3], int(n))
                old[4] = max(old[4], float(until))
        except Exception:  # noqa: BLE001 - a malformed row is skipped
            continue
    out["quota"] = list(quota.values())

    limits: Dict[str, List[int]] = {}
    for doc in (disk, mine):
        for b, values in table(doc, "limits").items():
            try:
                merged = limits.setdefault(str(b), [])
                for v in values:
                    if int(v) not in merged:
                        merged.append(int(v))
            except Exception:  # noqa: BLE001
                continue
    out["limits"] = {b: v[-decide.LIMITS_KEPT:] for b, v in limits.items()}
    out["buckets"] = dict(table(disk, "buckets"), **table(mine, "buckets"))
    out["shares"] = dict(table(disk, "shares"), **table(mine, "shares"))     # 1.9.1.5: models of one day's count

    def by_first(name, pick):
        seen: Dict[Any, List[Any]] = {}
        for row in rows(disk, name) + rows(mine, name):
            try:
                ident = tuple(row[:2]) if name == "locks" else row[0]
                old = seen.get(ident)
                seen[ident] = list(row) if old is None else pick(old, list(row))
            except Exception:  # noqa: BLE001
                continue
        return list(seen.values())

    out["models"] = by_first("models", lambda a, b: b if float(b[3]) >= float(a[3]) else a)
    out["missing"] = by_first("missing", lambda a, b: b if float(b[1]) >= float(a[1]) else a)
    out["slow"] = [row for row in by_first("slow", lambda a, b: b if float(b[3]) >= float(a[3]) else a)]

    def lock_pick(a, b):
        refused = [x for x in (a[2], b[2]) if x is not None]
        sends = {(round(float(t), 3), str(e), str(k)): [t, e, k] for t, e, k in list(a[4]) + list(b[4])}
        return [a[0], a[1], max(refused) if refused else None, max(float(a[3]), float(b[3])),
                sorted(sends.values(), key=lambda s: float(s[0]))]
    out["locks"] = _live_locks(by_first("locks", lock_pick), mine)

    rests: Dict[Tuple[str, str], List[Any]] = {}
    for row in _rest_rows(disk, mine):
        try:
            k, b, until = row
            old = rests.get((str(k), str(b)))
            if old is None or float(until) > float(old[2]):
                rests[(str(k), str(b))] = [str(k), str(b), float(until)]
        except Exception:  # noqa: BLE001
            continue
    out["rests"] = list(rests.values())
    out["no_cache"] = sorted(set(rows(disk, "no_cache")) | set(rows(mine, "no_cache")))
    windows: Dict[str, int] = {}
    for doc in (disk, mine):
        for e, n in table(doc, "window_le").items():
            try:
                windows[str(e)] = min(windows.get(str(e), int(n)), int(n))
            except Exception:  # noqa: BLE001
                continue
    out["window_le"] = windows
    out["legs"] = dict(table(disk, "legs"), **table(mine, "legs"))
    out["free"], out["day_limits"] = decide.later_said(disk, mine)     # 1.9.1.5: the later word of a provider stands
    return out


def _live_locks(rows: List[Any], mine: Dict[str, Any]) -> List[Any]:
    """1.9.1.6: a lock older than ``LOCK_MEMORY_S`` at this save means nothing (the ledger drops its own), but each save
    took the void ones back from the file: 171 of them since 2026-11-30, 203 of his file's 211 KB."""
    out: List[Any] = []
    for row in rows:
        try:
            last = max(float(t) for t in (row[2], row[3]) if t is not None)
            if float(mine.get("saved_at") or 0.0) - last < decide.LOCK_MEMORY_S:
                out.append(row)
        except Exception:  # noqa: BLE001 - a malformed row is skipped
            continue
    return out


def _rest_rows(disk: Dict[str, Any], mine: Dict[str, Any]) -> List[Any]:
    """The key-rest rows a save merges: both documents', but only this process's after a Clear pool here later than
    the file's save (``cleared`` against ``saved_at``, wall), so the cleared rests do not come back from the file."""
    def rows(doc):
        value = doc.get("rests")
        return list(value) if isinstance(value, list) else []
    try:
        cleared = float(mine.get("cleared") or 0.0) > float(disk.get("saved_at") or 0.0)
    except (TypeError, ValueError):
        cleared = False
    return rows(mine) if cleared else rows(disk) + rows(mine)


class LedgerStore:
    """The process's one ``decide.Ledger`` and its file (see the module docstring)."""

    def __init__(self, directory: Optional[Any] = None, clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time, memory: bool = False) -> None:
        #: ``memory``: no file at all (a transport other than the shipped one: a test's, a tool's)
        self._memory = bool(memory)
        self._directory_override = Path(directory) if directory is not None else None
        self._clock = clock
        self._wall = wall
        self._lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._ledger: Optional[decide.Ledger] = None
        self._path: Optional[Path] = None
        self._dirty = False
        self._timer: Optional[threading.Timer] = None
        self._last_save = -1e9
        self.writes = 0

    def configure(self, directory: Optional[Any] = None) -> None:
        """Point at another directory (tests); forgets the ledger held in memory."""
        with self._lock:
            self._cancel()
            self._directory_override = Path(directory) if directory is not None else None
            self._ledger = None
            self._path = None
            self._dirty = False

    def _directory(self) -> Optional[Path]:
        if self._memory:
            return None
        if self._directory_override is not None:
            return self._directory_override
        try:
            from .model_health import HEALTH

            return HEALTH._directory()
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _read(path: Optional[Path]) -> Dict[str, Any]:
        if path is None:
            return {}
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) and data.get("schema") == decide.SCHEMA else {}
        except Exception:  # noqa: BLE001 - absent or corrupt: empty
            return {}

    def ledger(self) -> decide.Ledger:
        """The process's ledger, loaded from disk the first time, and again when the data directory moved (a new
        HERMES_HOME: another profile's file is another ledger). Never raises."""
        directory = self._directory()
        path = None if directory is None else directory / FILE_NAME
        with self._lock:
            if self._ledger is not None and path == self._path:
                return self._ledger
            if self._ledger is not None and self._dirty and self._path is not None:
                try:   # what the old directory's ledger learned is written there first
                    self._put(self._path, _merge(self._read(self._path), self._ledger.to_json()))
                except Exception:  # noqa: BLE001
                    pass
                self._dirty = False
            ledger = decide.Ledger(self._clock, self._wall)
            self._path = path
            try:
                ledger.from_json(self._read(self._path))
            except Exception:  # noqa: BLE001
                logger.debug("kame: could not load ledger.json; starting empty", exc_info=True)
            self._ledger = ledger
            return ledger

    def changed(self) -> None:
        """The ledger learned something: schedule a save (at most one per ``SAVE_EVERY_S``, never on this thread)."""
        try:
            with self._lock:
                self._dirty = True
                if self._timer is not None:
                    return
                wait = min(SAVE_EVERY_S, max(0.05, SAVE_EVERY_S - (time.monotonic() - self._last_save)))
                timer = threading.Timer(wait, self._timed)
                timer.daemon = True
                self._timer = timer
                timer.start()
        except Exception:  # noqa: BLE001 - no thread to be had: the next change or the exit flush writes it
            with self._lock:
                self._timer = None

    def _cancel(self) -> None:
        if self._timer is not None:
            try:
                self._timer.cancel()
            except Exception:  # noqa: BLE001
                pass
            self._timer = None

    def _timed(self) -> None:
        with self._lock:
            self._timer = None
        self.flush()

    def flush(self) -> None:
        """Write what is pending now (tests, exit), merged with the file."""
        try:
            with self._lock:
                if not self._dirty or self._ledger is None or self._path is None:
                    self._dirty = False if self._path is None else self._dirty
                    return
                ledger, path = self._ledger, self._path
                self._dirty = False
            with self._io_lock:
                disk = self._read(path)
                # what another profile learned joins this process too, and nothing the walk learns meanwhile is lost
                if self._put(path, ledger.join(lambda mine: _merge(disk, mine))):
                    self.writes += 1
            with self._lock:
                self._last_save = time.monotonic()
        except Exception:  # noqa: BLE001
            logger.debug("kame: could not save ledger.json", exc_info=True)

    @staticmethod
    def _put(path: Path, document: Dict[str, Any]) -> bool:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handle, temp = tempfile.mkstemp(prefix=FILE_NAME + ".", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as out:
                    json.dump(document, out, separators=(",", ":"))
                os.replace(temp, path)
            except BaseException:
                try:
                    os.unlink(temp)
                except OSError:
                    pass
                raise
            return True
        except Exception:  # noqa: BLE001
            logger.debug("kame: could not write ledger.json; kept in memory", exc_info=True)
            return False


class HealthStats:
    """The decision core's ``Stats`` over ``model_health`` (PLAN 1.2). ``identity_of(entry)`` names the pool a list
    entry is kept under (a region suffix), ``reasoning_of(entry)`` its first-word class; both default to the entry
    itself and the plain class. Never raises."""

    def __init__(self, health: Any = None, identity_of: Optional[Callable[[str], Optional[str]]] = None,
                 reasoning_of: Optional[Callable[[str], Optional[bool]]] = None) -> None:
        if health is None:
            from .model_health import HEALTH as health  # noqa: N811
        self.health = health
        self._identity_of = identity_of
        self._reasoning_of = reasoning_of

    def _ident(self, entry: str) -> str:
        try:
            named = self._identity_of(entry) if self._identity_of is not None else None
        except Exception:  # noqa: BLE001
            named = None
        return str(named or entry)

    def _reasoning(self, entry: str) -> bool:
        try:
            return bool(self._reasoning_of(entry)) if self._reasoning_of is not None else False
        except Exception:  # noqa: BLE001
            return False

    def answer_rate(self, entry: str) -> Tuple[int, int]:
        try:
            from .decide import RATE_FRESH_S     # 1.9.0.9: a storm's record stops ranking a model after it

            failed, total = self.health.summary(self._ident(entry), max_age_s=RATE_FRESH_S)
            return int(total) - int(failed), int(total)
        except Exception:  # noqa: BLE001
            return 0, 0

    def first_word_q(self, entry: str, q: float) -> Optional[float]:
        try:
            from .model_health import FIRST_WORDS_MIN

            words = list(self.health.first_words(self._ident(entry), self._reasoning(entry)))
            if len(words) < FIRST_WORDS_MIN:
                return None
            return float(words[min(len(words) - 1, int(len(words) * float(q)))])
        except Exception:  # noqa: BLE001
            return None


STORE = LedgerStore()
try:
    import atexit

    atexit.register(STORE.flush)
except Exception:  # noqa: BLE001  # pragma: no cover
    pass

__all__ = ["STORE", "LedgerStore", "HealthStats", "FILE_NAME", "SAVE_EVERY_S"]
