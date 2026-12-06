"""Adaptive hedging — the latency, first-word and quiet statistics of each model.

1.9.0.7 (H8): the decisions that used these numbers (``should_hedge``, ``stream_triggers``, ``may_start_backup`` and
the token bucket) are gone. The decision core (``core.decide``) decides every leg now; this module keeps the data it
reads (first words, quiet gaps, latency). The history below is the 1.8 design, kept for the numbers it explains.

Inspired by gRPC request hedging, hedge-python (PyPI), and "The Tail at
Scale" (Dean & Barroso, CACM 2013): a backup leg is sent only when the
current call exceeds the learned **p90** time-to-first-token for this
pool:model. The first response wins; the backup is cancelled.

changes from the design pass:

* **Buckets per (identity, mode, class).** A stream's TTFT and a
  non-stream's total time are different random variables (total grows
  with output length), and a thinking model's answer time is a different
  beast again — each gets its own samples and its own threshold, so a long
  thinking phase never triggers a backup and a huge completion never
  normalises a short one.
* **Cold-start thresholds per class.** With no samples yet, a call slower
  than 6s (normal) / 30s (thinking) still hedges — conservative numbers
  that only catch genuinely stuck calls, never a merely slow first answer.
* **Censored loser samples.** A primary that lost a race was slower than
  the winner's time, which is a lower bound, not a measurement — it is
  added as one, so survivorship bias cannot drag the threshold down and
  make the hedger hedge ever more (the feedback loop the design warned
  about).
* **429 back-pressure.** A hedge leg that gets a per-minute refusal
  penalises the budget and cools hedges for this identity for 60s —
  hedging into a rate-limited pool deepens the very exhaustion that made
  the primary slow.
* **Settings-driven.** Quantile, budget percent, burst, max legs and both
  cold thresholds read from settings at decision time, so a panel edit
  applies without a restart. ``hedge_mode`` picks off / adaptive / max:
  ``max`` fires legs from dispatch for latency-critical work, auto-
  downgrading for ten minutes when 429 pressure rises.

Key design constraints (unchanged from v2):

- Works with the existing carousel's select() — each leg gets a properly
  stamped key from the pool, respecting anti-dogpile.
- Budget: a per-identity **token bucket** limits hedge traffic to ~10% of
  calls, burst capped. Follows the hedge-python pattern.
- Disabled automatically under 429 pressure.
- Every leg is classified on failure; a cancelled leg is counted as
  dispatched quota but never benched (``Outcome.CANCELLED``).
- p90 rather than p95 — hedge-python's default, better for tail latency.

References
----------
* hedge-python: DDSketch + token bucket, fires at p90
* gRPC A6 proposal: hedgingDelay (time-based, complementary approach)
* "Stragglers Not Failures": adaptive DDSketch + token bucket, 74% p99 reduction
* Dean & Barroso "The Tail at Scale" (CACM 2013)
"""

from __future__ import annotations

import math
import re
import threading
import time
from typing import Any, Dict, Optional, Tuple

__all__ = ["HedgeTracker", "HEDGE_TRACKER", "reasoning_model", "bucket_key"]

#: After this many samples the percentile estimate is trusted. Below it,
#: the cold-start thresholds decide.
_MIN_SAMPLES = 20

#: Samples kept per bucket; the age window below does the real pruning.
_MAX_SAMPLES = 200

#: A sample older than this stops counting; stale data from a different
#: context is worse than the cold start.
_SAMPLE_WINDOW_S = 1800.0

#: A hedge leg refused with a per-minute 429 cools hedging for this long.
_HEDGE_COOLDOWN_S = 60.0

#: ``max`` mode (shown as "Faster") steps back to Balanced for this long on a model after a
#: quota refusal on any of its keys (1.8.2.9, decisions/0031 J3).
_MAX_MODE_PENALTY_S = 600.0


#: 1.8.4.3 (H2): the quiet bound of a model with no recorded gaps, and its clamp once there are. The cold
#: bound is the ceiling: a healthy reply writing a large tool call showed 11.9 s of quiet (second review R3).
_QUIET_COLD_S = 20.0
_QUIET_MIN_SAMPLES = 10
_QUIET_MIN_S = 8.0
_QUIET_MAX_S = 20.0
#: 1.8.4.3 (L4): the bound follows the model. Never shorter than this multiple of a quiet the model has shown
#: in at least two replies and at least one reply in ten; never longer than the ceiling.
_QUIET_CEILING_S = 90.0
_QUIET_FOLLOW = 1.25


def bucket_key(identity: str, stream: bool, reasoning: bool) -> str:
    """The full bucket id: identity + mode + class, pipe-separated."""
    mode = "ttft" if stream else "total"
    cls = "reasoning" if reasoning else "std"
    return f"{identity}|{mode}|{cls}"


