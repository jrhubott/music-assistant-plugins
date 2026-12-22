"""
Build the private catalog: the official community catalog with the plugins of this repository.

    python scripts/catalog.py site                   # from the GitHub releases, as the workflow does
    python scripts/catalog.py site --local <clone>   # from the tags of a local clone, to rehearse

Every official entry is passed on as it is. The plugins come from the releases tagged
<domain>-vX.Y.Z. Nothing is written unless the index of every channel is complete and valid, so a
failed run leaves the published ones in place. Standard library only: this decides which code
servers run, so nothing else is trusted to make it.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "catalog.json"
# the only index format the servers read
SCHEMA = 1
STATUSES = {"listed", "withdrawn", "blocked"}
# the same limits as the official catalog
LISTED_VERSIONS = 5
MAX_INDEX_SIZE = 4 * 1024 * 1024
MAX_PLUGIN_SIZE = 100 * 1024 * 1024
MAX_NOTES = 10_000

_CHANNEL = re.compile(r"nightly|beta|[0-9]+\.[0-9]+")
_DOMAIN = re.compile(r"[a-z][a-z0-9_]*")
_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_CONTENT_HASH = re.compile(r"[0-9a-f]{64}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
# what the server accepts: a package name with version specifiers, never an address or an option
_REQUIREMENT = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._, -]+\])?"
    r"( *(==|>=|<=|~=|!=|<|>) *[A-Za-z0-9.*+!_-]+"
    r"( *, *(==|>=|<=|~=|!=|<|>) *[A-Za-z0-9.*+!_-]+)*)?"
)

type Json = dict[str, Any]


class CatalogError(Exception):
    """The catalog cannot be built, so nothing may be published."""


@dataclass(frozen=True, slots=True)
class Release:
    """A published version of a plugin."""

    tag: str
    commit: str
    released: str
    notes: str | None = None


class Source(Protocol):
    """Where the releases of this repository come from."""

    def releases(self) -> list[Release]:
        """Return every release, without drafts and pre-releases."""

    def on_main(self, commit: str) -> bool:
        """Return whether the main branch holds a commit."""

    def archive(self, commit: str) -> bytes:
        """Return the archive of a commit, laid out as the one servers download."""


class GitHub:
    """The releases on GitHub."""

    def __init__(self, repository: str, token: str | None) -> None:
        """Read a repository, signed in when there is a token."""
        self._repository = repository
        self._headers = {"Accept": "application/vnd.github+json"}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"

    def releases(self) -> list[Release]:
        """Return every release, without drafts and pre-releases."""
        found: list[Release] = []
        page = 1
        while items := self._api(f"releases?per_page=100&page={page}"):
            found += [
                Release(
                    tag=item["tag_name"],
                    commit=self._commit(item["tag_name"]),
                    released=item["published_at"],
                    notes=item["body"],
                )
                for item in items
                if not item["draft"] and not item["prerelease"]
            ]
            page += 1
        return found

    def on_main(self, commit: str) -> bool:
        """Return whether the main branch holds a commit."""
        return self._api(f"compare/{commit}...main?per_page=1")["status"] in {"ahead", "identical"}

    def archive(self, commit: str) -> bytes:
        """Return the archive of a commit, from where servers download it."""
        return _fetch(f"https://codeload.github.com/{self._repository}/tar.gz/{commit}")

    def _commit(self, tag: str) -> str:
        """Return the commit of a tag."""
        # the full name: a branch could have the same short one
        name = urllib.parse.quote(f"refs/tags/{tag}")
        return str(self._api(f"commits/{name}")["sha"])

    def _api(self, path: str) -> Any:
        """Return what the GitHub API answers about the repository."""
        url = f"https://api.github.com/repos/{self._repository}/{path}"
        return json.loads(_fetch(url, self._headers))


class LocalClone:
    """The tags of a local clone, to rehearse a release before it is one."""

    def __init__(self, folder: Path) -> None:
        """Read a clone."""
        self._folder = folder

    def releases(self) -> list[Release]:
        """Return a release for every tag, with the text of the tag as its notes."""
        date = "%(creatordate:format-local:%Y-%m-%dT%H:%M:%SZ)"
        tags = self._git("tag", "--list", f"--format=%(refname:short) {date}").decode().splitlines()
        return [
            Release(
                tag=tag,
                commit=self._git("rev-parse", f"refs/tags/{tag}^{{commit}}").decode().strip(),
                released=released,
                notes=self._git("tag", "--list", "--format=%(contents)", tag).decode(),
            )
            for tag, released in (line.split(" ", 1) for line in tags)
        ]

    def on_main(self, commit: str) -> bool:
        """Accept any commit: this is only for trying things out."""
        return True

    def archive(self, commit: str) -> bytes:
        """Return the archive of a commit."""
        return self._git("archive", "--format=tar.gz", f"--prefix=clone-{commit}/", commit)

    def _git(self, *args: str) -> bytes:
        """Return the output of a git command."""
        command = ["git", "-C", str(self._folder), *args]
        environment = {**os.environ, "TZ": "UTC"}
        return subprocess.run(command, check=True, capture_output=True, env=environment).stdout


def build(
    config: Json, official: dict[str, Json], published: dict[str, Json | None], source: Source
) -> dict[str, Json]:
    """
    Return the index of every channel.

    :param config: The content of catalog.json.
    :param official: The official index of every channel.
    :param published: The index of every channel as published now, None before the first one.
    :param source: Where the releases of the plugins come from.
    :raises CatalogError: An index would be wrong or incomplete.
    """
    for channel, index in official.items():
        check_index(index, channel, "official")
        if clash := sorted(config["plugins"].keys() & index["providers"].keys()):
            raise CatalogError(
                f"the official catalog has {', '.join(clash)} too ({channel}): "
                "take it off catalog.json, or rename the plugin"
            )
    plugins = _plugins(config, published, source)
    result: dict[str, Json] = {}
    for channel, index in official.items():
        merged = {**index, "providers": {**index["providers"], **plugins}}
        merged["generated"] = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"
        # the same content keeps its date, so that nothing is published for it
        old = published[channel]
        if old is not None and {**merged, "generated": None} == {**old, "generated": None}:
            merged["generated"] = old["generated"]
        check_index(merged, channel, "new")
        result[channel] = merged
    return result


def check_index(index: Any, channel: str, name: str) -> None:
    """
    Refuse an index that a server would not read, or not as it is meant.

    :param index: The parsed index.
    :param channel: The channel it has to be for.
    :param name: What to call the index in an error.
    :raises CatalogError: The index is not valid.
    """
    where = f"the {name} index of {channel}"
    if not isinstance(index, dict) or index.get("schema") != SCHEMA:
        raise CatalogError(f"{where} has an unknown schema; this script knows {SCHEMA}")
    if index.get("channel") != channel or not _matches(_CHANNEL, channel):
        raise CatalogError(f"{where} says it is for {index.get('channel')!r}")
    if not _matches(_DATE, index.get("generated")):
        raise CatalogError(f"{where} has no valid date")
    providers = index.get("providers")
    if not isinstance(providers, dict) or not providers:
        raise CatalogError(f"{where} has no providers")
    for domain, entry in providers.items():
        if problem := _entry_problem(domain, entry):
            raise CatalogError(f"{where}: {domain}: {problem}")


def _entry_problem(domain: str, entry: Any) -> str | None:
    """Return what is wrong with an entry of an index, None when nothing is."""
    problem = None
    if not _matches(_DOMAIN, domain) or not isinstance(entry, dict):
        problem = "is not an entry"
    elif entry.get("status") not in STATUSES:
        # one unknown status makes a server refuse the entire index
        problem = f"has an unknown status {entry.get('status')!r}"
    elif not all(isinstance(entry.get(key), str) for key in ("repository", "added")):
        problem = "has no repository or date"
    elif not isinstance(entry.get("manifest"), dict) or entry["manifest"].get("domain") != domain:
        problem = "has no manifest of its own"
    elif not isinstance(versions := entry.get("versions"), dict):
        problem = "has no versions"
    elif not isinstance(blocked := entry.get("blocked_versions"), dict) or not all(
        isinstance(reason, str) for reason in blocked.values()
    ):
        problem = "has no valid blocked versions"
    elif (latest := entry.get("latest")) is not None and latest not in versions:
        problem = f"does not list its latest version {latest!r}"
    else:
        wrong = [version for version, value in versions.items() if not _is_version(value)]
        problem = f"has invalid versions: {', '.join(wrong)}" if wrong else None
    return problem


def _is_version(value: Any) -> bool:
    """Return whether a value describes a version that a server can install."""
    return (
        isinstance(value, dict)
        and _matches(_COMMIT, value.get("commit"))
        and _matches(_CONTENT_HASH, value.get("content_hash"))
        and all(isinstance(value.get(key), str) for key in ("folder", "released"))
        and isinstance(value.get("requirements"), list)
        and all(isinstance(requirement, str) for requirement in value["requirements"])
    )


def _matches(pattern: re.Pattern[str], value: Any) -> bool:
    """Return whether a value is a text of a pattern."""
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _plugins(config: Json, published: dict[str, Json | None], source: Source) -> dict[str, Json]:
    """Return the entries of the plugins that have a release."""
    releases = source.releases()
    entries: dict[str, Json] = {}
    for domain in sorted(config["plugins"]):
        prefix = f"{domain}-v"
        versions = {
            version: release
            for release in releases
            if release.tag.startswith(prefix)
            and _VERSION.fullmatch(version := release.tag.removeprefix(prefix))
        }
        before = _published_versions(published, domain)
        # a server stops or switches a plugin whose version is gone
        if missing := sorted(before.keys() - versions.keys()):
            raise CatalogError(
                f"{domain}: the release of {', '.join(missing)} is gone; restore it, and list it "
                "in blocked_versions of catalog.json to take it back"
            )
        if not versions:
            print(f"warning: {domain} has no release yet, so it is left out")
            continue
        entries[domain] = _entry(config, domain, versions, before, source)
    return entries


def _published_versions(published: dict[str, Json | None], domain: str) -> Json:
    """Return the versions of a plugin that servers may have installed."""
    versions: Json = {}
    for index in published.values():
        if index is not None and (entry := index["providers"].get(domain)):
            versions |= entry["versions"]
    return versions


def _entry(
    config: Json,
    domain: str,
    releases: dict[str, Release],
    before: Json,
    source: Source,
) -> Json:
    """Return the entry of a plugin with its newest versions."""
    settings = config["plugins"][domain]
    folder = f"providers/{domain}"
    newest = sorted(releases, key=_version_key, reverse=True)[:LISTED_VERSIONS]
    blocked: dict[str, str] = settings.get("blocked_versions", {})
    contents: dict[str, dict[str, bytes]] = {}
    manifests: dict[str, Json] = {}
    versions: Json = {}
    for version in newest:
        release = releases[version]
        if not source.on_main(release.commit):
            raise CatalogError(f"{release.tag} is not on the main branch")
        contents[version] = plugin_files(source.archive(release.commit), folder)
        manifests[version] = _manifest(contents[version], domain, release.tag)
        versions[version] = {
            "commit": release.commit,
            "content_hash": content_hash(contents[version]),
            "folder": folder,
            "released": release.released,
            "requirements": manifests[version]["requirements"],
            "tag": release.tag,
        }
        old = before.get(version)
        if old is not None and any(
            old[key] != versions[version][key] for key in ("commit", "content_hash")
        ):
            raise CatalogError(
                f"{release.tag} was changed after it was published; restore it and make a new version"
            )
    offered = [version for version in newest if version not in blocked]
    shown = offered[0] if offered else newest[0]
    icon = contents[shown].get("icon.svg")
    return {
        "added": settings["added"],
        "blocked_versions": blocked,
        "icon_svg": icon.decode() if icon else None,
        "latest": offered[0] if offered else None,
        "maintainers": config["maintainers"],
        "manifest": manifests[shown],
        "notes": _notes(releases[shown].notes) if offered else None,
        "reason": settings.get("reason"),
        "reason_url": settings.get("reason_url"),
        "repository": config["repository"],
        "status": settings.get("status", "listed"),
        "versions": versions,
    }


def _version_key(version: str) -> tuple[int, ...]:
    """Return what orders versions by their numbers."""
    return tuple(int(part) for part in version.split("."))


def _notes(body: str | None) -> str | None:
    """Return the text of a release as the Marketplace shows it, None when it is empty."""
    return (body or "").replace("\r\n", "\n").strip()[:MAX_NOTES] or None


def _manifest(files: dict[str, bytes], domain: str, tag: str) -> Json:
    """Return the manifest of a plugin, when a server would accept it."""
    try:
        manifest = json.loads(files["manifest.json"])
        problem = manifest["domain"] != domain or not all(
            _matches(_REQUIREMENT, requirement) for requirement in manifest["requirements"]
        )
    except (KeyError, TypeError, ValueError) as err:
        raise CatalogError(f"{tag} has no valid manifest.json: {err!r}") from err
    if problem:
        raise CatalogError(f"{tag} has a manifest.json of another plugin or a wrong requirement")
    return dict(manifest)


def plugin_files(archive: bytes, folder: str) -> dict[str, bytes]:
    """
    Return the files of a plugin in an archive that a server would install, by path.

    :param archive: The archive of a commit, with the repository in one top-level folder.
    :param folder: The folder of the plugin in the repository.
    :raises CatalogError: A server would refuse the archive.
    """
    prefix = PurePosixPath(folder).parts
    files: dict[str, bytes] = {}
    size = 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise CatalogError(f"{member.name} lies outside the repository")
            relative = path.parts[len(prefix) + 1 :]
            if path.parts[1 : len(prefix) + 1] != prefix or member.isdir():
                continue
            if "__pycache__" in relative or path.suffix == ".pyc":
                continue
            name = "/".join(relative)
            content = tar.extractfile(member) if member.isfile() else None
            if content is None or not name or name in files:
                raise CatalogError(f"{member.name} is not a single regular file")
            size += member.size
            if size > MAX_PLUGIN_SIZE:
                raise CatalogError(f"{folder} is larger than {MAX_PLUGIN_SIZE} bytes")
            files[name] = content.read()
    if not files:
        raise CatalogError(f"the repository has no folder {folder}")
    return files


def content_hash(files: dict[str, bytes]) -> str:
    """
    Return the content hash of a plugin, by the definition of the server and the official catalog.

    :param files: The content of every file, by path.
    """
    lines = {
        path.encode(): f"{hashlib.sha256(content).hexdigest()}  {path}\n".encode()
        for path, content in files.items()
    }
    return hashlib.sha256(b"".join(lines[path] for path in sorted(lines))).hexdigest()


def write(indexes: dict[str, Json], site: Path) -> None:
    """
    Write the index files.

    :param indexes: The index of every channel.
    :param site: The folder that is published.
    :raises CatalogError: An index is larger than a server downloads in time.
    """
    contents = {
        channel: (json.dumps(index, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
        for channel, index in indexes.items()
    }
    for channel, content in contents.items():
        if len(content) > MAX_INDEX_SIZE:
            raise CatalogError(f"the index of {channel} is larger than {MAX_INDEX_SIZE} bytes")
    (site / "v1").mkdir(parents=True, exist_ok=True)
    for channel, content in contents.items():
        (site / "v1" / f"{channel}.json").write_bytes(content)


def _fetch(url: str, headers: dict[str, str] | None = None) -> bytes:
    """Return what an https address answers."""
    request = urllib.request.Request(url, headers=headers or {})  # noqa: S310
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        if not response.url.startswith("https://"):
            raise CatalogError(f"{url} is not served over https")
        return bytes(response.read())


def _fetch_index(address: str, channel: str, *, optional: bool = False) -> Json | None:
    """Return the index of a channel, or None when it is optional and there is none."""
    url = address.format(channel=channel)
    try:
        index = json.loads(_fetch(url))
    except urllib.error.HTTPError as err:
        if optional and err.code == 404:
            return None
        raise CatalogError(f"could not fetch {url}: {err}") from err
    except (OSError, ValueError) as err:
        raise CatalogError(f"could not fetch {url}: {err}") from err
    check_index(index, channel, "published" if optional else "official")
    return dict(index)


def main() -> None:
    """Build the catalog and tell the workflow whether it has to be published."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("site", type=Path, help="the folder to write to")
    parser.add_argument("--local", type=Path, metavar="CLONE", help="rehearse with a clone's tags")
    args = parser.parse_args()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    channels: list[str] = config["channels"]
    source: Source
    try:
        official = {
            channel: _fetch_index(config["official"], channel) or {} for channel in channels
        }
        published: dict[str, Json | None]
        if args.local:
            source = LocalClone(args.local)
            published = dict.fromkeys(channels)
        else:
            source = GitHub(config["repository"], os.environ.get("GITHUB_TOKEN"))
            published = {
                channel: _fetch_index(config["published"], channel, optional=True)
                for channel in channels
            }
        indexes = build(config, official, published, source)
        write(indexes, args.site)
    except (CatalogError, OSError, subprocess.CalledProcessError, tarfile.TarError) as err:
        sys.exit(f"Nothing is published: {err}")
    changed = [channel for channel in channels if indexes[channel] != published[channel]]
    for channel, index in indexes.items():
        own = {
            domain: index["providers"][domain]["latest"]
            for domain in config["plugins"]
            if domain in index["providers"]
        }
        print(
            f"{channel}: {len(index['providers']) - len(own)} official entries, own: {own or 'none'}"
            f"{'' if channel in changed else ' (unchanged)'}"
        )
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as file:
            file.write(f"changed={'true' if changed else 'false'}\n")


if __name__ == "__main__":
    main()
