"""The plugin in a real server, against a simulated ElevenLabs."""

from __future__ import annotations

import sys

import pytest
from aiohttp.test_utils import TestServer
from music_assistant_models.enums import ProviderTier

from music_assistant.mass import MusicAssistant
from music_assistant.models.plugin import PluginProvider

from .test_provider import API_KEY, AUDIO, FakeElevenLabs

DOMAIN = "elevenlabs_tts"


async def test_setup_and_speech(mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    """An added provider offers its voices and serves the speech it renders."""
    assert mass.get_provider_manifest(DOMAIN).tier == ProviderTier.COMMUNITY
    step = await mass.config.setup_provider(DOMAIN)
    async with TestServer(FakeElevenLabs().create_app()) as api:
        # the name the server imports the plugin by
        helpers = sys.modules[f"music_assistant.providers.{DOMAIN}.helpers"]
        monkeypatch.setattr(helpers, "API_BASE_URL", str(api.make_url("")).rstrip("/"))
        step = await mass.config.submit_setup_flow(step.flow_id, {"api_key": API_KEY})
        assert step.result is not None
        provider = mass.get_provider(step.result["instance_id"])
        assert isinstance(provider, PluginProvider)

        assert [engine.name for engine in await provider.get_tts_engines()] == ["adam", "Zoe"]
        details = await provider.get_tts_message("Hello")
        assert isinstance(details.path, str)
        async with mass.http_session.get(details.path) as response:
            assert await response.read() == AUDIO
