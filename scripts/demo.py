"""
Serve Music Assistant with this plugin on this computer only, to try the setup screens.

Nothing real is involved: the server keeps its data in a temporary folder and finds no devices, and
any address given for a Hue bridge reaches a simulated one.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from hue_entertainment import HueEntertainmentAPI

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from music_assistant import testing  # noqa: E402
from tests.light_controller.fake_hue_bridge import FakeHueBridge  # noqa: E402

PORT = 8195


async def main() -> None:
    """Run until the program is stopped."""
    bridge = FakeHueBridge()
    await bridge.start()
    try:
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(HueEntertainmentAPI, "base_url", bridge.url),
            patch("music_assistant.testing.use_ephemeral_server_ports", _use_known_port),
        ):
            async with testing.full_mass_context(Path(folder), dev_providers_paths=(ROOT,)):
                print(f"Open http://127.0.0.1:{PORT}")
                await asyncio.Event().wait()
    finally:
        await bridge.close()


_ephemeral_ports = testing.use_ephemeral_server_ports


@contextmanager
def _use_known_port() -> Iterator[None]:
    """Use the ports of the tests, with a fixed one for the web interface."""
    controller = "music_assistant.controllers.webserver.controller"
    with _ephemeral_ports(), patch(f"{controller}.DEFAULT_SERVER_PORT", PORT):
        yield


if __name__ == "__main__":
    asyncio.run(main())
