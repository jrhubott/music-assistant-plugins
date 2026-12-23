"""Setup flow for the House DJ plugin."""

from __future__ import annotations

from typing import TYPE_CHECKING

from music_assistant.helpers.plugin_engines import (
    create_ai_engine_config_entries,
    create_tts_engine_config_entries,
    get_ai_engines,
    get_tts_engines,
    resolve_ai_engine_setting,
    resolve_tts_engine_setting,
)
from music_assistant.models.setup_flow import AbortFlow

from .config import get_weather_location_entries
from .constants import CONF_AI_ENGINE, CONF_TTS_ENGINE
from .migration import find_ai_radio, get_ai_radio_engines

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ConfigEntry

    from music_assistant.models.setup_flow import SetupSession


async def run_setup(session: SetupSession) -> None:
    """
    Run the House DJ setup flow.

    Collects the mandatory AI and text-to-speech engines the stations run on, plus the
    optional weather location used by stations that reference weather placeholders.
    The flow aborts when no plugin currently provides an AI or TTS engine. After AI Radio, it
    only asks for an engine that is gone, as everything else is copied.

    :param session: The setup session driving the flow.
    """
    if not await get_ai_engines(session.mass):
        raise AbortFlow("no_ai_engine")
    if not await get_tts_engines(session.mass):
        raise AbortFlow("no_tts_engine")
    is_new = session.context.instance_id is None
    engines = get_ai_radio_engines(session.mass) if is_new else {}
    ai_engine, tts_engine = engines.get(CONF_AI_ENGINE), engines.get(CONF_TTS_ENGINE)
    has_ai_engine = ai_engine and await resolve_ai_engine_setting(session.mass, ai_engine)
    has_tts_engine = tts_engine and await resolve_tts_engine_setting(session.mass, tts_engine)
    if has_ai_engine and has_tts_engine:
        await session.finish(engines)
        return
    weather_city, weather_country = await get_weather_location_entries(
        session.mass, session.context.instance_id
    )
    entries: list[ConfigEntry] = [
        *await create_ai_engine_config_entries(session.mass, CONF_AI_ENGINE, required=True),
        *await create_tts_engine_config_entries(session.mass, CONF_TTS_ENGINE, required=True),
        # the weather location comes along with the settings of AI Radio
        *(() if is_new and find_ai_radio(session.mass) else (weather_city, weather_country)),
    ]
    for entry in entries:
        if (prefill := {**engines, **session.context.setup_data}.get(entry.key)) is not None:
            entry.value = prefill
    values = await session.form(entries, step_id="user", last_step=True)
    await session.finish(values)