#: 1.8.2.4. Gemini 2.5 and every later generation think by default; only the
#: ``-lite`` tiers ship with thinking off. Their names never say "thinking",
#: so 1.8.2.3 classed the owner's own pool as a plain model and gave it the
#: 6 s cold threshold meant for answers that do not reason first.
_GEMINI_THINKS = re.compile(r"gemini-(?:2\.5|[3-9](?:\.\d+)?)(?![\d.])")

#: 1.8.2.4. Request fields that switch thinking on whatever the model's name.
_THINKING_FIELDS = ("reasoning_effort", "reasoning", "thinking", "thinking_config")


def _asks_for_thinking(kwargs: Any) -> bool:
    """Whether the request itself turns thinking on (top level or ``extra_body``)."""
    if not isinstance(kwargs, dict):
        return False
    for where in (kwargs, kwargs.get("extra_body") or {}):
        if not isinstance(where, dict):
            continue
        for name in _THINKING_FIELDS:
            value = where.get(name)
            if value in (None, False, "", "none", "off", 0):
                continue
            if isinstance(value, dict) and value.get("type") == "disabled":
                continue
            return True
    return False


def reasoning_model(model: str, kwargs: Any = None) -> bool:
    """Whether this call is a thinking call: from the model's name, or from
    the request asking for thinking.

    First match wins. Explicit budget-zero thinking still counts for a
    family that thinks — a model *family* that thinks is classed by family.
    """
    if _asks_for_thinking(kwargs):
        return True
    text = str(model or "").strip().lower()
    if not text:
        return False
    for token in ("o1", "o3", "o4", "r1", "qwq", "deepseek-reasoner",
                  "thinking", "gpt-5", "magistral", "reasoning"):
        if token in text:
            return True
    if _GEMINI_THINKS.search(text) and "lite" not in text:
        return True
    return False


