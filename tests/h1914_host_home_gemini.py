"""Host scenario for 1.9.1.4: Gemini from a plugin of the Hermes home, taken through public names only.

Runs inside Hermes' venv against a Hermes 1.0 source. Prints one JSON line.
usage: h1914_host_home_gemini.py <plugin dir> <home> <with companion: 0|1>
"""
import json
import os
import shutil
import sys
from pathlib import Path

plugin_dir, home = Path(sys.argv[1]), Path(sys.argv[2])
with_companion = len(sys.argv) > 3 and sys.argv[3] == "1"
os.environ["HERMES_HOME"] = str(home)

# A stand-in for the google plugin Hermes 1.0 installs in every home: a flat model-provider plugin whose profile
# speaks one API key per request and supplies its own client.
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
companion = home / "plugins" / "hermes-kame-provider"
if with_companion and not companion.exists():
    shutil.copytree(plugin_dir.parent / "hermes-kame-provider", companion,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

from hermes_cli import plugins as hp  # noqa: E402
import providers  # noqa: E402

out = {}
hp.discover_plugins(force=True)
prof = providers.get_provider_profile("gemini")
out["profile_class"] = type(prof).__name__
out["provider_source"] = providers.provider_source("gemini")
pkg = next((m for n, m in sys.modules.items() if n.endswith("provider_profiles") and hasattr(m, "install")), None)
out["status"] = pkg.status() if pkg else None
out["problems"] = pkg.problems() if pkg else None
try:
    cli = prof.create_client(api_key="AIzaFAKE_probe_key_0000000000000000000", base_url=prof.base_url)
    out["client_class"] = type(cli).__name__
    out["client_native_untouched"] = bool(getattr(cli, "native", False))
except Exception as exc:  # pragma: no cover - reported, not raised
    out["client_error"] = repr(exc)
out["ensure"] = pkg.ensure() if pkg else None
out["groq_class"] = type(providers.get_provider_profile("groq")).__name__ if providers.get_provider_profile("groq") else None
print(json.dumps(out))
