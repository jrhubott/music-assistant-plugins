"""
Compare the light shows with those of the Hue plugin in the Music Assistant server fork.

Plays made-up music through the plugin's own renderer and through this project, and compares
every light in every frame. Run it from this repository:

    uv run python scripts/compare_with_hue.py ../server --ref fork/stable
"""

from __future__ import annotations

import argparse
import importlib
import itertools
import math
import random
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "providers"))

from light_controller.engine.audio import (
    BeatEvent,
    OnsetEvent,
    PaletteEvent,
    SongEvent,
    SpectrumEvent,
    TrackEvent,
)
from light_controller.engine.audio.song import SongAnalysis, build_song_map
from light_controller.engine.color import Color
from light_controller.engine.effects import HUE_SHOWS, PartySettings, ShowSettings
from light_controller.engine.effects.classic import FLASHING, SMOOTH
from light_controller.engine.effects.palettes import cycling_palette, party_palette
from light_controller.engine.effects.party.show import (
    PARTY_BLACKOUTS,
    PARTY_COLORS,
    PARTY_EFFECT_CHOICES,
    PARTY_EFFECTS,
    PARTY_INTENSITIES,
    PARTY_STROBES,
    PARTY_STYLES,
    PARTY_WHITE_AMOUNTS,
)
from tests.light_controller.scenario import (
    COVERS,
    FRAME_US,
    LAYOUTS,
    ROOMS,
    START_US,
    Arrival,
    Scenario,
)
from tests.light_controller.shows import FRAMES, KEEP_EVERY, RECORDING, SEED, play, shows

# random inputs for the parts that are compared on their own
PARTS = 3000
MODULES = ("models", "party_modes", "party_show", "song_map", "analyzer")
SOURCE = "music_assistant/providers/sendspin_lights"
PACKAGE = "hue_plugin_original"
COLOR_NAMES = tuple(COVERS["two hues"])


@dataclass(frozen=True)
class Case:
    """One show in one scenario."""

    name: str
    effect: str
    scenario: Scenario
    settings: PartySettings = field(default_factory=PartySettings)
    seed: int = 7


@dataclass(frozen=True)
class Result:
    """How far the two shows are apart, in steps of 1/65535."""

    case: str
    frames: int
    largest: int
    differing: int
    first: str
    distinct: int