class HedgeTracker:
    """Decides whether a hedge should be sent, per identity/mode/class."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # bucket -> list of (monotonic, latency_s)
        self._samples: Dict[str, list] = {}
        # bucket -> int
        self._hedge_count: Dict[str, int] = {}
        # identity -> monotonic time until which hedging is cooled down
        self._cool_until: Dict[str, float] = {}
        # identity -> monotonic time until which "max" mode is downgraded
        self._max_downgraded_until: Dict[str, float] = {}
        # 1.8.4.3 (H2): identity -> the longest quiet gap (s) of each answered raced reply
        self._quiet: Dict[str, list] = {}

    # -- settings read (call-time, never cached at import) ----------------

    @staticmethod
    def _setting(name: str, default: float) -> float:
        try:
            from .. import settings as _s
            return _s.number(name, default)
        except Exception:
            return default

    @staticmethod
    def _mode() -> str:
        try:
            from .. import settings as _s
            return str(_s.text_value(_s.HEDGE_MODE) or "adaptive")
        except Exception:
            return "adaptive"

    # -- recording -----------------------------------------------------------

    def record_latency(
        self,
        identity: str,
        latency_s: float,
        *,
        stream: bool = False,
        reasoning: bool = False,
        censored: bool = False,
        now: Optional[float] = None,
    ) -> None:
        """Record one observation for this identity's bucket.

        ``censored`` is a race loser's lower bound: kept for the percentile as-is (it may only ever push the
        threshold up), never allowed to lower it. 1.9.0.7 (H8): no hedge token is earned any more.
        """
        if latency_s < 0 or not math.isfinite(latency_s):
            return
        now = time.monotonic() if now is None else now
        key = bucket_key(identity, stream, reasoning)
        with self._lock:
            samples = self._samples.setdefault(key, [])
            samples.append((now, latency_s))
            if len(samples) > _MAX_SAMPLES:
                samples[:] = samples[-_MAX_SAMPLES:]

    def note_slow_call(self, identity: str, *, stream: bool, reasoning: bool,
                       elapsed_s: float, now: Optional[float] = None) -> None:
        """A call that was slow (hedged or not) still teaches the bucket."""
        self.record_latency(identity, elapsed_s, stream=stream, reasoning=reasoning, now=now)

    # -- the threshold -------------------------------------------------------

    def threshold(self, identity: str, *, stream: bool, reasoning: bool,
                  now: Optional[float] = None) -> Optional[float]:
        """The hedge trigger for this bucket, or ``None`` when it would
        mean "never hedge" (no data and cold-start disabled)."""
        now = time.monotonic() if now is None else now
        key = bucket_key(identity, stream, reasoning)
        cold = self._setting(
            "hedge_cold_reasoning_s" if reasoning else "hedge_cold_s",
            30.0 if reasoning else 6.0,
        )
        factor = 1.0      # 1.9.0.7 (H8): Faster's 3/4 factor went with the hedge decision
        with self._lock:
            samples = self._samples.get(key, [])
            recent = [l for t, l in samples if now - t < _SAMPLE_WINDOW_S]
            if len(recent) < _MIN_SAMPLES:
                # Cold start. Samples older than the window are evidence of
                # a different context, not of this one: they are never
                # fallback material (a stale threshold hedges wrong on both
                # sides — too eager for a faster pool, too shy for slower).
                return cold * factor if cold > 0 else None
            recent.sort()
            pct = self._setting("hedge_quantile", 90.0) / 100.0
            idx = min(len(recent) - 1, int(len(recent) * pct))
            learned = recent[idx]
            # clamp the learned threshold to [cold, 4*cold] so a single
            # pathological sample window cannot turn hedging off entirely
            # or make it fire on every call
            if cold > 0:
                return min(max(learned, cold * 0.5), cold * 4.0) * factor
            return learned * factor

    def percentile(self, identity: str, *, now: Optional[float] = None,
                   pct: float = 0.90, stream: bool = False, reasoning: bool = False) -> Optional[float]:
        """Compatibility alias: the p90 threshold for this identity's bucket."""
        return self.threshold(identity, stream=stream, reasoning=reasoning, now=now)

    # keep the v2 alias working for the transport's existing call sites
    def p95(self, identity: str, *, now: Optional[float] = None) -> Optional[float]:
        return self.threshold(identity, stream=False, reasoning=False, now=now)

    def first_word_stats(self, identity: str, *, reasoning: bool) -> Optional[Tuple[float, float]]:
        """``(median, p95)`` of this model's learned first-word times, or ``None``.

        1.8.2.8 (decisions/0028): the automatic first-token wait and the
        automatic model switch are both sized from it. ``None`` until
        ``_MIN_SAMPLES`` exist, so a cold model uses the caller's own number.
        """
        key = bucket_key(identity, True, reasoning)
        with self._lock:
            recent = sorted(l for t, l in self._samples.get(key, []))
        if len(recent) < _MIN_SAMPLES:
            # 1.9.0.4 (R1): what the disk remembers (a restart, or a model that rarely answers); memory with
            # enough samples still wins above.
            try:
                from .model_health import HEALTH
                return HEALTH.first_word_stats(identity, bool(reasoning))
            except Exception:
                return None
        median = recent[len(recent) // 2]
        p95 = recent[min(len(recent) - 1, int(len(recent) * 0.95))]
        return median, p95

    def record_quiet(self, identity: str, seconds: float) -> None:
        """1.8.4.3 (H2): the longest gap between two working chunks (reasoning, text, a tool call) of an
        answered raced reply, before its first VISIBLE chunk. A healthy model that thinks shows gaps of
        about two seconds; the quiet bound is sized from this model's own."""
        try:
            value = float(seconds)
        except (TypeError, ValueError):
            return
        if value < 0 or not math.isfinite(value):
            return
        with self._lock:
            samples = self._quiet.setdefault(identity, [])
            samples.append(value)
            if len(samples) > _MAX_SAMPLES:
                samples[:] = samples[-_MAX_SAMPLES:]

    def seed_quiet(self, identity: str, samples) -> int:
        """1.8.4.3 (F4): give this model's quiet gaps its recorded history. Only into an empty list (live
        samples always win), at most ``_MAX_SAMPLES``. Returns how many were added."""
        values = [float(s) for s in list(samples)[-_MAX_SAMPLES:]
                  if isinstance(s, (int, float)) and math.isfinite(s) and s > 0]
        with self._lock:
            bucket = self._quiet.setdefault(identity, [])
            if bucket or not values:
                return 0
            bucket.extend(values)
            return len(values)

    def quiet_bound(self, identity: str, reasoning: bool = False) -> float:
        """1.8.4.3 (H2): how long a reply may stay quiet after it started thinking, with nothing shown,
        before a rescue leg is asked. ``base`` is ``clamp(3 x p95 of this model's recorded quiet gaps, 8 s,
        20 s)``, ``_QUIET_COLD_S`` until ``_QUIET_MIN_SAMPLES`` gaps exist. 1.8.4.3 (L4): the bound follows the
        model - never shorter than ``_QUIET_FOLLOW`` x the k-th largest gap, k = max(2, ceil(n / 10)) (a quiet
        shown in at least two replies and at least one in ten), never above ``_QUIET_CEILING_S``. One odd
        reply never moves it. ``reasoning`` is kept for symmetry with the other bounds; gaps are learned per
        model, whatever its class."""
        with self._lock:
            recent = sorted(self._quiet.get(identity, []))
        n = len(recent)
        follow = None
        if n >= 2:
            k = max(2, math.ceil(n / 10))
            follow = _QUIET_FOLLOW * recent[n - k]
        if n < _QUIET_MIN_SAMPLES:
            base = _QUIET_COLD_S
        else:
            p95 = recent[min(n - 1, int(n * 0.95))]
            base = min(_QUIET_MAX_S, max(_QUIET_MIN_S, 3.0 * p95))
        bound = base if follow is None else min(_QUIET_CEILING_S, max(base, follow))
        return float(bound)

    def seed_stream(self, identity: str, samples, *, reasoning: bool,
                    now: Optional[float] = None) -> int:
        """Give this model's stream bucket its recorded first-word times.

        Only into an empty bucket (live samples always win), at most
        ``_MAX_SAMPLES``. Seeded samples teach the trigger; they never refill
        the backup budget — only answered calls in this process do.
        Returns how many were added.
        """
        now = time.monotonic() if now is None else now
        key = bucket_key(identity, True, reasoning)
        values = [float(s) for s in list(samples)[-_MAX_SAMPLES:]
                  if isinstance(s, (int, float)) and math.isfinite(s) and s > 0]
        with self._lock:
            bucket = self._samples.setdefault(key, [])
            if bucket or not values:
                return 0
            bucket.extend((now, value) for value in values)
            return len(values)


    def fires_from_dispatch(self, identity: str, *, now: Optional[float] = None) -> bool:
        """Always ``False`` since 1.8.2.9, kept for callers.

        Until 1.8.2.8 the top speed setting sent a second request at the first instant of EVERY
        reply, without consulting the budget (2x, up to 3x), and burned a 14-key Gemini pool
        in four messages. Faster now waits for the same kind of late first word as Balanced,
        only a notch sooner (decisions/0031)."""
        return False

    def note_quota_refusal(self, identity: str, *, now: Optional[float] = None) -> None:
        """A key of this model was refused for quota (per-minute, rate limit, daily, credit).

        On ANY leg - the main request, a backup, a raced model, a circle probe. Faster steps
        back to Balanced for this model for ten minutes (``_MAX_MODE_PENALTY_S``); every further
        refusal pushes the end out again, and it returns by itself afterwards. Only a dict write,
        and only on a failure: a reply that goes well never reaches it."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._max_downgraded_until[identity] = now + _MAX_MODE_PENALTY_S

    def faster_paused_for(self, identity: str, *, now: Optional[float] = None) -> float:
        """Seconds Faster is still stepped back on this model (0 when it is in force)."""
        now = time.monotonic() if now is None else now
        return max(0.0, self._max_downgraded_until.get(identity, 0.0) - now)

    # -- diagnostics and pressure --------------------------------------------

    def note_hedge(self, identity: str, *, now: Optional[float] = None) -> None:
        """Record that a hedge was sent."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._hedge_count[identity] = self._hedge_count.get(identity, 0) + 1

    def note_hedge_429(self, identity: str, *, now: Optional[float] = None) -> None:
        """A hedge leg was refused with a per-minute 429.

        Cools hedging for this identity for a minute and auto-downgrades ``max`` mode for ten minutes.
        """
        now = time.monotonic() if now is None else now
        with self._lock:
            self._cool_until[identity] = now + _HEDGE_COOLDOWN_S
            self._max_downgraded_until[identity] = now + _MAX_MODE_PENALTY_S

    def hedge_count(self, identity: str) -> int:
        with self._lock:
            return self._hedge_count.get(identity, 0)

    def clear(self) -> None:
        with self._lock:
            self._samples.clear()
            self._hedge_count.clear()
            self._cool_until.clear()
            self._max_downgraded_until.clear()
            self._quiet.clear()

    def snapshot(self) -> Dict[str, object]:
        """For the panel: per-bucket threshold, samples, budget, cooldown."""
        now = time.monotonic()
        out: Dict[str, object] = {}
        with self._lock:
            for key, samples in self._samples.items():
                recent = [l for t, l in samples if now - t < _SAMPLE_WINDOW_S]
                out[key] = {
                    "samples": len(recent),
                    "budget_tokens": None,          # 1.9.0.7 (H8): no token bucket; the core spaces the legs
                    "hedges": self._hedge_count.get(key.split("|", 1)[0], 0),
                    "cooling": now < self._cool_until.get(key.split("|", 1)[0], 0.0),
                }
        return out


#: Module-level singleton.
HEDGE_TRACKER = HedgeTracker()
