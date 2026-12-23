"""A Hue bridge on this machine: its web interface, and its encrypted stream through OpenSSL."""

from __future__ import annotations

import asyncio
import shutil
import socket
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestServer
from hue_entertainment import LightColorCommand

APP_KEY = "test-app"
CLIENT_KEY = "00112233445566778899aabbccddeeff"
AREA_ID = "11111111-2222-3333-4444-555555555555"
OTHER_AREA_ID = "99999999-2222-3333-4444-555555555555"
BRIDGE_ID = "001788FFFE000001"
_PATH = "/clip/v2/resource/entertainment_configuration"


class FakeHueBridge:
    """Runs one area at a time and, like the real one, refuses to start an active one."""

    def __init__(self) -> None:
        self.active: set[str] = set()
        self.actions: list[tuple[str, str]] = []
        self.fail_starts = 0
        self.start_delay_s = 0.0
        self.button_pressed = True
        # the light and the place of each channel, in every area
        self.lights = [("left", (-1.0, 0.5, 0.0)), ("right", (1.0, 0.5, 0.0))]
        app = web.Application()
        app.router.add_get(_PATH, self._list)
        app.router.add_get(_PATH + "/{area}", self._get)
        app.router.add_put(_PATH + "/{area}", self._put)
        app.router.add_get("/clip/v2/resource/{kind}", self._empty)
        app.router.add_post("/api", self._pair)
        app.router.add_get("/api/config", self._config)
        self._server = TestServer(app)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.port}"

    async def start(self) -> None:
        await self._server.start_server()

    async def close(self) -> None:
        await self._server.close()

    def _describe(self, area: str) -> dict[str, Any]:
        channels = [
            {
                "channel_id": index,
                "position": {"x": x, "y": y, "z": z},
                "members": [{"service": {"rid": light, "rtype": "entertainment"}, "index": 0}],
            }
            for index, (light, (x, y, z)) in enumerate(self.lights)
        ]
        return {
            "id": area,
            "metadata": {"name": "Den" if area == AREA_ID else "Hall"},
            "status": "active" if area in self.active else "inactive",
            "channels": channels,
        }

    async def _list(self, request: web.Request) -> web.Response:
        return web.json_response({"data": [self._describe(a) for a in (AREA_ID, OTHER_AREA_ID)]})

    async def _get(self, request: web.Request) -> web.Response:
        return web.json_response({"data": [self._describe(request.match_info["area"])]})

    async def _put(self, request: web.Request) -> web.Response:
        # a real bridge also finishes a request when the client goes away
        action = (await request.json())["action"]
        return await asyncio.shield(self._act(request, action))

    async def _act(self, request: web.Request, action: str) -> web.Response:
        area = request.match_info["area"]
        assert request.headers["hue-application-key"] == APP_KEY
        self.actions.append((action, area))
        if action == "stop":
            self.active.discard(area)
            return web.json_response({"data": []})
        await asyncio.sleep(self.start_delay_s)
        if self.fail_starts or self.active:
            self.fail_starts = max(0, self.fail_starts - 1)
            raise web.HTTPForbidden
        self.active.add(area)
        return web.json_response({"data": []})

    async def _pair(self, request: web.Request) -> web.Response:
        if not self.button_pressed:
            return web.json_response([{"error": {"type": 7, "description": "not pressed"}}])
        assert (await request.json())["generateclientkey"]
        return web.json_response([{"success": {"username": APP_KEY, "clientkey": CLIENT_KEY}}])

    async def _config(self, request: web.Request) -> web.Response:
        return web.json_response({"name": "Bridge", "bridgeid": BRIDGE_ID})

    async def _empty(self, request: web.Request) -> web.Response:
        return web.json_response({"data": []})


class FakeStreamer:
    """Takes the place of the encrypted stream and records its frames."""

    def __init__(self) -> None:
        self.is_connected = False
        self.frames: list[list[LightColorCommand]] = []

    def connect(self, host: str, username: str, clientkey: str, area_id: str) -> None:
        assert (username, clientkey) == (APP_KEY, CLIENT_KEY)
        self.is_connected = True

    def disconnect(self) -> None:
        self.is_connected = False

    def set_color_mode(self, mode: object, gamuts: object = None) -> None:
        pass

    def send_colors(self, commands: list[LightColorCommand]) -> None:
        self.frames.append(commands)


class DtlsServer:
    """OpenSSL's test server, which decrypts what is sent to it."""

    def __init__(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", 0))
            self.port: int = sock.getsockname()[1]
        self.received = b""
        self._process: asyncio.subprocess.Process | None = None
        self._reader: asyncio.Task[None] | None = None

    @staticmethod
    def is_available() -> bool:
        return shutil.which("openssl") is not None

    async def start(self) -> None:
        self._process = await asyncio.create_subprocess_exec(
            *("openssl", "s_server", "-dtls1_2", "-accept", f"127.0.0.1:{self.port}"),
            *("-nocert", "-psk_identity", APP_KEY, "-psk", CLIENT_KEY),
            *("-cipher", "PSK-AES128-GCM-SHA256"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self._reader = asyncio.create_task(self._read(self._process))
        async with asyncio.timeout(5):
            while b"ACCEPT" not in self.received:  # noqa: ASYNC110 - polls plain data
                await asyncio.sleep(0.01)

    async def close(self) -> None:
        assert self._process is not None
        assert self._reader is not None
        self._process.kill()
        await self._process.wait()
        await self._reader

    async def _read(self, process: asyncio.subprocess.Process) -> None:
        assert process.stdout is not None
        while data := await process.stdout.read(4096):
            self.received += data
