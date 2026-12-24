"""The ``/kame-keys`` slash command — bulk key intake, from anywhere.

Registered through ``ctx.register_command()``, so it resolves in CLI sessions
*and* gateway sessions. That second half is the point: the gateway is what the
Android app talks to, so pasting a batch of keys from a phone works through
the same code path as typing it into the terminal.

Every Hermes import in this module is deliberately made inside the function
that needs it. The plugin must import cleanly with no agent present — that is
what lets the test suite exercise the whole thing against fakes, and what
keeps a Hermes refactor from turning an import error into a failed plugin
load.

Writes go through ``pool.add_entry()``, the same call the dashboard's
``POST /api/credentials/pool`` uses. No hand-editing of ``auth.json``, and
the file is copied to a timestamped backup before the first write of a run.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .core.keys import (
    ImportPlan,
    build_labels,
    decode_text,
    format_check_lines,
    format_plan_lines,
    count_usable,
    group_status,
    plan_import,
    redact,
    shape_problem,
)
from .core.multikey import split_value

logger = logging.getLogger(__name__)

COMMAND_NAME = "kame-keys"
COMMAND_DESCRIPTION = "Bulk-add and inspect pooled API keys"
COMMAND_ARGS_HINT = "add <k1,k2,k3> | import <file> | split | remove-all | status | reset"

DEFAULT_PROVIDER = "gemini"

# A leading provider id: letters plus separators, never a digit. See
# _split_provider for why the absence of digits is the discriminator.
_PROVIDER_NAME = re.compile(r"[A-Za-z][A-Za-z_-]*")

# Keep a few generations so a bad import is recoverable, but not so many that
# the Hermes home fills with copies of a file containing every key.
MAX_BACKUPS = 5

_HELP = """/kame-keys — bulk API key management

  /kame-keys                      show pooled keys and their health
  /kame-keys add K1,K2,K3         add keys (comma, space, or newline separated)
  /kame-keys add openrouter K1,K2 add keys to a specific provider
  /kame-keys import <file>        add every key found in a file
  /kame-keys split [provider]     one pool entry per key for a value like
                                  GOOGLE_API_KEY=k1,k2,k3 (Hermes sends such a
                                  value whole, as one key)
  /kame-keys remove-all [provider] take back what API Rotation put in your pool
                                  (its key rows, the suppressed source) and
                                  says how to keep one key in a .env list
                                  (it never edits .env); afterwards the
                                  plugin can be uninstalled
  /kame-keys reset [provider]     clear exhaustion status, re-enable all keys
  /kame-keys help                 this text

Default provider is `gemini`. Keys are matched against the pool before
writing, so re-running an import adds nothing. `auth.json` is backed up
before the first write.

