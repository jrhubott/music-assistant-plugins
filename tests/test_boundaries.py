"""The engine stays independent of Music Assistant and Sendspin."""

from __future__ import annotations

import ast
import importlib.metadata
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement

ENGINE = Path(__file__).parent.parent / "light_controller" / "engine"
# Packages the engine may use besides the standard library. Each must be one that every supported
# server version ships itself, because the plugin always uses the server's version.
SERVER_PACKAGES = {"numpy"}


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
    depth = len(path.relative_to(ENGINE).parts)
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules = [node.module or ""]
        elif isinstance(node, ast.ImportFrom):
            assert node.level <= depth, f"line {node.lineno} reaches outside the engine"
            continue
        else:
            continue
        for module in modules:
            package = module.split(".")[0]
            assert package in sys.stdlib_module_names | SERVER_PACKAGES, f"imports {module}"
