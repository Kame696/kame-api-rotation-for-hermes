"""1.9.0.9 (decisions/0009, RULES P17): one lane per role, the lists that live only in KAME.

Hermes keeps the main model and its list in its own config (``model``, ``fallback_providers``) and each background
task's model in ``auxiliary.<task>``. A task with a model of its own is a lane of its own: it walks [its model] + the
list kept here for it, never the main model or the main list unless the user wrote them in its list. A task left on
"auto" follows the main lane (Hermes runs it on the main model).

What lives here (``<home>/plugin-data/hermes-kame-api-rotation/lanes.json``), because Hermes has no place for it:

* ``secondary``: ``{task: [{"provider", "model", "base_url"?}]}`` - each secondary's fallback list;
* ``no_fallback``: identities (``provider:model``) whose lane never leaves them (the per-model switch);
* ``reserve`` (1.9.1.8): identities asked only when the models without the mark cannot answer or take more than 5 s;
* ``presets``: ``{name: {"model": {...}, "fallbacks": [...], "secondary": {...}, "reserve": [...]}}`` - KAME's named
  presets (Hermes has no model presets of its own);
* ``undo``: the list of a secondary set back to "auto", kept for the session (one line with undo on screen).

The main list is not here: it is read from and written to Hermes' own ``fallback_providers`` through Hermes' own
config writer (``hermes_cli.config``), so an edit in either place shows in both. Nothing here holds a key.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_FILE = "lanes.json"
_CAP = 12
_lock = threading.Lock()
_cache: Dict[str, Any] = {"stamp": None, "data": None, "checked": 0.0, "path": "", "saves": 0}
_STAMP_EVERY_S = 1.0
_PROVIDER_RE = re.compile(r"[a-z0-9_.\-]+")


def _path() -> Optional[Path]:
    try:
        from . import state

        folder = state.state_dir()
        return None if folder is None else folder / _FILE
    except Exception:
        return None


def _empty() -> Dict[str, Any]:
    return {"version": 1, "secondary": {}, "no_fallback": [], "reserve": [], "presets": {}, "undo": {}, "active_preset": ""}


def clean_row(row: Any) -> Optional[Dict[str, str]]:
    """``{"provider", "model", "base_url"?}`` from a row the page sends (or a ``provider/model`` text); None when it
    names no model. Never raises."""
    try:
        if isinstance(row, str):
            text = row.strip()
            base = ""
            parts = re.split(r"\s+@\s*|@(?=https?://)", text, maxsplit=1)
            if len(parts) == 2:
                text, base = parts[0].strip(), parts[1].strip()
            if ":" in text.split("/", 1)[0]:
                provider, _, model = text.partition(":")
            else:
                provider, _, model = text.partition("/")
            row = {"provider": provider, "model": model, "base_url": base}
        if not isinstance(row, dict):
            return None
        provider = str(row.get("provider") or "").strip().lower()
        model = str(row.get("model") or row.get("name") or "").strip()
        base = str(row.get("base_url") or row.get("api_base") or "").strip().rstrip("/")
        if not provider or not model or not _PROVIDER_RE.fullmatch(provider) or re.search(r"[\n\r]", model + base):
            return None
        # 1.9.1.3: ``:global`` is KAME's routing suffix on a pool's name, never part of a model's own name; a row
        # saved as ``gemini-3.5-flash-lite:global`` got 404 from Google. Saving the list writes the model's own name.
        model = re.sub(r":global$", "", model, flags=re.I)
        if not model:
            return None
        out = {"provider": provider, "model": model}
        if base:
            out["base_url"] = base
        return out
    except Exception:
        return None


def identity(row: Dict[str, str]) -> str:
    return f"{str(row.get('provider') or '').lower()}:{str(row.get('model') or '').lower()}"


def clean_list(rows: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for row in rows if isinstance(rows, (list, tuple)) else []:
        one = clean_row(row)
        if one is None:
            continue
        ident = identity(one)
        if ident in seen:
            continue
        seen.add(ident)
        out.append(one)
        if len(out) >= _CAP:
            break
    return out


def _normal_presets(presets: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for name, preset in dict(presets or {}).items():
        label = str(name or "").strip()[:60]
        if not label or not isinstance(preset, dict):
            continue
        out[label] = {"model": clean_row(preset.get("model")) if preset.get("model") else None,
                      "fallbacks": clean_list(preset.get("fallbacks")),
                      "secondary": {str(t): clean_list(r) for t, r in
                                    dict(preset.get("secondary") or {}).items() if str(t).strip()}}
        if isinstance(preset.get("reserve"), list):       # absent: saved before 1.9.1.8, says nothing of the marks
            out[label]["reserve"] = _names(preset["reserve"])
    return out


def _names(items: Any) -> List[str]:
    return sorted({str(x).strip().lower() for x in (items or []) if str(x).strip()})


def _normal(data: Any) -> Dict[str, Any]:
    out = _empty()
    if not isinstance(data, dict):
        return out
    for task, rows in dict(data.get("secondary") or {}).items():
        name = str(task or "").strip()
        if name:
            out["secondary"][name] = clean_list(rows)
    out["no_fallback"], out["reserve"] = _names(data.get("no_fallback")), _names(data.get("reserve"))
    out["presets"] = _normal_presets(data.get("presets"))
    for task, rows in dict(data.get("undo") or {}).items():
        out["undo"][str(task)] = clean_list(rows)
    out["active_preset"] = str(data.get("active_preset") or "")[:60]
    return out


def load() -> Dict[str, Any]:
    """The lanes file, looked at (stat) at most once a second and parsed when it changed. Empty when absent; a bad
    file keeps the last good copy."""
    path = _path()
    if path is None:
        return _empty()
    now = time.monotonic()
    with _lock:
        asked = _cache["saves"]
        if _cache["path"] == str(path) and _cache["data"] is not None and now - _cache["checked"] < _STAMP_EVERY_S:
            return _cache["data"]
    try:
        info = path.stat()
        stamp: Any = (info.st_mtime_ns, info.st_size)
    except OSError:
        stamp = None
    with _lock:
        if _cache["path"] == str(path) and _cache["stamp"] == stamp and _cache["data"] is not None:
            _cache["checked"] = now
            return _cache["data"]
    data = _empty()
    if stamp is not None:
        try:
            data = _normal(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            logger.debug("kame: lanes.json could not be read; keeping the last good copy", exc_info=True)
            with _lock:
                if _cache["data"] is not None and _cache["path"] == str(path):
                    return _cache["data"]
    with _lock:
        # 1.9.1.8: a save came while this was read: the old copy is looked at again at once, not believed for a second.
        # 1.9.1.9: and read again whatever its date says: two saves in one instant, of the same size, look like one
        still = asked == _cache["saves"]
        _cache.update(stamp=stamp if still else None, data=data, checked=now if still else now - _STAMP_EVERY_S, path=str(path))
    return data


def _copy() -> Dict[str, Any]:
    return json.loads(json.dumps(load()))


def save(data: Dict[str, Any]) -> Tuple[bool, str]:
    """Write the lanes file atomically (a temporary file, then a rename)."""
    path = _path()
    if path is None:
        return False, "no Hermes home"
    clean = _normal(data)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(clean, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    with _lock:
        _cache.update(stamp=None, data=None, checked=0.0, saves=_cache["saves"] + 1)
    return True, "saved"


def forget() -> None:
    with _lock:
        _cache.update(stamp=None, data=None, checked=0.0, path="")


# -- what the walk reads -------------------------------------------------------------------------------------------

def secondary_list(task: str) -> List[str]:
    """The identities of a secondary's own list, in the user's order (``[]`` when it has none)."""
    rows = (load().get("secondary") or {}).get(str(task or "").strip()) or []
    return [identity(r) for r in rows]


def secondary_source(entry: str) -> Optional[Tuple[str, str]]:
    """``(model as written, base_url)`` of an entry of any secondary list, or None."""
    for rows in (load().get("secondary") or {}).values():
        for r in rows:
            if identity(r) == entry:
                return str(r.get("model") or ""), str(r.get("base_url") or "")
    return None


def _marked(ident: str, mark: str) -> bool:
    try:
        from .core import fallback_chain

        ident = str(ident or "").strip().lower()
        return bool(ident) and any(fallback_chain._same(ident, p) for p in (load().get(mark) or []))
    except Exception:
        return False


def pinned(ident: str) -> bool:
    """The per-model "no fallback": a reply or job on this model stays on its keys."""
    return _marked(ident, "no_fallback")


def reserved(ident: str) -> bool:
    """1.9.1.8, the per-model "Reserve": it answers when the models without the mark cannot, or take too long."""
    return _marked(ident, "reserve")


def lane_of(task: str) -> str:
    """The lane of a background call: the task when it has a model of its own in Hermes' config, else ``""`` (it
    follows the main lane). Unreadable config: ``""`` (as before)."""
    try:
        from .core import fallback_chain

        task = str(task or "").strip()
        if not task:
            return ""
        return task if fallback_chain.auxiliary_model(task) else ""
    except Exception:
        return ""


def is_pin(ident: str, pin: str) -> bool:
    """Whether ``ident`` (KAME's name of a call: ``gemini:gemini-3.5-flash-lite:global``) is the model ``pin`` names
    (``auxiliary.<task>.model`` as the user wrote it: ``gemini-3.5-flash-lite``; or only a provider, its default
    model). 1.9.0.9 (owner point 101): comparing the two strings stopped every pinned job of his."""
    try:
        from .core import fallback_chain

        ident = str(ident or "").strip().lower()
        pin = str(pin or "").strip().lower()
        if not ident or not pin:
            return False
        provider = ident.partition(":")[0]
        if pin == provider or fallback_chain._same(ident, pin):
            return True
        return fallback_chain._same(ident, f"{provider}:{pin}")     # a model's own tag (llama3:8b) stays whole
    except Exception:
        return False


def in_lane(task: str, ident: str) -> bool:
    """Whether ``ident`` belongs to a secondary's lane: its own model (``auxiliary.<task>``) or an entry of its list.
    Unknown: True (never stop a job on a guess)."""
    try:
        from .core import fallback_chain

        ident = str(ident or "").strip().lower()
        pin = str(fallback_chain.auxiliary_model(task) or "").strip().lower()
        if not pin:
            return True
        if is_pin(ident, pin):
            return True
        return any(fallback_chain._same(ident, e) for e in secondary_list(task))
    except Exception:
        return True


# -- edits from the page (control.py) ------------------------------------------------------------------------------

def set_secondary(task: str, rows: Any) -> Tuple[bool, str]:
    task = str(task or "").strip()
    if not task:
        return False, "which background task?"
    data = _copy()
    data["secondary"][task] = clean_list(rows)
    data["undo"].pop(task, None)
    ok, detail = save(data)
    n = len(data["secondary"][task])
    return ok, (f"{n} model{'' if n == 1 else 's'} saved for {task}" if ok else detail)


def clear_secondary(task: str) -> Tuple[bool, str]:
    """A secondary set back to "auto": its list is cleared and kept for undo during the session."""
    data = _copy()
    rows = data["secondary"].pop(str(task), [])
    if rows:
        data["undo"][str(task)] = rows
    ok, detail = save(data)
    return ok, (f"{task} follows your main model now; its list was cleared" if ok else detail)


def undo_secondary(task: str) -> Tuple[bool, str]:
    data = _copy()
    rows = data["undo"].pop(str(task), None)
    if rows is None:
        return False, "nothing to undo"
    data["secondary"][str(task)] = rows
    ok, detail = save(data)
    return ok, ("list restored" if ok else detail)


def _set_mark(ident: str, mark: str, on: bool, said: Tuple[str, str]) -> Tuple[bool, str]:
    ident = str(ident or "").strip().lower()
    if ":" not in ident:
        return False, "which model?"
    data = _copy()
    data[mark] = sorted(set(data[mark]) | {ident} if on else set(data[mark]) - {ident})
    ok, detail = save(data)
    return ok, (f"{ident} {said[0 if on else 1]}" if ok else detail)


def set_no_fallback(ident: str, on: bool) -> Tuple[bool, str]:
    return _set_mark(ident, "no_fallback", on, ("never falls back", "may fall back"))


def set_reserve(ident: str, on: bool) -> Tuple[bool, str]:
    return _set_mark(ident, "reserve", on, ("is a reserve: it answers when the others cannot, or take more than 5 s",
                                            "answers in its place in the list"))


# -- the main list, in Hermes' own config ---------------------------------------------------------------------------

def _hermes_config() -> Any:
    """Hermes' own reader and writer (``hermes_cli.config``: the ``fallback_providers`` ``hermes fallback`` writes).
    None when this Hermes has none."""
    try:
        from hermes_cli import config as hc  # type: ignore[import-not-found]

        if callable(getattr(hc, "load_config", None)) and callable(getattr(hc, "save_config", None)):
            return hc
    except Exception:
        logger.debug("kame: hermes_cli.config is not importable here", exc_info=True)
    return None


def _raw_rows(cfg: Any) -> List[Any]:
    out: List[Any] = []
    for key in ("fallback_providers", "fallback_model"):
        value = cfg.get(key) if isinstance(cfg, dict) else None
        out.extend(value if isinstance(value, list) else [value] if isinstance(value, dict) else [])
    return out


def _rows_of(cfg: Any) -> List[Dict[str, str]]:
    """The main list in a config (``fallback_providers``, then the legacy ``fallback_model``)."""
    return clean_list(_raw_rows(cfg))


def main_list() -> List[Dict[str, str]]:
    """The main list as Hermes has it now, read through Hermes' own loader."""
    hc = _hermes_config()
    if hc is None:
        return []
    try:
        return _rows_of(hc.load_config() or {})
    except Exception:
        return []


def set_main_list(rows: Any, seen: Any = None) -> Tuple[bool, str, List[Dict[str, str]]]:
    """Write the main list into Hermes' ``fallback_providers`` (the legacy ``fallback_model`` dropped, as ``hermes
    fallback`` does). ``seen`` is the list the page showed: when Hermes' own list changed since, nothing is written and
    the new list comes back (decisions/0009: re-read before saving, never overwrite the host)."""
    hc = _hermes_config()
    if hc is None:
        return False, "this Hermes has no config writer API Rotation can use; change the list with: hermes fallback", []
    try:
        now = main_list()
        if seen is not None and [identity(r) for r in clean_list(seen)] != [identity(r) for r in now]:
            return False, "the list was changed in Hermes since this page opened; here is the new one", now
        cfg = hc.load_config() or {}
        old = {}
        for r in _raw_rows(cfg):
            one = clean_row(r)
            if one is not None and isinstance(r, dict):
                old.setdefault(identity(one), r)
        chain = []
        for row in clean_list(rows):
            kept = dict(old.get(identity(row)) or {})
            kept.update(row)            # an entry Hermes wrote keeps its other keys (api_mode ...)
            chain.append(kept)
        cfg["fallback_providers"] = chain
        cfg.pop("fallback_model", None)
        hc.save_config(cfg)
        try:
            from .core import fallback_chain

            fallback_chain.forget()
        except Exception:
            pass
        n = len(chain)
        return True, f"{n} model{'' if n == 1 else 's'} saved in Hermes' fallback list", main_list()
    except Exception as exc:  # noqa: BLE001
        return False, f"could not save: {type(exc).__name__}: {exc}", main_list()


def set_main_model(model: Any, provider: Any) -> Tuple[bool, str]:
    """1.9.0.9 (owner point 90): row 0 of the main list is Hermes' own main model, changed here as Hermes' own
    ``/model <model> --provider <provider> --global`` changes it: ``hermes_cli.model_switch.switch_model`` resolves and
    checks the pick, ``persist_model_selection`` writes it to the profile's ``config.yaml``. New chats and every chat
    that follows the profile use it. (Hermes refuses a model write through ``config.set``: ``use_session_mutation_model``.)
    """
    name, prov = str(model or "").strip(), str(provider or "").strip()
    if not _plain_word(name) or not _plain_word(prov):
        return False, "write the model as provider/model"
    hc, ms = _hermes_config(), _model_switch()
    if hc is None or ms is None:
        return False, "this Hermes has no model writer API Rotation can use; change it with: /model <model> --global"
    try:
        cfg = hc.load_config() or {}
        result = ms.switch_model(raw_input=name, is_global=True, explicit_provider=prov, **_current_route(hc, cfg))
        if not getattr(result, "success", False):
            return False, f"Hermes refused {prov}/{name}: {getattr(result, 'error_message', '') or 'unknown model'}"
        ms.persist_model_selection(result)
        _forget_chain()
        shown = f"{getattr(result, 'target_provider', '') or prov}/{getattr(result, 'new_model', '') or name}"
        return True, f"{shown} is your main model now (saved in Hermes)"
    except Exception as exc:  # noqa: BLE001
        return False, f"could not save: {type(exc).__name__}: {exc}"


def _plain_word(text: str) -> bool:
    """A model or provider name safe to hand Hermes: something, no spaces, no leading dash (never a flag)."""
    return bool(text) and not any(c.isspace() for c in text) and not text.startswith("-")


def _model_switch() -> Any:
    """Hermes' own ``hermes_cli.model_switch`` when it has both halves ``/model --global`` uses, else None."""
    try:
        from hermes_cli import model_switch as ms  # type: ignore[import-not-found]
    except Exception:
        logger.debug("kame: hermes_cli.model_switch is not importable here", exc_info=True)
        return None
    ok = callable(getattr(ms, "switch_model", None)) and callable(getattr(ms, "persist_model_selection", None))
    return ms if ok else None


def _current_route(hc: Any, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """The route ``switch_model`` switches from: the profile's ``model:`` block and its named providers."""
    block = cfg.get("model")
    block = block if isinstance(block, dict) else {"default": block} if isinstance(block, str) else {}
    get_custom = getattr(hc, "get_compatible_custom_providers", None)
    return {"current_provider": str(block.get("provider") or ""),
            "current_model": str(block.get("default") or block.get("model") or ""),
            "current_base_url": str(block.get("base_url") or ""), "user_providers": cfg.get("providers"),
            "custom_providers": (get_custom(cfg) or []) if callable(get_custom) else []}


def _forget_chain() -> None:
    try:
        from .core import fallback_chain

        fallback_chain.forget()
    except Exception:
        pass


# -- presets (Hermes has none of its own) --------------------------------------------------------------------------

def save_preset(name: str, preset: Any, old_name: str = "") -> Tuple[bool, str]:
    label = str(name or "").strip()[:60]
    if not label:
        return False, "a preset needs a name"
    data = _copy()
    if old_name and old_name != label:
        # renamed, it keeps its place in the list
        data["presets"] = {label if k == str(old_name) else k: v for k, v in data["presets"].items()}
        if data.get("active_preset") == old_name:
            data["active_preset"] = label
    data["presets"][label] = preset if isinstance(preset, dict) else {}
    if not old_name:        # 1.9.1.6: what is saved is the setup in use, so the preset reads "in use" at once
        data["active_preset"] = label
    ok, detail = save(data)
    return ok, (f"preset {label} saved" if ok else detail)


def delete_preset(name: str) -> Tuple[bool, str]:
    data = _copy()
    if data["presets"].pop(str(name), None) is None:
        return False, "no such preset"
    if data.get("active_preset") == name:
        data["active_preset"] = ""
    ok, detail = save(data)
    return ok, (f"preset {name} deleted" if ok else detail)


def _models_of(preset: Dict[str, Any]) -> set:
    """Every model a preset names in its lists: whose Reserve marks it carries."""
    rows = [*(preset.get("fallbacks") or []), *(r for one in dict(preset.get("secondary") or {}).values() for r in one or [])]
    return {identity(r) for r in rows}


def apply_preset(name: str, lists_only: bool = False) -> Tuple[bool, str]:
    """Make a preset the setup: its main model and list go to Hermes (the model as ``/model --global`` writes it, the
    list in ``fallback_providers``), its secondaries' lists here. 2026-12-07: the page used to set the chat's model
    through ``config.set``, which this Hermes refuses for a model (``use_session_mutation_model``): the model never
    moved. Defect of 1.9.0.9's own code, caught before release. ``lists_only`` (1.9.1.6, owner point 276) leaves the
    main model as it is."""
    preset = (load().get("presets") or {}).get(str(name))
    if preset is None:
        return False, "no such preset"
    model = preset.get("model") if isinstance(preset.get("model"), dict) and not lists_only else {}
    if model.get("model") and model.get("provider"):
        ok, detail = set_main_model(model["model"], model["provider"])
        if not ok:
            return False, detail
    ok, detail, _now = set_main_list(preset.get("fallbacks") or [])
    if not ok:
        return False, detail
    data = _copy()
    for task, rows in dict(preset.get("secondary") or {}).items():
        data["secondary"][task] = clean_list(rows)
    if "reserve" in preset:
        data["reserve"] = sorted((set(data["reserve"]) - _models_of(preset)) | set(preset["reserve"]))
    data["active_preset"] = str(name)
    ok, detail = save(data)
    done = f"the fallbacks of {name} are in use; your main model stays" if lists_only else f"preset {name} in use"
    return ok, (done if ok else detail)


def _view_tasks(data: Dict[str, Any], config: Dict[str, Any], fallback_chain: Any):
    """Each background task Hermes' config names (or that has a list here), with its own model and list.
    Returns the rows and the store as it stands after any auto-clear."""
    tasks: List[Dict[str, Any]] = []
    block = config.get("auxiliary")
    names = set(block.keys()) if isinstance(block, dict) else set()
    names |= set(data.get("secondary") or {})
    for task in sorted(str(t) for t in names):
        own = fallback_chain.auxiliary_model(task) or ""
        if not own and fallback_chain.auxiliary_model(task) is not None and (data.get("secondary") or {}).get(task):
            # decisions/0009: a task set back to auto in Hermes loses its own list (kept for undo)
            clear_secondary(task)
            data = load()
        tasks.append({"task": task, "model": own, "default": not own,
                      "list": list((data.get("secondary") or {}).get(task) or []),
                      "undo": bool((data.get("undo") or {}).get(task))})
    return tasks, data


def _view_presets(data: Dict[str, Any], main: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """The presets, the one in use marked "modified" when the main list, or its Reserve marks, no longer match it."""
    presets = []
    marks = set(data.get("reserve") or [])
    for name, preset in dict(data.get("presets") or {}).items():
        same = [identity(r) for r in preset.get("fallbacks") or []] == [identity(r) for r in main] \
            and ("reserve" not in preset or set(preset["reserve"]) == marks & _models_of(preset))
        active = name == data.get("active_preset")
        presets.append({"name": name, "model": preset.get("model"), "fallbacks": preset.get("fallbacks") or [],
                        "secondary": preset.get("secondary") or {}, "active": active,
                        "modified": active and not same, "reserve": preset.get("reserve")})
    return presets


def view() -> Dict[str, Any]:
    """What the page shows: each secondary with its own model (Hermes' config) and list, the per-model switch, the
    presets ("modified" when the setup no longer matches the preset in use), and the main list as Hermes has it."""
    data = load()
    tasks: List[Dict[str, Any]] = []
    main: List[Dict[str, str]] = []
    try:
        from .core import fallback_chain

        _kind, config, _memo = fallback_chain._config(fallback_chain._home())   # parsed once per change of the file
        config = config if isinstance(config, dict) else {}
        main = _rows_of(config)
        tasks, data = _view_tasks(data, config, fallback_chain)
    except Exception:
        logger.debug("kame: could not read the background tasks", exc_info=True)
    presets = _view_presets(data, main)
    return {"secondary": tasks, "no_fallback": list(data.get("no_fallback") or []), "presets": presets,
            "reserve": list(data.get("reserve") or []),
            "main": main, "writable": _hermes_config() is not None}
