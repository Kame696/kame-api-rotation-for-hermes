"""Proving the plugin on disk is a whole plugin, before it claims to be one.

This module exists because of ten days that were spent debugging code that was
never running.

The install in the user's Hermes said ``version: 1.3.3``. Its
``dispatch_binding.py`` was 107 KB of 1.3.3 and opened with ``from .core import
multikey, stitch``. **There was no ``core/`` directory.** The copy that
produced it had not recursed: the package's ``.pyc`` files were sitting in the
package root instead of in ``__pycache__/``, which is the signature of a
non-recursive file copy, and the whole subpackage had been dropped on the way.

The import raised, the guards caught it, and the snapshot published:

    {"version": "1.3.3", "installed": true, "reason": "active",
     "first_run": true, "pools": [], "events": [],
     "counters": {"calls": 0, "rotations": 0, ...}}

**Registered, "active", and completely inert.** Every counter zero, every pool
empty, for nine days, while a person read `1.3.3` on the panel and reasonably
concluded that 1.3.3 was what they were testing.

Three separate things went wrong and this module answers all three:

1. **The version came from a manifest.** ``plugin.yaml`` is a text file that a
   partial copy updates as readily as a complete one, so it says what the last
   writer intended, not what is there. :func:`fingerprint` is computed from the
   bytes actually on disk, so it cannot describe files that are missing.
2. **A missing module was reported as health.** ``installed: true`` /
   ``reason: "active"`` were true statements about *registration* and worthless
   statements about *function*. :func:`verify` names what is absent.
3. **Nothing compared what was deployed with what was loaded.** A deploy that
   writes to one directory while Hermes loads another cannot be caught by
   checking the write. It can be caught by asking the running plugin what it
   is, which is what the fingerprint is for.

Nothing here raises. A plugin that crashes while checking whether it is
complete has done more damage than the incompleteness it was checking for.
"""

from __future__ import annotations

import hashlib
import os
from typing import Dict, List, Tuple

#: The modules without which rotation is not rotation. Not every file — a
#: missing `menu.py` costs a slash command and is worth reporting rather than
#: refusing over. These are the ones whose absence means the carousel cannot
#: turn, and every one of them is reached by an import at register time, so a
#: gap here is a gap that would have surfaced as a traceback nobody saw.
REQUIRED_MODULES: Tuple[str, ...] = (
    "transport.py",
    "chat_line.py",  # 1.9.0.5: transport imports it at module level
    "self_view.py",  # 1.9.1.6: the same
    "chats.py",  # 1.9.1.8: the same
    "learned.py",  # 1.9.1.8: the same
    "core/awareness.py",  # self_view imports it at module level
    "core/beside.py",  # 1.9.1.8: voice and listen import it at module level
    "facade.py",
    "journal_keeper.py",
    "settings.py",
    "state.py",
    "host_text.py",
    "core/__init__.py",
    "core/carousel.py",
    "core/catalog.py",
    "core/classify.py",
    "core/provider_rules.py",
    "core/evidence.py",
    "core/events.py",
    "core/quota.py",
    "core/redact.py",
    "core/storm.py",
    "core/stitch.py",
    "core/multikey.py",
    # RED_TEAM.md F10 (2026-09-19): core/carousel.py imports this
    # unconditionally at module level (see that file's own import list), so
    # an install missing it does not degrade — it raises ImportError the
    # moment the carousel loads, which is exactly what this list's own
    # docstring says it exists to catch before it surfaces as a traceback
    # nobody saw. Left out of the original 1.8.0.0 addition alongside
    # core/provider_rules.py above.
    "core/shared_health.py",
    # 1.8.2.7: transport.py imports it at module level (provider-specific
    # meanings of a status: 403 as denial, capacity 429s, maintenance 503).
    "core/provider_quirks.py",
)

#: Reported but never fatal: the plugin works without them, less well.
OPTIONAL_MODULES: Tuple[str, ...] = (
    # 1.6.0.1. Optional rather than required, deliberately: an install that
    # lost the diagnostic still rotates, and the report a missing diagnostic
    # would produce is exactly the one nobody could read.
    "core/doctor.py",
    # 1.9.0.5: the provider profiles; imported inside try/except by register(), so without it the plugin
    # loads but Hermes keeps its own single-key clients.
    "provider_profiles.py",
    # 1.8.2.7: read lazily and inside try/except; without it the hand-over to
    # Hermes' fallback chain simply never happens (KAME waits, as before).
    "core/fallback_chain.py",
    "commands.py",
    "menu.py",
    "control.py",
    "envfile.py",
    "desktop/plugin.js",
)

