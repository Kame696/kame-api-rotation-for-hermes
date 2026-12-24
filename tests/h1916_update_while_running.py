"""Host scenario for 1.9.1.6: KAME is updated while Hermes runs (Hermes' daily `plugins.auto_apply`, or `hermes plugins update`).

Runs inside Hermes' venv against a Hermes source. Prints one JSON line.
usage: h1916_update_while_running.py <plugin dir> <home> <which part is updated: plugin|companion>
Hermes publishes the updated provider package whole: a profile the new load does not register goes back to the google plugin's.
"""
import json
import os
import shutil
import sys
from pathlib import Path

plugin_dir, home, part = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
os.environ["HERMES_HOME"] = str(home)
google = home / "plugins" / "google"
google.mkdir(parents=True, exist_ok=True)
(google / "plugin.yaml").write_text("name: google\nkind: model-provider\nversion: 1.1.1\n", encoding="utf-8")
(google / "__init__.py").write_text(
    "import types\n"
    "from providers import register_provider\n"
    "from providers.base import ProviderProfile\n"
    "class GeminiProfile(ProviderProfile):\n"
    "    def create_client(self, **kw):\n"
    "        return types.SimpleNamespace(native=True, chat=types.SimpleNamespace(completions=object()))\n"
    "register_provider(GeminiProfile(name='gemini', aliases=('google',), auth_type='api_key',\n"
    "                                base_url='https://generativelanguage.googleapis.com/v1beta'))\n",
    encoding="utf-8")
main = home / "plugins" / "hermes-kame-api-rotation"
companion = home / "plugins" / "hermes-kame-provider"
if part == "companion":
    shutil.copytree(plugin_dir.parent / "hermes-kame-provider", companion, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

from hermes_cli import plugins as hp  # noqa: E402
import providers  # noqa: E402


def look() -> dict:
    prof = providers.get_provider_profile("gemini")
    owner = sys.modules.get(type(prof).__module__)
    return {"class": type(prof).__name__, "above": type(prof).__mro__[1].__name__, "alias": type(providers.get_provider_profile("google")).__name__,
            "module": type(prof).__module__, "newer": bool(getattr(owner, "UPDATED", False))}


out = {}
hp.discover_plugins(force=True)
out["before"] = look()
for folder in ((main, main / "kame_home_providers") if part == "plugin" else (companion,)):
    code = folder / "__init__.py"
    code.write_text(code.read_text(encoding="utf-8") + "\nUPDATED = True\n", encoding="utf-8")
from hermes_cli.plugins_activation import load_and_go_live  # noqa: E402

load_and_go_live(main.name if part == "plugin" else companion.name)
providers.refresh_bound_home()
out["after"] = look()
pkgs = [m for n, m in sys.modules.items() if n.endswith("provider_profiles") and hasattr(m, "install")]
out["loads"] = len(pkgs)
out["ensure"] = pkgs[-1].ensure() if pkgs else None
out["status"] = pkgs[-1].status() if pkgs else None
out["problems"] = pkgs[-1].problems() if pkgs else None
registry = sys.modules.get("kame_rotation_registry_v1")
served = list((getattr(registry, "homes", {}) or {}).values())
out["served_by_new_code"] = [bool(getattr(sys.modules.get(getattr(p, "__name__", "")), "UPDATED", False)) for p in served]
print(json.dumps(out))
