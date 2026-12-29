"""1.9.1.8: what a provider said once and need not say again after a restart.

A provider that refuses a request ending in the model's own turn says so with a 400, and each cut answer paid about two
seconds for it in every new process (Hermes starts one per command). Learned from the refusal itself, never from a name;
forgotten after 30 days, because a provider may start accepting it. Names of models only: no key, no text of the user.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Optional

KEEP_S = 30 * 86400.0
_CAP = 200


class Learned(set):
    """A set of ``provider:model`` read from disk at its first use and written when something new enters. Never raises."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self._name, self._read = name, False

    def _path(self) -> Optional[Path]:
        from . import state

        folder = state.state_dir()
        return None if folder is None else folder / self._name

    def _rows(self) -> dict:
        try:
            path, now = self._path(), time.time()
            rows = json.loads(path.read_text(encoding="utf-8")) if path is not None and path.exists() else {}
            return {str(k): float(at) for k, at in rows.items() if 0.0 <= now - float(at) < KEEP_S}
        except Exception:
            return {}

    def __contains__(self, identity: Any) -> bool:
        if not self._read:
            self._read = True
            self.update(self._rows())
        return super().__contains__(identity)

    def add(self, identity: Any) -> None:
        super().add(identity)
        try:
            path = self._path()
            if path is None:
                return
            rows = {**self._rows(), str(identity): time.time()}
            rows = dict(sorted(rows.items(), key=lambda kv: kv[1])[-_CAP:])
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
            temporary.write_text(json.dumps(rows), encoding="utf-8")
            os.replace(temporary, path)
        except Exception:                        # known for this process at least, as before 1.9.1.8
            return