#: Directories the fingerprint walks past. Generated caches, and the two trees
#: that prove the plugin rather than being it — the published repository keeps
#: ``tests/`` and ``tools/`` beside a flattened copy of the plugin, and the
#: archive contains neither. Kept in step with ``tools/package.py``'s
#: ``SKIP_DIRS`` so that what is hashed is what ships; a test asserts they agree.
_NOT_SHIPPED = frozenset(
    {"__pycache__", ".pytest_cache", ".mypy_cache", "graphify-out", "tests", "tools"}
)


def _root() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _read(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except Exception:
        return b""


def missing_modules(root: str = "") -> Tuple[List[str], List[str]]:
    """``(required_missing, optional_missing)`` — by looking, not by importing.

    Deliberately a filesystem check rather than an import attempt. An import
    tells you whether *this* interpreter can load the module right now, which
    is a different and later question, and it runs arbitrary module-level code
    to find out. Existence is the question being asked here, and a stat answers
    it without side effects.
    """
    base = root or _root()
    required = [
        name for name in REQUIRED_MODULES
        if not os.path.isfile(os.path.join(base, *name.split("/")))
    ]
    optional = [
        name for name in OPTIONAL_MODULES
        if not os.path.isfile(os.path.join(base, *name.split("/")))
    ]
    return required, optional


def fingerprint(root: str = "") -> str:
    """Twelve hex characters naming the source tree that is actually here.

    Computed over every ``.py`` and ``.js`` file the package contains — paths
    included, so a file that vanished changes the answer as surely as a file
    that was edited. ``__pycache__`` is skipped: compiled bytecode is a
    derivative, and on the broken install it was stale relative to its own
    sources, which would have made the fingerprint describe neither.

    ``_NOT_SHIPPED`` is skipped for a different reason, and it is the whole
    point of the number. The published repository keeps the plugin flattened at
    its root with ``tests/`` and ``tools/`` beside it; the zip contains neither.
    Without this, a checkout and the archive built from that exact checkout
    fingerprint differently — and a handshake that disagrees with itself when
    nothing is wrong teaches people to ignore it. The set matches the packager's
    ``SKIP_DIRS`` plus the two directories that hold the proofs rather than the
    plugin, so what is hashed is what ships.

    Short on purpose. It goes on a status line and into a log, where it is read
    by a human comparing two numbers, and twelve characters is far past the
    collision risk that matters for "did the thing I built reach the thing that
    is running".
    """
    base = root or _root()
    digest = hashlib.sha256()
    try:
        for directory, subdirs, files in os.walk(base):
            subdirs[:] = sorted(d for d in subdirs if d not in _NOT_SHIPPED)
            for name in sorted(files):
                if not name.endswith((".py", ".js")):
                    continue
                full = os.path.join(directory, name)
                relative = os.path.relpath(full, base).replace(os.sep, "/")
                digest.update(relative.encode("utf-8"))
                digest.update(b"\0")
                # 1.8.1.0: line endings are not the build. A git checkout on
                # Windows writes CRLF where the repository holds LF, so the
                # same release fingerprinted differently depending on who
                # cloned it -- a handshake that disagrees with itself.
                digest.update(_read(full).replace(b"\r\n", b"\n"))
                digest.update(b"\0")
    except Exception:
        return "unknown"
    return digest.hexdigest()[:12]


def verify(root: str = "") -> Dict[str, object]:
    """Everything a human or a deploy needs to know about this install.

    ``complete`` is the only field that gates behaviour. The rest is for
    saying *what* is wrong, because "KAME did not start" and "KAME started
    without its engine" look identical from a chat window and have completely
    different fixes.
    """
    base = root or _root()
    required, optional = missing_modules(base)
    return {
        "complete": not required,
        "missing_required": required,
        "missing_optional": optional,
        "fingerprint": fingerprint(base),
        "root": base,
    }


def check_host_seams() -> Dict[str, object]:
    """Check whether the Hermes APIs this plugin depends on still exist.

    Never raises — a check that crashes is worse than no check.  Returns a
    dict with ``ok``, ``required_present``, ``required_missing``,
    ``optional_present``, and ``optional_absent`` lists, plus a one-line
    ``summary`` the panel can show.

    The seams checked are the hook names register() already guards, and the
    companion provider package's entry points.  Checked by attempting a
    shallow import or attribute lookup — never by calling anything.
    """
    required = {}
    optional = {}
    drift: Dict[str, str] = {}

    # 1.8.2.3. Each seam names the exact host symbol this plugin depends on, and
    # is checked in two steps: the import/attr must resolve (the 1.8.2.2
    # check, which caught nothing when a method's *signature* changed), and
    # - where the plugin calls the seam with a fixed shape - the signature
    # must still bind that shape. A seam that resolves but no longer binds
    # is DRIFT: reported, never fatal to registration, and the summary
    # names it so a host update is diagnosed from the panel instead of from
    # a rotated-pool mystery.
    _seam_specs = [
        # (label, module, attr, required, call_kwargs to bind)
        ("transform_api_error_classification hook", "hermes_cli.plugins", "PluginManager", True, {}),
        ("post_api_request hook", "hermes_cli.plugins", "PluginManager", False, {}),
        ("on_session_reset hook", "hermes_cli.plugins", "PluginManager", False, {}),
        # The pool this plugin reads keys from - dispatch_binding's patch
        # target. Real module/class names, not the stub's invented ones.
        ("agent.credential_pool.load_pool", "agent.credential_pool", "load_pool", True, {"provider": "x"}),
        ("agent.credential_pool.CredentialPool", "agent.credential_pool", "CredentialPool", True, {}),
        # The provider-profile seam the companion package wraps.
        # Real host shape (verified 2026-10-11 against the installed Hermes):
        # get_provider_profile(name) - one positional-or-keyword "name".
        ("providers.get_provider_profile", "providers", "get_provider_profile", False, {"name": "x"}),
        # 1.8.2.6: how a call knows it is auxiliary (Events vs Background tab).
        # Missing means every background call shows on the main Events tab
        # again — cosmetic, never a routing change.
        ("agent.auxiliary_client._RELAY_AUX_CALL_CONTEXT", "agent.auxiliary_client",
         "_RELAY_AUX_CALL_CONTEXT", False, {}),
        # 1.8.4.0 (V1): the speech-provider base class. Missing means the Gemini speech
        # provider (voice.py) is simply not offered; rotation is untouched.
        ("speech provider (agent.tts_provider.TTSProvider)", "agent.tts_provider", "TTSProvider", False, {}),
        # 1.8.4.2 (V2): the transcription-provider base class. Missing means the Gemini listening
        # provider (listen.py) is simply not offered; rotation is untouched.
        ("listening provider (agent.transcription_provider.TranscriptionProvider)",
         "agent.transcription_provider", "TranscriptionProvider", False, {}),
    ]
    import inspect

    _sentinel = object()
    for label, mod_path, attr_path, is_required, call_kwargs in _seam_specs:
        target_dict = required if is_required else optional
        try:
            import importlib
            mod = importlib.import_module(mod_path)
            obj = getattr(mod, attr_path, None)
            if obj is None:
                target_dict[label] = False
                continue
            if call_kwargs:
                try:
                    sig = inspect.signature(inspect.unwrap(obj))
                    sig.bind(**{k: _sentinel for k in call_kwargs})
                    target_dict[label] = True
                except TypeError as te:
                    target_dict[label] = False
                    drift[label] = f"signature no longer binds: {te}"
                except (ValueError, TypeError):
                    target_dict[label] = True  # present; not introspectable
            else:
                target_dict[label] = True
        except ImportError:
            target_dict[label] = False
        except Exception:
            target_dict[label] = False

    # 1.9.0.5: the provider profiles ship inside this package (provider_profiles.py), so the companion
    # hermes-kame-provider is not a seam checked here. 1.9.1.4: it is back for the profiles of a home's own
    # plugins (Gemini on Hermes 1.0); a profile it should have taken is reported by provider_profiles.problems().

    req_present = [k for k, v in required.items() if v]
    req_missing = [k for k, v in required.items() if not v]
    opt_present = [k for k, v in optional.items() if v]
    opt_absent = [k for k, v in optional.items() if not v]

    ok = len(req_missing) == 0

    if ok and not opt_absent:
        summary = "all host seams present"
    elif ok:
        summary = (
            "required seams present; optional absent: "
            + ", ".join(opt_absent)
        )
    else:
        summary = (
            "REQUIRED HOST SEAMS MISSING: "
            + ", ".join(req_missing)
            + " — API Rotation may not rotate"
        )

    if drift:
        summary += " - DRIFT: " + "; ".join(f"{k}: {v}" for k, v in drift.items())

    return {
        "ok": ok,
        "required_present": req_present,
        "required_missing": req_missing,
        "optional_present": opt_present,
        "optional_absent": opt_absent,
        "drift": drift,
        "summary": summary,
    }


def describe(report: Dict[str, object]) -> str:
    """One sentence, for the log and the status line.

    Written to be actionable in the exact situation that produced it: somebody
    copied the plugin and lost a directory, and the only signal they had was a
    version number that was right about intent and wrong about fact.
    """
    if report.get("complete"):
        missing_optional = report.get("missing_optional") or []
        if missing_optional:
            return (
                f"build {report.get('fingerprint')} — complete, without "
                f"{', '.join(str(m) for m in missing_optional)}"
            )
        return f"build {report.get('fingerprint')} — complete"
    missing = report.get("missing_required") or []
    return (
        "this install is incomplete and API Rotation will not rotate with it: "
        + ", ".join(str(m) for m in missing)
        + f" missing from {report.get('root')}. Re-deploy the whole package "
        "directory — a copy that does not recurse drops core/ and leaves a "
        "plugin that registers, reports itself active, and does nothing."
    )
