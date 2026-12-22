"""The private catalog, read with the code of the servers that use it."""

from __future__ import annotations

import copy
import io
import json
import logging
import runpy
import subprocess
import tarfile
from pathlib import Path
from typing import Any

import pytest

from music_assistant.controllers.community_catalog import index as server_index
from music_assistant.controllers.community_catalog.installer import _unpack
from music_assistant.controllers.community_catalog.installer import content_hash as server_hash
from music_assistant.controllers.community_catalog.listing import available_provider
from music_assistant.controllers.community_catalog.store import parse_index

ROOT = Path(__file__).parent.parent
CATALOG = runpy.run_path(str(ROOT / "scripts" / "catalog.py"))
CONFIG = json.loads((ROOT / "catalog.json").read_text())
PLUGINS = sorted(CONFIG["plugins"])
CatalogError = CATALOG["CatalogError"]
Release = CATALOG["Release"]
build = CATALOG["build"]


def archive(folder: Path, name: str, *extra: tarfile.TarInfo) -> bytes:
    """Return a plugin folder as GitHub archives it."""
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w:gz") as tar:
        tar.add(folder, f"repo-abc/{name}")
        for member in extra:
            tar.addfile(member)
    return result.getvalue()


class FakeSource:
    """Releases that hold the plugins as they are now."""

    def __init__(self, *tags: str) -> None:
        self.found = [
            Release(tag, f"{number:040x}", "2026-12-22T10:00:00Z", f"Notes of {tag}\r\n")
            for number, tag in enumerate(tags, 1)
        ]
        self.main = True

    def releases(self) -> list[Any]:
        return self.found

    def on_main(self, commit: str) -> bool:
        return self.main

    def archive(self, commit: str) -> bytes:
        return archive(ROOT / "providers", "providers")


def official(channel: str) -> dict[str, Any]:
    """Return an official index with an entry of every status."""

    def entry(domain: str, status: str, **values: Any) -> dict[str, Any]:
        release = {
            "commit": "a" * 40,
            "content_hash": "b" * 64,
            "folder": domain,
            "released": "2026-12-01T00:00:00Z",
            "requirements": [],
            "tag": "v1.0.0",
        }
        manifest = {"type": "music", "domain": domain, "name": domain, "description": "x"}
        return {
            "added": "2026-12-01T00:00:00Z",
            "blocked_versions": {},
            "icon_svg": None,
            "latest": "1.0.0",
            "maintainers": ["someone"],
            "manifest": {**manifest, "codeowners": [], "requirements": []},
            "notes": None,
            "reason": None,
            "reason_url": None,
            "repository": "someone/some-repo",
            "status": status,
            "versions": {"1.0.0": release},
            # a field that a later version of the registry may add
            "something_new": [domain],
            **values,
        }

    return {
        "schema": 1,
        "channel": channel,
        "generated": "2026-12-22T00:00:00Z",
        "providers": {
            "fine": entry("fine", "listed"),
            "gone": entry("gone", "withdrawn", reason="No longer kept"),
            "bad": entry("bad", "blocked", reason="Sends the library elsewhere"),
            "partly": entry("partly", "listed", blocked_versions={"0.9.0": "Broken"}),
        },
    }


@pytest.fixture
def originals() -> dict[str, Any]:
    return {channel: official(channel) for channel in CONFIG["channels"]}


@pytest.fixture
def unpublished() -> dict[str, Any]:
    return dict.fromkeys(CONFIG["channels"])


def first_tags() -> list[str]:
    return [f"{domain}-v0.4.0" for domain in PLUGINS]


def test_a_server_reads_every_index(originals: dict[str, Any], unpublished: dict[str, Any]) -> None:
    before = copy.deepcopy(originals)
    result = build(CONFIG, originals, unpublished, FakeSource(*first_tags(), "v0.4.0"))
    assert originals == before
    for channel, content in result.items():
        for domain, entry in before[channel]["providers"].items():
            assert content["providers"][domain] == entry
        index = parse_index(content, channel)
        assert index.providers["bad"].status == "blocked"
        for domain in PLUGINS:
            shown = available_provider(domain, index.providers[domain], logging.getLogger())
            assert shown is not None
            assert shown.latest_version == "0.4.0"
            assert shown.icon
            assert shown.release_url
            assert index.providers[domain].notes == f"Notes of {domain}-v0.4.0"


@pytest.mark.parametrize("domain", PLUGINS)
def test_the_content_hash_is_the_one_of_the_server(domain: str, tmp_path: Path) -> None:
    folder = f"providers/{domain}"
    packed = tmp_path / "plugin.tar.gz"
    packed.write_bytes(archive(ROOT / "providers", "providers"))
    _unpack(packed, folder, tmp_path / "plugin")
    files = CATALOG["plugin_files"](packed.read_bytes(), folder)
    assert CATALOG["content_hash"](files) == server_hash(tmp_path / "plugin")


