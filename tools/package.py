"""Build the distributable zip of the plugin, named after its own manifest.

    python tools/package.py

Unlike ``deploy.py`` this one does not care which interpreter runs it — it only
reads and writes inside this repository, never inside the Hermes install.

Three things it does that a hand-rolled ``zip -r`` did not, each one a mistake
that was actually made while building the 1.0.0 archive by hand:

* **The version comes from the manifest, never from an argument.** An archive
  named for a version its ``plugin.yaml`` does not carry is worse than no
  archive: it installs, it reports the wrong version, and every later question
  about which build is running has a wrong answer available.
* **``__pycache__`` never ships.** A stale ``.pyc`` compiled against a different
  source file is the one payload that can make an install behave like a version
  nobody wrote.
* **The paths inside are rooted at the plugin directory**, so unzipping into
  ``$HERMES_HOME/plugins`` produces exactly the directory Hermes expects, with
  no nesting to fix by hand.

It ends by listing what it wrote, because an archive built from the wrong
working tree looks identical from the outside.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: 1.9.0.5: ONE package. The provider profiles moved into the rotation plugin (``provider_profiles.py``).
#: 1.9.1.4: the companion ``hermes-kame-provider`` ships again, inside the same archive: on Hermes 1.0 only a
#: provider plugin of the home can take Gemini's profile through public names (``provider_profiles`` docstring).
#: Unzipped into ``$HERMES_HOME/plugins`` the archive gives both directories.
SOURCES = (ROOT / "hermes-kame-api-rotation", ROOT / "hermes-kame-provider")
#: 1.9.0.5 (owner, 2026-11-23): the optional bridge is no longer shipped either. API Rotation shows its live
#: line in the status bar and the chat, so only the Anthropic Messages wire waits for Hermes PR #133461.
#: ``hermes-kame-bridge/`` stays in the repository, frozen.
OPTIONAL = ()
SOURCE = SOURCES[0]  # the name earlier releases (and their tests) read
DIST = ROOT / "dist"

#: Nothing generated, nothing editor-local. Anything not matched here ships, so
#: a new source file is included by existing rather than by being listed.
#:
#: ``graphify-out`` is here for the same reason as the caches: it is generated
#: from the source beside it, it is 3.6 MB of it, and a knowledge graph of the
#: plugin is a thing the plugin's author reads, not a thing the plugin needs to
#: run. It appeared in the tree after 1.2.6 and would otherwise have shipped by
#: the "anything not matched here ships" rule above — which is the rule working,
#: and this is the answer it wanted.
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", "graphify-out"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".swp"}


def manifest_version(manifest: Path) -> str:
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip().strip('"').strip("'")
    raise SystemExit(f"no version in {manifest}")


def shipped_files(source: Path = SOURCE) -> list[Path]:
    out = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        if SKIP_DIRS & set(path.parts):
            continue
        if path.suffix in SKIP_SUFFIXES:
            continue
        out.append(path)
    return out


def build(source: Path, extra: tuple = ()) -> int:
    for one in (source, *extra):
        if not one.is_dir():
            print(f"source not found: {one}")
            return 2

    version = manifest_version(source / "plugin.yaml")
    DIST.mkdir(exist_ok=True)
    target = DIST / f"{source.name}-{version}.zip"

    files = [path for one in (source, *extra) for path in shipped_files(one)]
    # Deflate rather than store: the plugin is text, and the archive is small
    # enough that the difference is a courtesy rather than a saving.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(source.parent).as_posix())

    total = sum(path.stat().st_size for path in files)
    print(f"version : {version}  (from {source.name}/plugin.yaml)")
    print(f"wrote   : {target}")
    print(f"          {len(files)} file(s), {total:,} bytes -> "
          f"{target.stat().st_size:,} bytes")

    # The one check worth making on the way out: the archive must contain the
    # manifest at the path Hermes looks for it, or the zip is unusable in a way
    # that only shows up on somebody else's machine.
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
    for one in (source, *extra):
        wanted = f"{one.name}/plugin.yaml"
        if wanted not in names:
            print(f"FAIL: {wanted} is not in the archive")
            return 1
        print(f"          root: {wanted} present")
    return 0


def main() -> int:
    everything = SOURCES + tuple(o for o in OPTIONAL if (o / "plugin.yaml").exists())
    versions = {manifest_version(source / "plugin.yaml") for source in everything}
    if len(versions) != 1:
        print(f"FAIL: the plugins carry different versions: {sorted(versions)}")
        return 1
    # 1.9.0.5: no all-in-one archive (owner, 2026-11-23). 1.9.1.4: one archive, the rotation plugin with its
    # companion beside it, so the one zip a user installs still has everything.
    return build(SOURCES[0], SOURCES[1:])


if __name__ == "__main__":
    raise SystemExit(main())