def extract(server: Path, ref: str, target: Path) -> None:
    """Write the plugin's renderer at a commit into a package of its own."""
    package = target / PACKAGE
    package.mkdir()
    (package / "__init__.py").touch()
    for name in MODULES:
        source = subprocess.run(
            ["git", "-C", str(server), "show", f"{ref}:{SOURCE}/{name}.py"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        (package / f"{name}.py").write_text(source)


class Original:
    """The plugin's renderer, fed the way its bridge does."""

    def __init__(self, case: Case) -> None:
        """Set up the renderer."""
        analyzer = importlib.import_module(f"{PACKAGE}.analyzer")
        show = importlib.import_module(f"{PACKAGE}.party_show")
        self._song_map = importlib.import_module(f"{PACKAGE}.song_map")
        settings = case.settings
        asked = settings.show
        self._analyzer = analyzer.AudioAnalyzer(
            [
                SimpleNamespace(channel_id=index, position=light.position)
                for index, light in enumerate(case.scenario.lights)
            ],
            color_mode=case.effect,
            palette_ceiling=settings.ceiling,
            light_range=settings.light_range,
            full_white=settings.full_white,
            vivid_colors=settings.vivid_colors,
            color_hop=settings.color_hop,
            show=show.ShowSettings(
                **{name: getattr(asked, name) for name in type(asked).__dataclass_fields__}
            ),
            seed=case.seed,
        )
        self._analyzer._party._rng = random.Random(case.seed)
        self._analyses = {track.start_us: track.analysis for track in case.scenario.tracks()}
        self._track: TrackEvent | None = None

    def deliver(self, arrival: Arrival, pending: list[BeatEvent]) -> None:
        """Hand the renderer what the source reports; beats are collected first."""
        event = arrival.event
        if event is None:
            self._analyzer.clear_beats()
            self._track = None
        elif event is BeatEvent:
            self._analyzer.clear_beat_schedule()
        elif isinstance(event, BeatEvent):
            pending.append(event)
        elif isinstance(event, SpectrumEvent):
            bins = [round(level * 65535) for level in event.bands]
            self._analyzer.apply_spectrum(bins, event.timestamp_us)
        elif isinstance(event, OnsetEvent):
            self._analyzer.apply_peak(round(event.strength * 255), event.timestamp_us)
        elif isinstance(event, PaletteEvent):
            self._analyzer.apply_color_palette(_raw(event.colors))
        elif isinstance(event, SongEvent):
            analysis = self._analyses[event.timestamp_us]
            song = self._song_map.build_song_map(analysis, analysis.genres)
            self._analyzer.set_song_map(song, event.timestamp_us)
        elif isinstance(event, TrackEvent):
            self._track = event

    def push(self, beats: list[BeatEvent]) -> None:
        """Hand over a beat schedule."""
        self._analyzer.push_beats(beats)

    def render(self, now_us: int) -> list[tuple[int, int, int]]:
        """Return the colors of all lights."""
        if self._track is not None:
            self._follow(self._track, now_us)
        return [(c.red, c.green, c.blue) for c in self._analyzer.render(now_us)]

    def _follow(self, track: TrackEvent, now_us: int) -> None:
        """Tell the renderer about the tracks."""
        self._analyzer.set_song(track.track_id, now_us)
        upcoming = track.upcoming
        if upcoming is None:
            self._analyzer.cancel_handoff()
            return
        self._analyzer.plan_handoff(upcoming.track_id, upcoming.start_us, upcoming.overlap_us)
        if upcoming.colors is not None:
            self._analyzer.set_next_palette(upcoming.track_id, _raw(upcoming.colors))


def _raw(colors: Any) -> dict[str, tuple[int, int, int] | None]:
    """Return cover colors as the color role reports them."""
    return {
        name: None
        if (color := colors.get(name)) is None
        else (round(color.red * 255), round(color.green * 255), round(color.blue * 255))
        for name in COLOR_NAMES
    }


def play_original(case: Case, package_dir: str) -> Iterator[list[tuple[int, int, int]]]:
    """Yield the frames of the plugin."""
    if package_dir not in sys.path:
        sys.path.insert(0, package_dir)
    original = Original(case)
    arrivals = case.scenario.arrivals()
    arrivals.reverse()
    for now_us in range(START_US, case.scenario.end_us(), FRAME_US):
        beats: list[BeatEvent] = []
        while arrivals and arrivals[-1].at_us <= now_us:
            arrival = arrivals.pop()
            if beats and not isinstance(arrival.event, BeatEvent):
                original.push(beats)
                beats = []
            original.deliver(arrival, beats)
        if beats:
            original.push(beats)
        yield original.render(now_us)


def compare(case: Case, package_dir: str) -> Result:
    """Play a case on both and compare all frames."""
    frames = largest = differing = 0
    first = ""
    seen = set()
    show = play((case.effect, case.scenario, case.settings), seed=case.seed)
    for expected, shown in zip(play_original(case, package_dir), show, strict=True):
        apart = max(
            abs(a - b)
            for left, right in zip(expected, shown, strict=True)
            for a, b in zip(left, right, strict=True)
        )
        seen.add(tuple(shown))
        largest = max(largest, apart)
        if apart > 1:
            differing += 1
            first = first or f"{frames * FRAME_US / 1e6:.2f}s {expected[0]} {shown[0]}"
        frames += 1
    return Result(case.name, frames, largest, differing, first, len(seen))


def record(package_dir: str) -> None:
    """Write frames of the plugin for the tests of this project."""
    recorded: dict[str, Any] = {}
    for name, (effect, scenario, settings) in shows().items():
        frames = play_original(Case(name, effect, scenario, settings, SEED), package_dir)
        recorded[name] = np.array(
            list(itertools.islice(frames, 0, FRAMES, KEEP_EVERY)), dtype=np.uint16
        )
    np.savez_compressed(RECORDING, **recorded)


def compare_palettes(package_dir: str) -> int:
    """Return how many random covers give another palette."""
    if package_dir not in sys.path:
        sys.path.insert(0, package_dir)
    rng = random.Random(1)
    originals = [
        (Original(Case("", effect, Scenario()))._analyzer, motion)
        for effect, motion in (("smooth", SMOOTH), ("flashing", FLASHING))
    ]
    differing = 0
    for _ in range(PARTS):
        cover = _random_cover(rng)
        vividness = [max(rgb) - min(rgb) for rgb in cover.values()]
        if len(set(vividness)) < len(vividness):
            # which of two equally vivid colors leads depends on rounding in the plugin
            continue
        colors = {name: Color(*(part / 255.0 for part in rgb)) for name, rgb in cover.items()}
        for analyzer, motion in originals:
            analyzer.apply_color_palette({name: cover.get(name) for name in COLOR_NAMES})
            peak = PartySettings().ceiling / motion.headroom
            same = _alike(analyzer._active_palette(), cycling_palette(colors, peak)) and _alike(
                analyzer._album_party_palette() or [], party_palette(colors, 0.85) or []
            )
            differing += not same
    return differing


def compare_song_maps(package_dir: str) -> int:
    """Return how many random analyses give another song map."""
    if package_dir not in sys.path:
        sys.path.insert(0, package_dir)
    original = importlib.import_module(f"{PACKAGE}.song_map")
    rng = random.Random(2)
    differing = 0
    for _ in range(PARTS):
        analysis = _random_analysis(rng)
        expected = original.build_song_map(analysis, analysis.genres)
        song = build_song_map(analysis)
        if expected is None or song is None:
            differing += expected is not song
        else:
            left, right = asdict(expected), asdict(song)
            # the plugin does not keep what the style was judged by
            del right["facts"]
            same_score = math.isclose(left.pop("score"), right.pop("score"), abs_tol=1e-9)
            differing += not same_score or left != right
    return differing


def _alike(expected: list[Any], palette: list[Any]) -> bool:
    """Return whether two palettes are the same but for rounding."""
    return len(expected) == len(palette) and all(
        math.dist(left, right) < 1e-9 for left, right in zip(expected, palette, strict=True)
    )


def _random_cover(rng: random.Random) -> dict[str, tuple[int, int, int]]:
    """Return a cover with colors that are often close to each other, dark or grey."""
    names = rng.sample(COLOR_NAMES, rng.randint(0, len(COLOR_NAMES)))
    base = [rng.randrange(256) for _ in range(3)]
    spread = rng.choice((10, 60, 255))
    dim = rng.choice((1.0, 1.0, 0.4, 0.06))
    return {
        name: (
            _near(rng, base[0], spread, dim),
            _near(rng, base[1], spread, dim),
            _near(rng, base[2], spread, dim),
        )
        for name in names
    }


def _near(rng: random.Random, value: int, spread: int, dim: float) -> int:
    """Return a value close to another one."""
    return int(max(0, min(255, value + rng.randint(-spread, spread))) * dim)


def _random_analysis(rng: random.Random) -> SongAnalysis:
    """Return an analysis of a song with parts of random levels."""
    bars = rng.randint(4, 120)
    bar_s = rng.uniform(1.3, 2.7)
    curves: dict[str, list[float]] = {"energy": [], "low": [], "mid": [], "vocals": []}
    while len(curves["energy"]) < bars * 8:
        length = 8 * rng.choice((2, 4, 8, 16))
        level, low, sings = rng.random(), rng.random(), rng.random() < 0.4
        for _ in range(length):
            curves["energy"].append(level * rng.uniform(0.85, 1.0))
            curves["low"].append(low * rng.uniform(0.85, 1.0))
            curves["mid"].append(rng.random())
            curves["vocals"].append(rng.uniform(0.4, 1.0) if sings else rng.uniform(0.0, 0.6))
    return SongAnalysis(
        duration=rng.choice((None, bars * bar_s, bars * bar_s)),
        downbeats=[bar * bar_s for bar in range(bars)],
        rms_energy=curves["energy"][: bars * 8],
        vocal_activity=rng.choice((None, curves["vocals"][: bars * 8])),
        band_rms_low=rng.choice((None, curves["low"][: bars * 8])),
        band_rms_mid=rng.choice((None, curves["mid"][: bars * 8])),
        loudness_integrated=rng.choice((None, rng.uniform(-20.0, -5.0))),
        bpm=rng.choice((None, rng.uniform(60.0, 180.0))),
        energy_level=rng.choice((None, rng.uniform(1.0, 10.0))),
        danceability=rng.choice((None, rng.random())),
        genres=frozenset(rng.sample(("Techno", "Pop", "Ambient", "House", "Metal", "Jazz"), 2)),
    )


def cases() -> Iterator[Case]:
    """Yield the shows to compare."""
    base = Scenario()
    for effect in HUE_SHOWS:
        yield Case(f"{effect}", effect, base)
        yield Case(f"{effect}, no beats", effect, replace(base, seed=2, has_beats=False))
        yield Case(f"{effect}, unknown tracks", effect, replace(base, seed=3, knows_tracks=False))
        for room, lights in ROOMS.items():
            yield Case(f"{effect}, {room}", effect, replace(base, seed=4, lights=lights))
        covers = ("grey", "one hue", "none")
        yield Case(f"{effect}, odd covers", effect, replace(base, seed=5, covers=covers))
    awesome = PartySettings(show=ShowSettings(awesome=True))
    for style, mapped in itertools.product(PARTY_STYLES, (True, False)):
        show = replace(awesome.show, style=style)
        settings = replace(awesome, show=show)
        scenario = replace(base, seed=11, mapped=mapped)
        yield Case(f"awesome {style}, map {mapped}", "party_auto", scenario, settings)
    rng = random.Random(2026)
    for number in range(120):
        yield _random_case(rng, number)


def _random_case(rng: random.Random, number: int) -> Case:
    """Return Party Auto with random settings in a random scenario."""
    show = ShowSettings(
        style=rng.choice(PARTY_STYLES),
        intensity=rng.choice(PARTY_INTENSITIES),
        white_amount=rng.choice(PARTY_WHITE_AMOUNTS),
        strobes=rng.choice(PARTY_STROBES),
        blackouts=rng.choice(PARTY_BLACKOUTS),
        colors=rng.choice(PARTY_COLORS),
        effects={effect: rng.choice(PARTY_EFFECT_CHOICES) for effect in PARTY_EFFECTS},
        handoff=rng.random() < 0.8,
        awesome=rng.random() < 0.25,
        flash_limit=rng.random() < 0.7,
    )
    settings = PartySettings(
        light_range=rng.choice(("moody", "balanced", "bright")),
        full_white=rng.random() < 0.5,
        vivid_colors=rng.random() < 0.3,
        color_hop=rng.random() < 0.5,
        show=show,
        ceiling=rng.choice((0.85, 1.0)),
    )
    scenario = Scenario(
        seed=100 + number,
        mapped=rng.random() < 0.7,
        has_beats=rng.random() < 0.9,
        overlap_s=rng.choice((0.0, 4.0, 8.0, 12.0, 15.0)),
        seek=rng.random() < 0.5,
        knows_tracks=rng.random() < 0.8,
        queue_lag_s=rng.choice((0.0, 3.0, 17.0)),
        layouts=rng.choice((None, *range(len(LAYOUTS)))),
        covers=tuple(rng.choices(tuple(COVERS), k=3)),
        lights=ROOMS[rng.choice(tuple(ROOMS))],
    )
    return Case(f"random {number}", "party_auto", scenario, settings, seed=number)


def main() -> int:
    """Run the comparison and report it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path, help="clone of the server fork")
    parser.add_argument("--ref", default="fork/stable", help="commit with the Hue plugin")
    parser.add_argument("--only", default="", help="only cases whose name contains this")
    parser.add_argument("--record", action="store_true", help="record frames for the tests")
    options = parser.parse_args()
    chosen = [case for case in cases() if options.only in case.name]
    with tempfile.TemporaryDirectory() as directory:
        extract(options.server, options.ref, Path(directory))
        if options.record:
            record(directory)
            return 0
        with ProcessPoolExecutor(max_workers=6) as pool:
            palettes = pool.submit(compare_palettes, directory)
            songs = pool.submit(compare_song_maps, directory)
            results = list(pool.map(partial(compare, package_dir=directory), chosen))
    failed = [result for result in results if result.differing]
    for result in failed:
        print(
            f"DIFFERS {result.case}: {result.differing}/{result.frames} frames, "
            f"by up to {result.largest}; first at {result.first}"
        )
    dull = [result.case for result in results if result.distinct < result.frames / 20]
    print(f"cases that hardly move: {dull or 'none'}")
    print(
        f"{len(results) - len(failed)} of {len(results)} cases match, "
        f"{sum(result.frames for result in results)} frames, "
        f"largest difference {max(result.largest for result in results)}/65535"
    )
    parts = {"palettes": palettes.result(), "song maps": songs.result()}
    print(f"of {PARTS} random inputs, differing: {parts}")
    return 1 if failed or any(parts.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