def test_an_unchanged_catalog_stays_the_same(
    originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    first = copy.deepcopy(build(CONFIG, originals, unpublished, FakeSource(*first_tags())))
    for index in first.values():
        index["generated"] = "2026-12-22T01:00:00Z"
    for index in originals.values():
        index["generated"] = "2026-12-22T02:00:00Z"
    assert build(CONFIG, originals, first, FakeSource(*first_tags())) == first
    originals["nightly"]["providers"]["fine"]["status"] = "blocked"
    second = build(CONFIG, originals, first, FakeSource(*first_tags()))
    assert second["nightly"]["providers"]["fine"]["status"] == "blocked"
    assert second["nightly"]["generated"] > first["nightly"]["generated"]
    assert second["2.11"] == first["2.11"]


def test_versions_are_ordered_by_number_and_limited(
    originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    tags = [f"house_party-v0.{minor}.0" for minor in range(5, 12)]
    result = build(CONFIG, originals, unpublished, FakeSource(*tags, "house_party-vnext"))
    entry = result["nightly"]["providers"]["house_party"]
    assert entry["latest"] == "0.11.0"
    assert list(entry["versions"]) == ["0.11.0", "0.10.0", "0.9.0", "0.8.0", "0.7.0"]
    # a plugin without a release is left out
    assert "light_controller" not in result["nightly"]["providers"]


def test_a_blocked_version_is_not_offered(
    originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    config = copy.deepcopy(CONFIG)
    config["plugins"]["house_party"]["blocked_versions"] = {"0.5.0": "Crashes"}
    source = FakeSource("house_party-v0.4.0", "house_party-v0.5.0")
    index = parse_index(build(config, originals, unpublished, source)["nightly"], "nightly")
    assert index.providers["house_party"].offered_version == "0.4.0"


def test_a_domain_clash_stops_it(originals: dict[str, Any], unpublished: dict[str, Any]) -> None:
    entries = originals["2.11"]["providers"]
    entries["house_party"] = {
        **entries["gone"],
        "manifest": {**entries["gone"]["manifest"], "domain": "house_party"},
    }
    with pytest.raises(CatalogError, match="has house_party too"):
        build(CONFIG, originals, unpublished, FakeSource(*first_tags()))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"schema": 2}, "unknown schema"),
        ({"channel": "beta"}, "says it is for 'beta'"),
        ({"providers": {}}, "no providers"),
        ({"generated": None}, "no valid date"),
    ],
)
def test_an_unknown_official_index_stops_it(
    change: dict[str, Any], message: str, originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    originals["2.11"].update(change)
    with pytest.raises(CatalogError, match=message):
        build(CONFIG, originals, unpublished, FakeSource(*first_tags()))


def test_an_unknown_status_stops_it(originals: dict[str, Any], unpublished: dict[str, Any]) -> None:
    originals["2.11"]["providers"]["fine"]["status"] = "paused"
    with pytest.raises(CatalogError, match="unknown status"):
        build(CONFIG, originals, unpublished, FakeSource(*first_tags()))


def test_a_published_version_never_changes(
    originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    published = build(CONFIG, originals, unpublished, FakeSource(*first_tags()))
    moved = FakeSource("other", *first_tags())
    with pytest.raises(CatalogError, match="changed after it was published"):
        build(CONFIG, originals, published, moved)
    with pytest.raises(CatalogError, match=r"release of 0\.4\.0 is gone"):
        build(CONFIG, originals, published, FakeSource(*first_tags()[1:]))


def test_a_release_outside_main_stops_it(
    originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    source = FakeSource(*first_tags())
    source.main = False
    with pytest.raises(CatalogError, match="not on the main branch"):
        build(CONFIG, originals, unpublished, source)


def test_an_archive_a_server_refuses_stops_it() -> None:
    folder = ROOT / "providers" / "elevenlabs_tts"
    link = tarfile.TarInfo("repo-abc/providers/elevenlabs_tts/link")
    link.type = tarfile.SYMTYPE
    outside = tarfile.TarInfo("repo-abc/../outside")
    for member in (link, outside):
        with pytest.raises(CatalogError):
            CATALOG["plugin_files"](
                archive(folder, "providers/elevenlabs_tts", member), "providers/elevenlabs_tts"
            )


def test_nothing_is_written_when_the_official_catalog_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main = CATALOG["main"]

    def refuse(*_args: Any) -> bytes:
        raise TimeoutError

    monkeypatch.setitem(main.__globals__, "_fetch", refuse)
    monkeypatch.setattr("sys.argv", ["catalog.py", str(tmp_path / "site")])
    with pytest.raises(SystemExit, match="Nothing is published"):
        main()
    assert not (tmp_path / "site").exists()


def test_a_local_clone_can_be_rehearsed(
    tmp_path: Path, originals: dict[str, Any], unpublished: dict[str, Any]
) -> None:
    def git(*args: str) -> None:
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        subprocess.run(["git", "-C", str(tmp_path), *identity, *args], check=True)

    folder = tmp_path / "providers" / "house_party"
    folder.mkdir(parents=True)
    manifest = (ROOT / "providers" / "house_party" / "manifest.json").read_bytes()
    (folder / "manifest.json").write_bytes(manifest)
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "--no-verify", "-m", "First")
    git("tag", "-a", "house_party-v1.0.0", "-m", "The first one")
    source = CATALOG["LocalClone"](tmp_path)
    entry = build(CONFIG, originals, unpublished, source)["nightly"]["providers"]["house_party"]
    assert entry["notes"] == "The first one"
    assert entry["versions"]["1.0.0"]["content_hash"] == server_hash(folder)


def test_the_catalog_has_the_channels_of_the_supported_servers() -> None:
    assert {server_index.catalog_channel(version) for version in ("2.11.1", "2.12.0.dev1")} <= set(
        CONFIG["channels"]
    )


def test_every_plugin_is_in_the_catalog() -> None:
    assert sorted(path.parent.name for path in ROOT.glob("providers/*/manifest.json")) == PLUGINS
