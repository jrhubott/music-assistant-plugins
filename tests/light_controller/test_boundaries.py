"""The engine and the drivers stay independent of Music Assistant and Sendspin."""

from __future__ import annotations

import ast
import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement

PACKAGE = Path(__file__).parents[2] / "providers" / "light_controller"
ENGINE = PACKAGE / "engine"
DRIVERS = PACKAGE / "drivers"
# Packages the engine may use besides the standard library. Each must be one that every supported
# server version ships itself, because the plugin always uses the server's version.
SERVER_PACKAGES = {"numpy"}
# Packages for the drivers, which the server installs for a provider of its own.
PROVIDER_PACKAGES = {"hue_entertainment": "hue_entertainment"}


def _server_requirements() -> dict[str, Requirement]:
    lines = importlib.metadata.requires("music-assistant") or []
    requirements = [Requirement(line) for line in lines]
    return {
        requirement.name.lower(): requirement
        for requirement in requirements
        if requirement.marker is None or requirement.marker.evaluate({"extra": ""})
    }


@pytest.mark.parametrize("package", sorted(SERVER_PACKAGES))
def test_shared_packages_come_from_the_server(package: str) -> None:
    requirement = _server_requirements().get(package)
    assert requirement is not None, f"the server does not ship {package}"
    assert requirement.specifier.contains(importlib.metadata.version(package))


@pytest.mark.parametrize("path", sorted(ENGINE.rglob("*.py")), ids=lambda p: p.name)
def test_engine_imports(path: Path) -> None:
    _check_imports(path, len(path.relative_to(ENGINE).parts), SERVER_PACKAGES)


@pytest.mark.parametrize("path", sorted(DRIVERS.rglob("*.py")), ids=lambda p: p.name)
def test_driver_imports(path: Path) -> None:
    _check_imports(
        path,
        len(path.relative_to(PACKAGE).parts),
        SERVER_PACKAGES | set(PROVIDER_PACKAGES),
        forbidden="adapters",
    )


@pytest.mark.parametrize(("package", "provider"), PROVIDER_PACKAGES.items())
def test_provider_packages_have_the_version_of_the_server(package: str, provider: str) -> None:
    server = importlib.util.find_spec("music_assistant")
    assert server is not None
    assert server.origin is not None
    manifest = Path(server.origin).parent / "providers" / provider / "manifest.json"
    requirements = [Requirement(line) for line in json.loads(manifest.read_text())["requirements"]]
    [pinned] = [item for item in requirements if item.name.replace("-", "_") == package]
    assert pinned.specifier.contains(importlib.metadata.version(package))


def test_the_manifest_accepts_the_packages_of_the_server() -> None:
    manifest = json.loads((PACKAGE / "manifest.json").read_text())
    requirements = [Requirement(line) for line in manifest["requirements"]]
    assert {item.name.replace("-", "_") for item in requirements} == set(PROVIDER_PACKAGES)
    for item in requirements:
        assert item.specifier.contains(importlib.metadata.version(item.name))


def _check_imports(path: Path, depth: int, allowed: set[str], forbidden: str = "") -> None:
    """Check the imports of a file that may go up `depth` packages."""
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules = [node.module or ""]
        elif isinstance(node, ast.ImportFrom):
            assert node.level <= depth, f"line {node.lineno} reaches outside"
            assert (node.module or "").split(".")[0] != (forbidden or None), "imports an adapter"
            continue
        else:
            continue
        for module in modules:
            package = module.split(".")[0]
            assert package in sys.stdlib_module_names | allowed, f"imports {module}"
