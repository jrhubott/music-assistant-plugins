"""The audio pipeline: from timestamped music features to a `MusicState`."""

from .events import (
    BeatEvent,
    DominantFrequencyEvent,
    FeatureEvent,
    LoudnessEvent,
    OnsetEvent,
    PaletteEvent,
    SongEvent,
    SpectrumEvent,
    TrackEvent,
    TrackInfo,
    UpcomingTrack,
)
from .pipeline import AudioPipeline
from .replay import ReplaySource
from .source import AudioSource, FeatureSink, SourceUnavailableError
from .stage import AnalysisStage
from .state import MusicState

__all__ = [
    "AnalysisStage",
    "AudioPipeline",
    "AudioSource",
    "BeatEvent",
    "DominantFrequencyEvent",
    "FeatureEvent",
    "FeatureSink",
    "LoudnessEvent",
    "MusicState",
    "OnsetEvent",
    "PaletteEvent",
    "ReplaySource",
    "SongEvent",
    "SourceUnavailableError",
    "SpectrumEvent",
    "TrackEvent",
    "TrackInfo",
    "UpcomingTrack",
]