Pasting keys into a chat puts them in the session transcript. `import`
reads from a file instead and is the safer habit when that matters."""


# ── Hermes bridges ────────────────────────────────────────────────────────
# Thin wrappers, one per thing we need from the host. Isolating them keeps
# the command logic testable by monkeypatching four small functions instead
# of standing up a fake Hermes package.


def _load_pool(provider: str):
    from agent.credential_pool import load_pool

    return load_pool(provider)


def _make_entry(provider: str, key: str, label: str):
    import uuid

    from agent.credential_pool import (
        AUTH_TYPE_API_KEY,
        PooledCredential,
        SOURCE_MANUAL,
    )

    return PooledCredential(
        provider=provider,
        id=uuid.uuid4().hex[:6],
        label=label,
        auth_type=AUTH_TYPE_API_KEY,
        priority=0,
        source=SOURCE_MANUAL,
        access_token=key,
    )


def _pooled_providers() -> List[str]:
    from hermes_cli.auth import read_credential_pool

    return sorted(read_credential_pool().keys())


def _known_providers() -> frozenset:
    """Every provider id this Hermes recognises, plus any already pooled.

    Falls back to the ids KAME cares about if the registry cannot be read.
    A short fallback only ever *narrows* what counts as a provider name, so
    the failure mode is "you must name the provider Hermes' own way", never
    "your key was stored as a provider".
    """
    names = set()
    try:
        from providers import list_providers

        for profile in list_providers():
            name = getattr(profile, "name", None) or getattr(profile, "id", None)
            if name:
                names.add(str(name).strip().lower())
    except Exception:
        logger.debug("kame: provider registry unavailable", exc_info=True)

    try:
        names.update(p.strip().lower() for p in _pooled_providers() if p)
    except Exception:
        logger.debug("kame: pooled provider list unavailable", exc_info=True)

    if not names:
        names = {"gemini", "openrouter", "anthropic", "openai-codex", "xai", "zai"}
    return frozenset(names)


def _auth_store_path() -> Optional[Path]:
    from hermes_constants import get_hermes_home     # 1.9.0.7 (H8b): the public reader

    return Path(get_hermes_home()) / "auth.json"


def _unsuppress(provider: str) -> None:
    """Re-adding a key is an explicit re-engagement signal.

    Mirrors what ``hermes auth add`` and the dashboard POST both do: a source
    suppressed by an earlier removal must stop being suppressed, or the key
    the user just added silently fails to seed.
    """
    from agent.credential_pool import CUSTOM_POOL_PREFIX

    if provider.startswith(CUSTOM_POOL_PREFIX):
        return
    from hermes_cli.auth import _load_auth_store, unsuppress_credential_source

    suppressed = _load_auth_store().get("suppressed_sources", {})
    for source in list(suppressed.get(provider, []) or []):
        # ``split`` suppressed it on purpose: re-seeding a variable that still
        # holds a whole comma list would put the list back in the pool as one
        # key that no provider accepts.
        if _source_holds_several(source):
            continue
        unsuppress_credential_source(provider, source)


def _source_holds_several(source: str) -> bool:
    """Whether an ``env:VAR`` source currently holds more than one key."""
    if not str(source or "").startswith("env:"):
        return False
    name = str(source).split(":", 1)[1].strip()
    value = ""
    try:
        from agent.credential_pool import get_env_prefer_dotenv

        value = get_env_prefer_dotenv(name) or ""
    except Exception:
        value = os.environ.get(name, "")
    return len(split_value(value)[0]) > 1


# ── backup ────────────────────────────────────────────────────────────────


def _backup_auth_store() -> Optional[str]:
    """Copy auth.json aside. Returns the backup name, or None if there was
    nothing to copy. Never raises — a failed backup is reported, not fatal."""
    try:
        path = _auth_store_path()
        if path is None or not path.exists():
            return None
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = path.with_name(f"auth.json.kame-{stamp}.bak")
        # 1.8.1.4: created owner-only. ``shutil.copy2`` opened the copy at the
        # umask's 0644 and only then copied auth.json's 0600 onto it, so for
        # that moment every key sat in a world-readable file.
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with path.open("rb") as source, os.fdopen(fd, "wb") as dest:
            shutil.copyfileobj(source, dest)
        shutil.copystat(path, target)
        _prune_backups(path)
        return target.name
    except Exception:
        logger.debug("kame: auth.json backup failed", exc_info=True)
        return None


def _prune_backups(path: Path) -> None:
    try:
        backups = sorted(path.parent.glob("auth.json.kame-*.bak"))
        for stale in backups[:-MAX_BACKUPS]:
            stale.unlink(missing_ok=True)
    except Exception:
        logger.debug("kame: backup prune failed", exc_info=True)


# ── key check (1.9.0.5, D2) ────────────────────────────────────────────────

#: Where a provider's key can be asked "is this key alive?" with one cheap read, by canonical id:
#: ``(default base URL, path, header that carries the key)``; the key never goes in the URL. Only Gemini has one; every other provider is judged
#: by its shape alone (``core.keys.shape_problem``) and is never probed.
_PROBES = {"gemini": ("https://generativelanguage.googleapis.com/v1beta", "/models?pageSize=1", "x-goog-api-key")}

#: HTTP answers that say the provider does not accept this key.
_REFUSING_STATUSES = frozenset({400, 401, 403})


def _http_status(url: str, timeout: float = 8.0, headers: Optional[Dict[str, str]] = None) -> Optional[int]:
    """One GET, its status code; ``None`` when nothing answered. Tests replace this function.

    Same client style as the rest of the plugin (httpx, Hermes' own TLS settings). The key travels in a header
    (never the URL), so neither is logged and an exception is reduced to its type.
    """
    try:
        import httpx

        verify: Any = True
        try:
            from .facade import _verify_for

            verify = _verify_for(url)
        except Exception:
            verify = True
        with httpx.Client(timeout=timeout, verify=verify) as client:
            return int(client.get(url, headers=headers or {}).status_code)
    except Exception as exc:
        logger.debug("kame: key check could not reach the provider (%s)", type(exc).__name__)
        return None


def _probe_base(provider: str) -> Optional[str]:
    probe = _PROBES.get(provider)
    if probe is None:
        return None
    base = probe[0]
    try:
        from . import envsync

        for name, _var, url in envsync._variables():
            if name == provider and url:
                base = url
                break
    except Exception:
        logger.debug("kame: provider base URL unavailable for the key check", exc_info=True)
    base = base.rstrip("/")
    if base.endswith("/openai"):
        base = base[: -len("/openai")]
    return base


def _check_plan(provider: str, plan: ImportPlan, *, probe: bool) -> None:
    """Judge ``plan.new`` before anything is written; what fails is moved out of ``plan.new``.

    Shape first (offline), then, only when ``probe`` (explicit ``add`` / ``import``, never at boot), one read
    per key through the provider's own base URL. A 400/401/403 is the provider refusing the key. Anything
    else that is not a 2xx (no network, 429, 5xx) is no verdict: the key is added and said to be unchecked.
    """
    for key in list(plan.new):
        if shape_problem(provider, key):
            # a warning only: the key stays in ``plan.new``; the probe (explicit add / import) decides.
            plan.misshapen.append(key)
    if not probe or provider not in _PROBES:
        return
    base = _probe_base(provider)
    if not base:
        return
    path, header = _PROBES[provider][1], _PROBES[provider][2]
    for key in list(plan.new):
        status = _http_status(base + path, headers={header: key})
        if status in _REFUSING_STATUSES:
            plan.refused.append((key, int(status)))
            plan.drop(key)
        elif status is None or not 200 <= int(status) < 300:
            plan.unchecked.append(key)


# ── argument parsing ──────────────────────────────────────────────────────


def _split_provider(rest: str) -> Tuple[str, str]:
    """Pull an optional leading provider name off the front of the payload.

    ``add gemini K1,K2`` and ``add K1,K2`` must both work, with no flag to
    say which form is in use.

    Membership in the real provider registry is the test — not length, not
    shape. Every shape-based rule fails in one direction or the other:
    ``alibaba-coding-plan`` is 19 characters of letters and hyphens and
    passes ``looks_like_api_key``, so a length rule files a provider name
    away as a credential; and a rule loose enough to catch it would swallow
    the first key of a space-separated paste. A name either is a provider
    Hermes knows about or it is not, and getting this wrong writes a
    non-credential into the pool, so the ambiguity is not worth carrying.
    """
    text = (rest or "").strip()
    if not text:
        return DEFAULT_PROVIDER, ""

    head, _, tail = text.partition(" ")
    head = head.strip().strip(",").lower()
    if head and _PROVIDER_NAME.fullmatch(head) and head in _known_providers():
        return head, tail.strip()
    return DEFAULT_PROVIDER, text


# ── subcommands ───────────────────────────────────────────────────────────


def _runtime_key(entry) -> str:
    """The key the host would actually send, by the host's own rule.

    ``access_token`` is the stored field; ``runtime_api_key`` is the property
    the pool runs on, and the two are not the same thing. A nous entry keys on
    ``agent_key`` and only while its invoke JWT is still valid, and a borrowed
    credential persists as a metadata-only row that is hydrated on load — so
    reading the stored field alone reports a live key as blank and an expired
    one as present. Falls back to ``access_token`` only if the property is
    missing entirely, which no Hermes this plugin supports does.
    """
    try:
        key = getattr(entry, "runtime_api_key", None)
        if key is not None:
            return str(key or "").strip()
    except Exception:
        # The property is computed — a nous entry consults the auth module to
        # judge its JWT. A raising entry is an unusable one, not a crash.
        logger.debug("kame: runtime key unavailable for a pool entry", exc_info=True)
        return ""
    return str(getattr(entry, "access_token", "") or "").strip()


def _is_api_key_entry(entry) -> bool:
    """Whether the host's skip rule applies to this entry at all."""
    try:
        from agent.credential_pool import AUTH_TYPE_API_KEY
    except Exception:
        # Without the host's own constant there is no way to tell an OAuth
        # entry from an API-key one, and guessing would mislabel one of them.
        # Say no: the report loses a warning, it does not gain a false one.
        logger.debug("kame: AUTH_TYPE_API_KEY unavailable", exc_info=True)
        return False
    return str(getattr(entry, "auth_type", "") or "") == AUTH_TYPE_API_KEY


def _provider_hint(entry) -> str:
    return str(getattr(entry, "provider", "") or "").strip().lower()


def _entry_summaries(pool) -> List[Dict[str, Any]]:
    summaries: List[Dict[str, Any]] = []
    for entry in pool.entries():
        token = _runtime_key(entry)
        # The host skips any API-key entry with no runtime key: `if
        # entry.auth_type == AUTH_TYPE_API_KEY and not entry.runtime_api_key:
        # continue`, before status or cooldown is even looked at. Such an
        # entry is not a key that is having a bad day — it can never serve a
        # request, and counting it as one is how a pool of three keys and no
        # working credential reads as healthy.
        #
        # Only API-key entries: an OAuth entry legitimately carries no api
        # key, and calling those unusable would invent a second wrong answer
        # to replace the first.
        usable = bool(token) or not _is_api_key_entry(entry)
        # A value holding several keys is reported as the container it is.
        # Recomputed from the value rather than read off a flag, so the report
        # is right whether or not the binding that splits them is installed —
        # and a Hermes where splitting is off still says why one row shows a
        # key count instead of a key.
        holds = len(split_value(token)[0]) if _is_api_key_entry(entry) else 0
        summaries.append({
            "label": getattr(entry, "label", None) or "?",
            "token_preview": redact(token) if token else "",
            "last_status": getattr(entry, "last_status", None),
            "request_count": getattr(entry, "request_count", 0),
            "usable": usable,
            "holds": holds,
            # 1.9.0.5 (D2): a stored key that breaks its provider's shape, named in the list.
            "shape": (shape_problem(_provider_hint(entry), token)
                      if token and not holds > 1 and _is_api_key_entry(entry) else None) or "",
        })
    return summaries


def _cmd_status(rest: str) -> str:
    providers = [p for p in [rest.strip().lower()] if p] or _pooled_providers()
    if not providers:
        return "No pooled credentials yet. Add some with `/kame-keys add <key1,key2>`."

    lines: List[str] = []
    for provider in providers:
        try:
            pool = _load_pool(provider)
        except Exception as exc:
            lines.append(f"{provider}: could not load pool ({exc})")
            continue
        summaries = _entry_summaries(pool)
        if not summaries:
            continue
        usable = count_usable(summaries)
        # A container is not a credential in either half of the fraction. It
        # is listed, so the reader can see where the keys came from, but "6 of
        # 7 usable" for six good keys inside one row would be a complaint
        # about nothing.
        countable = len([s for s in summaries if not int(s.get("holds") or 0) > 1])
        if usable == countable:
            lines.append(f"{provider} — {countable} key(s)")
        else:
            # The count is the first thing read and the only thing some
            # readers read. A total that includes entries the pool cannot
            # pick answers "do I have keys?" with a yes that is not true.
            lines.append(
                f"{provider} — {usable} of {countable} key(s) usable"
            )
        lines.extend(group_status(summaries))
        for entry in summaries:
            if entry.get("shape"):
                lines.append(f"  ! {entry['label']}: {entry['shape']}")
        if any(int(s.get("holds") or 0) > 1 for s in summaries):
            lines.append(
                f"  ! one value holds several keys; Hermes would send it as one. "
                f"Run `/kame-keys split {provider}`."
            )

    return "\n".join(lines) if lines else "No pooled credentials yet."


def _existing_tokens(pool) -> List[str]:
    return [
        str(getattr(entry, "access_token", "") or "")
        for entry in pool.entries()
    ]


def _existing_labels(pool) -> List[str]:
    return [str(getattr(entry, "label", "") or "") for entry in pool.entries()]


def _apply_plan(provider: str, plan: ImportPlan, pool) -> str:
    if plan.is_empty:
        head = f"Nothing to add to {provider} ({plan.summary()})."
        detail = format_plan_lines(plan) + format_check_lines(plan, provider)
        return "\n".join([head, *detail]) if detail else head

    backup = _backup_auth_store()
    labels = build_labels(len(plan.new), taken=_existing_labels(pool))

    added = 0
    failures: List[str] = []
    for key, label in zip(plan.new, labels):
        try:
            pool.add_entry(_make_entry(provider, key, label))
            added += 1
        except Exception as exc:
            # Report which key failed by its redacted form only.
            failures.append(f"  x {redact(key)}: {exc}")

    if added:
        try:
            _unsuppress(provider)
        except Exception:
            logger.debug("kame: unsuppress after import failed", exc_info=True)

    lines = [f"Added {added} key(s) to {provider} ({plan.summary()})."]
    if backup:
        lines.append(f"Backup: {backup}")
    lines.extend(format_plan_lines(plan))
    lines.extend(format_check_lines(plan, provider))
    lines.extend(failures)
    lines.append(f"Pool now holds {len(pool.entries())} key(s).")
    return "\n".join(lines)


def _cmd_add(rest: str) -> str:
    provider, payload = _split_provider(rest)
    if not payload.strip():
        return "Nothing to add. Usage: `/kame-keys add K1,K2,K3`"

    try:
        pool = _load_pool(provider)
    except Exception as exc:
        return f"Could not load the {provider} pool: {exc}"

    plan = plan_import(payload, _existing_tokens(pool))
    _check_plan(provider, plan, probe=True)
    return _apply_plan(provider, plan, pool)


def _cmd_import(rest: str) -> str:
    provider, payload = _split_provider(rest)
    raw_path = payload.strip().strip("\"'")
    if not raw_path:
        return "Which file? Usage: `/kame-keys import <path>`"

    path = Path(raw_path).expanduser()
    try:
        # Bytes, not text: the file's own byte-order mark decides how it is
        # decoded. Reading it as UTF-8 regardless cost the first key of a
        # file Notepad saved and every key of one PowerShell redirected.
        text = decode_text(path.read_bytes())
    except FileNotFoundError:
        # 1.9.1.6: never the path: a key typed in its place would stay in the chat a second time
        return "File not found. `/kame-keys import` takes the path of a file; to give the keys themselves use `add`."
    except Exception as exc:
        return f"Could not read that file ({type(exc).__name__}). `/kame-keys import` takes the path of a text file."

    try:
        pool = _load_pool(provider)
    except Exception as exc:
        return f"Could not load the {provider} pool: {exc}"

    plan = plan_import(text, _existing_tokens(pool))
    _check_plan(provider, plan, probe=True)
    return _apply_plan(provider, plan, pool)


def _containers(pool) -> List[Any]:
    """API-key entries whose one value holds several keys."""
    return [
        entry for entry in pool.entries()
        if _is_api_key_entry(entry) and len(split_value(_runtime_key(entry))[0]) > 1
    ]


def _retire_container(provider: str, pool, entry) -> str:
    """Stop the pool offering a comma list as one key. Returns what was done.

    A seeded source (``env:GOOGLE_API_KEY``, ``config:...``) is suppressed
    through the host's own ``suppress_credential_source`` — the same marker
    ``hermes auth remove`` leaves — so the next load does not re-seed it. The
    variable itself is not touched: this plugin never writes a credential
    outside ``auth.json``. A row added by hand is removed outright.
    """
    from hermes_cli.auth import suppress_credential_source

    source = str(getattr(entry, "source", "") or "")
    label = getattr(entry, "label", None) or source or "?"
    if source and source != "manual" and not source.startswith("manual:"):
        suppress_credential_source(provider, source)
        return f"  - {label}: no longer read as one key (source {source} suppressed)"
    index, _found, error = pool.resolve_target(getattr(entry, "id", ""))
    if index is None:
        return f"  x {label}: could not remove ({error})"
    pool.remove_index(index)
    return f"  - {label}: removed (its keys are now separate entries)"


def _split_candidates() -> List[str]:
    """Pooled providers, plus any whose own key variable holds several keys.

    A pool that was never loaded has no row in ``auth.json`` yet, so a fresh
    profile whose ``GOOGLE_API_KEY`` is a comma list would not be found by the
    pooled list alone. The variable names come from Hermes' own registry.
    """
    names = set(_pooled_providers())
    try:
        from hermes_cli.auth import PROVIDER_REGISTRY

        for provider_id, config in PROVIDER_REGISTRY.items():
            for var in getattr(config, "api_key_env_vars", ()) or ():
                if _source_holds_several(f"env:{var}"):
                    names.add(str(provider_id))
    except Exception:
        logger.debug("kame: provider registry unavailable for split", exc_info=True)
    return sorted(names)


def _cmd_split(rest: str) -> str:
    """Turn a value holding several keys into one pool entry per key.

    Until 1.8.1.8 KAME split ``GOOGLE_API_KEY=k1,k2,k3`` inside Hermes, by
    wrapping the pool and the runtime resolver. 1.8.1.9 wraps nothing, and
    Hermes sends such a value whole — one Bearer token every provider refuses.
    This does the split once, through the pool's public ``add_entry``, and
    then suppresses the comma-list source so it is not seeded again.
    """
    providers = [p for p in [rest.strip().lower()] if p] or _split_candidates()
    lines: List[str] = []
    for provider in providers:
        try:
            pool = _load_pool(provider)
        except Exception as exc:
            lines.append(f"{provider}: could not load pool ({exc})")
            continue
        containers = _containers(pool)
        if not containers:
            continue
        keys: List[str] = []
        for entry in containers:
            keys.extend(split_value(_runtime_key(entry))[0])
        plan = plan_import("\n".join(keys), _existing_tokens(pool))
        lines.append(_apply_plan(provider, plan, pool))
        # After the import, never before: a crash between the two must leave
        # the keys in the pool twice (once as a list), not zero times.
        for entry in containers:
            try:
                lines.append(_retire_container(provider, pool, entry))
            except Exception as exc:
                lines.append(f"  x {getattr(entry, 'label', '?')}: {type(exc).__name__}: {exc}")
    if not lines:
        return "Nothing to split: every pooled API key already holds one key."
    lines.append("Restart Hermes (or start a new session) so every lane picks up the new pool.")
    return "\n".join(lines)


def _cmd_reset(rest: str) -> str:
    providers = [p for p in [rest.strip().lower()] if p] or _pooled_providers()
    if not providers:
        return "No pooled credentials to reset."

    lines: List[str] = []
    for provider in providers:
        try:
            pool = _load_pool(provider)
            count = pool.reset_statuses()
            lines.append(f"{provider}: cleared exhaustion on {count} credential(s)")
        except Exception as exc:
            lines.append(f"{provider}: reset failed ({exc})")
    return "\n".join(lines)


def _cmd_remove_all(rest: str) -> str:
    """1.9.0.5 (D1): undo what API Rotation set up in the pool and in ``.env``, so it can be uninstalled."""
    from . import envsync

    provider = rest.strip().lower() or None
    return envsync.describe_removal(envsync.remove_all(provider))


_SUBCOMMANDS = {
    "add": _cmd_add,
    "import": _cmd_import,
    "status": _cmd_status,
    "list": _cmd_status,
    "reset": _cmd_reset,
    "split": _cmd_split,
    "remove-all": _cmd_remove_all,
    "remove_all": _cmd_remove_all,
}


def handle(raw_args: str) -> str:
    """Slash-command entry point. Always returns text, never raises.

    A slash command that throws inside a chat turn is far worse than one that
    reports a problem, so every path here is wrapped.
    """
    try:
        text = (raw_args or "").strip()
        if not text:
            return _cmd_status("")

        verb, _, rest = text.partition(" ")
        verb = verb.strip().lower()

        if verb in {"help", "-h", "--help", "?"}:
            return _HELP

        handler = _SUBCOMMANDS.get(verb)
        if handler is None:
            # 1.9.1.6: a long word here is most likely a key pasted without its verb: it is not said back
            named = f"Unknown subcommand `{verb}`." if len(verb) < 16 else "Unknown subcommand (to add keys, write `add` first)."
            return f"{named}\n\n{_HELP}"
        return handler(rest.strip())
    except Exception as exc:
        # Deliberately reports the exception type and message but never the
        # arguments — raw_args holds live keys on the `add` path.
        logger.debug("kame: /%s failed", COMMAND_NAME, exc_info=True)
        return f"/{COMMAND_NAME} failed: {type(exc).__name__}: {exc}"


def register_command(ctx) -> None:
    ctx.register_command(
        COMMAND_NAME,
        handle,
        description=COMMAND_DESCRIPTION,
        args_hint=COMMAND_ARGS_HINT,
    )
