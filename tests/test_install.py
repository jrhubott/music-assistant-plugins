"""Installing the plugins into a server, as the Home Assistant apps do."""

from __future__ import annotations

import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import music_assistant

ROOT = Path(__file__).parent.parent
INSTALL = ROOT / "scripts" / "install.py"
# Starts the server without its development mode, adds a zone and looks at ElevenLabs.
START = """
import asyncio, sys
from pathlib import Path
from music_assistant.testing import full_mass_context

async def main():
    async with full_mass_context(Path(sys.argv[1])) as mass:
        assert not mass.dev_mode
        manifest = mass.get_provider_manifest("light_controller")
        assert manifest.has_setup_flow
        assert manifest.icon_images
        step = await mass.config.setup_provider("light_controller")
        title = "setup_flow.new_zone.title"
        shown = mass.translations.get_translation(title, owner="light_controller")
        assert shown == "New light zone", shown
        submit = mass.config.submit_setup_flow
        step = await submit(step.flow_id, {"zone_name": "Den", "action": "add_e131"})
        step = await submit(step.flow_id, {"name": "Truss", "host": "127.0.0.1"})
        step = await submit(step.flow_id, {"action": "save"})
        provider = mass.get_provider(step.result["instance_id"])
        async with asyncio.timeout(5):
            while provider._zone is None:
                await asyncio.sleep(0.01)
        print("a zone with", len(provider._zone.lights), "light")

        manifest = mass.get_provider_manifest("elevenlabs_tts")
        assert manifest.has_setup_flow
        assert manifest.icon_images
        title = "setup_flow.user.title"
        shown = mass.translations.get_translation(title, owner="elevenlabs_tts")
        assert shown == "Connect to ElevenLabs", shown

asyncio.run(main())
"""


@pytest.fixture
def server(tmp_path: Path) -> Path:
    """Return a copy of the server to change; its own providers, most of its size, are links."""
    original = Path(music_assistant.__file__).parent
    copy = tmp_path / "site" / "music_assistant"
    shutil.copytree(original, copy, ignore=shutil.ignore_patterns("providers", "__pycache__"))
    (copy / "providers").mkdir()
    for provider in (original / "providers").iterdir():
        if provider.name != "__pycache__":
            (copy / "providers" / provider.name).symlink_to(provider)
    return copy


def _run(server: Path, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - our own code
        [sys.executable, *command],
        cwd=server.parent,
        env=os.environ | {"PYTHONPATH": str(server.parent)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_installed_plugins_work_without_development_mode(server: Path, tmp_path: Path) -> None:
    installed = _run(server, str(INSTALL))
    assert installed.returncode == 0, installed.stderr
    assert (server / "providers" / "light_controller" / "NOTICE").is_file()
    assert (server / "providers" / "elevenlabs_tts" / "LICENSE").is_file()
    started = _run(server, "-c", START, str(tmp_path / "data"))
    assert started.returncode == 0, started.stderr
    assert "a zone with 1 light" in started.stdout

    # a server that has the provider is left alone
    again = _run(server, str(INSTALL))
    assert again.returncode != 0
    assert "already has a provider" in again.stderr


@pytest.mark.parametrize("domain", ["elevenlabs_tts", "light_controller"])
def test_a_server_that_has_one_of_the_plugins_is_refused(server: Path, domain: str) -> None:
    (server / "providers" / domain).mkdir()
    installed = _run(server, str(INSTALL))
    assert installed.returncode != 0
    assert f"already has a provider {domain}" in installed.stderr


def test_a_server_that_cannot_load_a_plugin_is_refused(server: Path) -> None:
    shutil.rmtree(server / "models")
    installed = _run(server, str(INSTALL))
    assert installed.returncode != 0
    assert "No module named 'music_assistant.models'" in installed.stderr


@pytest.mark.parametrize(
    ("requirement", "reason"),
    [("numpy<1", r"The server has numpy .*, but needs numpy<1"), ("no-such-package", "not have")],
)
def test_a_server_with_other_packages_is_refused(requirement: str, reason: str) -> None:
    check_requirements = runpy.run_path(str(INSTALL))["_check_requirements"]
    with pytest.raises(SystemExit, match=reason):
        check_requirements([requirement])
