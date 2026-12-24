r"""Copy the working tree of the plugin over the installed one.

Run it with an interpreter that can prove it writes to the real Hermes
directory. The script checks that itself and refuses otherwise::

    python tools/deploy.py

The reason is not style. Several interpreters and shells on this machine run
inside an app container that redirects ``AppData\Local`` into a per-package
``LocalCache``. A copy made from one of those lands in a private shadow of the
plugins directory that Hermes never reads -- and the shadow is *consistent*, so
every check afterwards reads the same redirected path and truthfully reports the
version that was just written there. The deploy looks like it succeeded, the
manifest check passes, and Hermes goes on running the previous release. That is
how 1.0.8 was lost: it was deployed on 20 Aug and never ran once.

Since 1.1.0 the refusal is empirical rather than positional. The script writes
a uniquely named probe file into the Hermes home and then looks for that exact
name under ``%LOCALAPPDATA%\Packages\*\LocalCache\Local\hermes\``. If it
turns up there, this process is being redirected and the deploy is refused. If
it does not, the write went to the real directory -- which is the only thing
worth knowing, and the only way to know it that a redirected process cannot
fake. The old rule (the interpreter must live under the Hermes directory) was
sound but too narrow: it also refused interpreters that were demonstrably
writing to the real tree, which left the deploy needing a human at a keyboard
for no reason.

A post-copy manifest comparison is still printed, but it is the second line of
defence, not the first: inside a container it would agree with itself. Since
1.1.2 the copy is also verified file by file, by digest, through whichever
route it was written with.

**The way out (1.1.2).** Refusing is correct and it is not a deploy. When the
probe says this process is redirected, the script now tries the same directory
through the local administrative share -- ``\\localhost\C$\Users\...`` -- and
probes *that* the same way. The redirection is a filter on the path, and the
share reaches the volume by another road, so the probe answers honestly for
each route independently. If the second route is clean the deploy goes through
it and says so; if it is not, the refusal stands exactly as before. Nothing is
assumed about which one works today: both are measured, every run.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import uuid
from pathlib import Path
from typing import Optional

HERMES_HOME = Path.home() / "AppData/Local/hermes"
SOURCE = Path(__file__).resolve().parents[1] / "hermes-kame-api-rotation"
TARGET = HERMES_HOME / "plugins/hermes-kame-api-rotation"
# 1.8.1.0: the Desktop half ships inside the package at desktop/plugin.js (the
# unified-package door), so the copytree below installs it. What this script
# still does is remove the standalone copy earlier releases put in
# desktop-plugins/ -- left there, Desktop would load the panel twice.
LEGACY_DESKTOP = HERMES_HOME / "desktop-plugins/hermes-kame-api-rotation"
VENV_PYTHON = HERMES_HOME / "hermes-agent/venv/Scripts/python.exe"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")

# Path fragments that only ever appear in a virtualized or store-managed
# interpreter. Any one of them means AppData\Local is not what it claims.
CONTAINER_MARKERS = (
    "localcache",
    "windowsapps",
    "pythonsoftwarefoundation",
)


def version_of(manifest: Path) -> str:
    if not manifest.is_file():
        return "(no manifest)"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip().strip('"')
    return "(no version)"


def unc_view(path: Path) -> Optional[Path]:
    r"""The same local directory reached through the administrative share.

    ``C:\Users\...`` becomes ``\\localhost\C$\Users\...``: the same bytes on
    the same volume, reached through the network redirector instead of through
    the container's redirected view of the drive. Returns ``None`` for a path
    that has no drive letter to translate, and for one that is already a UNC
    path -- there is no second road out of the second road.
    """
    drive = path.drive
    if len(drive) != 2 or not drive.endswith(":"):
        return None
    return Path(f"//localhost/{drive[0]}$") / path.relative_to(path.anchor)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_interpreter() -> str:
    """Return an error message, or an empty string when the write goes home.

    Two independent reasons to refuse, reported separately so the output says
    which one fired rather than only that something was wrong.
    """
    executable = Path(sys.executable).resolve()
    lowered = str(executable).lower()

    hit = next((m for m in CONTAINER_MARKERS if m in lowered), "")
    if hit:
        return (
            f"interpreter runs inside an app container (matched {hit!r}).\n"
            "Its AppData/Local is redirected, so this copy would land in a "
            "private shadow that Hermes never reads."
        )

    return probe_redirection(HERMES_HOME)


def probe_redirection(home: Path) -> str:
    """Write a probe into the Hermes home and see whether it lands in a shadow.

    The redirection this guards against is per-process and invisible from
    inside: reads fall through to the real tree, so every check made by
    reading agrees with reality right up until the moment a write is needed.
    The only question that cannot be faked is where a write actually goes, so
    that is the question this asks -- one file, unique name, deleted straight
    away, and a scan of every package's redirected view for it.
    """
    token = f".kame-probe-{uuid.uuid4().hex}"
    probe = home / token
    shadow_root = Path.home() / "AppData/Local/Packages"

    try:
        probe.write_text("deploy probe\n", encoding="utf-8")
    except OSError as exc:
        return f"could not write to {home} at all ({exc})."

    try:
        found = sorted(shadow_root.glob(f"*/LocalCache/Local/hermes/{token}"))
    except OSError:
        found = []
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
        # A probe that landed in a shadow is deleted from the shadow by the
        # line above (same redirection), so nothing is left behind either way.

    if found:
        return (
            "this process writes into an app container's private copy of the "
            f"Hermes directory:\n  {found[0].parent}\n"
            "Reads fall through to the real tree, so a deploy made from here "
            "would look correct and change nothing."
        )
    return ""


def record_deploy() -> None:
    """Append this deploy to ``04_plugins/kame/data/deploys.jsonl``, so ``tools/turns_db.py`` knows which version made
    each real call (project health study P-A, 2026-12-02). A failure here never fails the deploy."""
    import importlib.util
    import json
    import subprocess
    from datetime import datetime

    try:
        spec = importlib.util.spec_from_file_location("kame_integrity_for_deploy", SOURCE / "integrity.py")
        integrity = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(integrity)
        build = integrity.fingerprint(str(SOURCE))
    except Exception as exc:  # the record is a convenience; say why it is thin
        build = f"unknown ({type(exc).__name__})"
    head = subprocess.run(["git", "-C", str(SOURCE), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    row = {"at": datetime.now().isoformat(timespec="seconds"), "port": "hermes",
           "version": version_of(SOURCE / "plugin.yaml"), "build": build,
           "source": f"tools/deploy.py (git {head or '?'}, working tree may differ)"}
    path = SOURCE.parents[1] / "data" / "deploys.jsonl"     # 04_plugins/kame/data/
    try:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"recorded   : {path.name} <- {row['version']} {build}")
    except OSError as exc:
        print(f"recorded   : could not append to {path} ({exc})")


def main() -> int:
    # 2026-12-07: it takes no arguments, and `deploy.py --help` once deployed for real. Any argument now prints this
    # file's docstring and stops, so asking how it works never installs anything.
    if len(sys.argv) > 1:
        print(__doc__)
        print("deploy.py takes no arguments; run it bare to deploy.")
        return 2
    if not SOURCE.is_dir():
        print(f"source not found: {SOURCE}")
        return 2

    problem = check_interpreter()
    print(f"interpreter: {sys.executable}")

    home, target, legacy_desktop = HERMES_HOME, TARGET, LEGACY_DESKTOP
    if problem:
        # The direct road is redirected. Measure the other one before giving
        # up: a refusal is the right answer to "this would land in a shadow",
        # and the wrong answer to "this machine cannot be deployed to today".
        alternative = unc_view(HERMES_HOME)
        second = probe_redirection(alternative) if alternative else "no share view to try"
        if second:
            print()
            print("REFUSING TO DEPLOY")
            print(problem)
            print()
            print(f"the share view was tried too and is no better: {second}")
            print()
            print("Run it again with the Hermes venv interpreter:")
            print(f'  "{VENV_PYTHON}" tools/deploy.py')
            if not VENV_PYTHON.is_file():
                print()
                print(
                    "  (that interpreter is not visible from here either, which is "
                    "itself\n   evidence of the redirection -- run the command from "
                    "a plain shell,\n   not from this one)"
                )
            return 3
        home = alternative
        target = home / "plugins/hermes-kame-api-rotation"
        legacy_desktop = home / "desktop-plugins/hermes-kame-api-rotation"
        print()
        print("this process is redirected, so the deploy goes through the share view:")
        print(f"  {home}")
        print("(probed: a write there does not appear in any package's LocalCache)")
        print()

    source_version = version_of(SOURCE / "plugin.yaml")
    print(f"source     : {SOURCE}  ({source_version})")
    print(f"target     : {target}  ({version_of(target / 'plugin.yaml')})")

    # Overwrite in place rather than wiping the directory first. A running
    # Hermes holds handles inside it -- ``__pycache__`` at least -- and a
    # deploy that starts by deleting a directory it cannot delete leaves a
    # half-installed plugin behind. Files that no longer exist in the source
    # are removed afterwards, one at a time, and a locked one is reported
    # instead of aborting the deploy that already succeeded.
    shutil.copytree(SOURCE, target, ignore=IGNORE, dirs_exist_ok=True)
    # OneDrive marks a new folder read-only and copytree carries the mark: Hermes could not remove such a folder when the
    # user uninstalls or updates the plugin (2026-12-24, seen on a scratch home).
    for folder in (target, *(path for path in target.rglob("*") if path.is_dir())):
        os.chmod(folder, 0o777)

    wanted = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    for path in sorted(target.rglob("*"), reverse=True):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.relative_to(target).as_posix() in wanted:
            continue
        try:
            path.unlink()
            print(f"removed    : {path.relative_to(target).as_posix()}")
        except OSError as exc:
            print(f"stale file left behind: {path} ({exc})")

    if (target / "desktop" / "plugin.js").is_file():
        print(f"desktop    : {target / 'desktop' / 'plugin.js'} (turn on in Settings > Plugins)")
    else:
        print("desktop    : desktop/plugin.js missing - the chip and /kame page will not appear")
    if legacy_desktop.is_dir():
        try:
            shutil.rmtree(legacy_desktop)
            print(f"removed    : old standalone panel copy {legacy_desktop}")
        except OSError as exc:
            print(f"old standalone panel copy left behind: {legacy_desktop} ({exc})")

    landed = version_of(target / "plugin.yaml")
    # Compiled bytecode left by the running Hermes is not part of the deploy
    # and counting it makes the number drift upwards on every run.
    files = sum(
        1
        for path in target.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )
    print(f"copied     : {files} file(s), manifest now {landed}")
    if landed != source_version:
        print("the installed manifest does not match the source - wrong filesystem?")
        return 1

    # Every file, by content, read back through the same route it was written
    # with. The version line above proves a manifest arrived; this proves the
    # code did -- and it is the check that would have caught the deploy of
    # 1.0.8 that never ran, whichever road it had taken.
    differs = []
    for relative in sorted(wanted):
        landed_file = target / relative
        try:
            if not landed_file.is_file() or digest(landed_file) != digest(SOURCE / relative):
                differs.append(relative)
        except OSError as exc:
            differs.append(f"{relative} ({exc})")
    if differs:
        print(f"verified   : {len(differs)} file(s) DIFFER after the copy:")
        for relative in differs[:10]:
            print(f"             {relative}")
        return 1
    print(f"verified   : {len(wanted)} file(s) match the source by digest")
    record_deploy()

    # This script writes the base home and nothing else, which is the whole
    # install on a machine with one profile and half of it on a machine with
    # several: Hermes gives each profile its own ``plugins/`` and a profile
    # runs whatever is in *its* directory. Saying so here because the drift is
    # otherwise silent and self-consistent — the default profile's panel shows
    # the new version and agrees with every check made from it.
    profiles = home / "profiles"
    also: list = []
    if profiles.is_dir():
        for entry in sorted(profiles.iterdir()):
            if (entry / "plugins" / SOURCE.name).is_dir():
                also.append(entry.name)
    if also:
        print()
        print(f"NOTE       : {len(also)} profile(s) also carry this plugin "
              f"({', '.join(also)})")
        print("             and are NOT written by this script. Run:")
        print("               python tools/deploy_profiles.py")
        print("             then confirm with:")
        print("               python tools/fingerprints.py")

    print()
    print("Restart Hermes for the new code to load. A deployed plugin that was")
    print("never restarted into is the same as a plugin that was never deployed.")
    # 2026-12-08: the desktop app's chats run in the gateway, a separate process that survives closing and
    # reopening the app; it kept yesterday's build and stopped every title job after this deploy.
    print("The gateway is a process of its own and keeps the old build across an app restart:")
    print("    hermes gateway restart")
    print("then check state.json 'processes': every live pid shows the new build.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
