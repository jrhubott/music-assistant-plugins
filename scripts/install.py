"""
Install the plugins into a Music Assistant server, as some of the server's own providers.

For building server images: the server only loads other providers from the public catalog, or in
its development mode. Run it with the Python of the server, which needs nothing else:

    python scripts/install.py

It fails when the server does not suit a plugin, so that such an image is never published.
"""

from __future__ import annotations

import compileall
import importlib
import importlib.metadata
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = ROOT / "providers"


def main() -> None:
    """Install every plugin and check that the server can load it."""
    server = _find_server()
    for manifest in sorted(PLUGINS.glob("*/manifest.json")):
        _install(manifest.parent, server)


def _install(plugin: Path, server: Path) -> None:
    """Install one plugin, unless the server does not suit it."""
    manifest = json.loads((plugin / "manifest.json").read_text())
    domain = manifest["domain"]
    _check_requirements(manifest["requirements"])

    target = server / "providers" / domain
    if target.exists():
        sys.exit(f"The server already has a provider {domain}")
    shutil.copytree(plugin, target, ignore=shutil.ignore_patterns("__pycache__"))
    compileall.compile_dir(target, quiet=1)
    _add_texts(server, plugin, domain)

    package = f"music_assistant.providers.{domain}"
    importlib.import_module(package)
    for module in sorted(plugin.glob("[!_]*.py")):
        importlib.import_module(f"{package}.{module.stem}")
    print(f"Installed {manifest['name']} into {target}")


def _find_server() -> Path:
    """Return the folder of the server package."""
    spec = importlib.util.find_spec("music_assistant")
    if spec is None or spec.origin is None:
        sys.exit("Music Assistant is not installed for this Python")
    return Path(spec.origin).parent


def _check_requirements(requirements: list[str]) -> None:
    """Refuse a server with other versions of the packages: it must keep the ones it has."""
    for requirement in map(Requirement, requirements):
        try:
            version = importlib.metadata.version(requirement.name)
        except importlib.metadata.PackageNotFoundError:
            sys.exit(f"The server does not have {requirement.name}")
        if not requirement.specifier.contains(version):
            sys.exit(f"The server has {requirement.name} {version}, but needs {requirement}")


def _add_texts(server: Path, plugin: Path, domain: str) -> None:
    """Add the texts to those of the server, which reads its own providers' texts from one file."""
    path = server / "translations" / "en.json"
    texts = json.loads(path.read_text(encoding="utf-8"))
    strings = json.loads((plugin / "strings.json").read_text(encoding="utf-8"))
    texts.update(_flatten(strings, f"provider.{domain}."))
    path.write_text(json.dumps(texts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _flatten(strings: dict[str, Any], prefix: str) -> dict[str, str]:
    """Return nested texts by their full key."""
    flat: dict[str, str] = {}
    for key, value in strings.items():
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{prefix}{key}."))
        else:
            flat[f"{prefix}{key}"] = value
    return flat


if __name__ == "__main__":
    main()
