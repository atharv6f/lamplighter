"""Reads the skill a link leads to: a folder on GitHub, or a file on any public site.

A site's name is looked up once, every address it gives must be public, and
the connection goes to the first of them, so a name cannot pass the check
with one address and be used with another. Each redirect is checked anew.
"""

import asyncio
import hashlib
import json
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote, unquote

import httpx

from lamplighter.adapters.public_address import is_public
from lamplighter.adapters.skill_folder import (
    MOST_FILES,
    MOST_TEXT_BYTES,
    TOO_LARGE,
    is_below,
    may_be_text,
    not_a_skill,
    path_in,
    skill_in_file,
    skill_root,
    source_file,
)
from lamplighter.ports import Failure, FailureKind, SkillFolder, SourceFile
from lamplighter.ports.repo_names import is_github_name

type Resolve = Callable[[str, int], Awaitable[tuple[str, ...]]]

MOST_FILE_BYTES = 5_242_880
_SOURCE = "skill_links"
_SECONDS = 30.0
_MOST_REDIRECTS = 5
_MOST_LINK_CHARS = 2_048
# GitHub cuts the list of a repository's files at 7 MB.
_MOST_TREE_BYTES = 8_388_608
_HTTPS = 443
_OK, _FORBIDDEN, _TOO_MANY = 200, 403, 429
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_GITHUB = frozenset({"github.com", "www.github.com"})
_API = "https://api.github.com/repos/{repo}/git/trees/{ref}?recursive=1"
_RAW = "https://raw.githubusercontent.com/{repo}/{ref}/{path}"
_PLAIN_FILES = ("100644", "100755")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")

NOT_A_LINK = "That isn't a link to a web page."
ONLY_HTTPS = "Only a link that starts with https can be used."
NOT_PUBLIC = "That link leads to a place that isn't on the public web."
NOTHING_THERE = "There's nothing at that link that everyone can read."
NOT_REACHED = "{host} couldn't be reached."
SLOWER = "GitHub is taking no more requests from this Mac for now. Try again later."
MOVED = "The skill changed while it was read. Try again."


@dataclass(frozen=True, slots=True)
class _OnGitHub:
    # `ref` is a branch, a tag or a commit, and HEAD for the default branch.
    repo: str
    ref: str
    path: str


@dataclass(frozen=True, slots=True)
class _Answer:
    status: int
    headers: httpx.Headers
    body: bytes


class SkillLinks:
    """Reads a skill over https with no sign-in. Satisfies SkillSource.

    `resolve` gives a name's IPv4 addresses or raises `socket.gaierror`.
    `transport` makes a new transport for each request, so no connection
    checked for one name is used for another.
    """

    def __init__(
        self, resolve: Resolve, transport: Callable[[], httpx.AsyncBaseTransport]
    ) -> None:
        """Reach the web through `resolve` and `transport`."""
        self._resolve = resolve
        self._transport = transport

    async def read(self, link: str) -> SkillFolder | Failure:
        """Read the skill at the link, within one deadline for all of it."""
        url = _parsed(link.strip())
        if isinstance(url, Failure):
            return url
        place = _on_github(url)
        try:
            async with asyncio.timeout(_SECONDS):
                if place is None:
                    return await self._from_site(url)
                if isinstance(place, Failure):
                    return place
                return await self._from_github(place)
        except TimeoutError:
            return _failed("unavailable", NOT_REACHED.format(host=url.host))

    async def _from_site(self, url: httpx.URL) -> SkillFolder | Failure:
        for _ in range(_MOST_REDIRECTS + 1):
            answer = await self._get(url, MOST_FILE_BYTES)
            if isinstance(answer, Failure):
                return answer
            location = answer.headers.get("location")
            if answer.status not in _REDIRECTS or not location:
                if answer.status != _OK:
                    return not_a_skill(NOTHING_THERE)
                came_from = f"{url.host}{unquote(url.path)}"
                return await asyncio.to_thread(skill_in_file, came_from, answer.body)
            try:
                moved = str(url.join(location))
            except httpx.InvalidURL:
                return not_a_skill(NOTHING_THERE)
            followed = _parsed(moved)
            if isinstance(followed, Failure):
                return followed
            url = followed
        return not_a_skill(NOTHING_THERE)

    async def _from_github(self, place: _OnGitHub) -> SkillFolder | Failure:
        listed = await self._tree(place)
        if isinstance(listed, Failure):
            return listed
        root = skill_root(listed, place.path)
        if isinstance(root, Failure):
            return root
        inside = {path: sha for path, sha in listed.items() if is_below(path, root)}
        if len(inside) > MOST_FILES:
            return not_a_skill(TOO_LARGE)
        files: list[SourceFile] = []
        left = MOST_TEXT_BYTES
        for path, sha in sorted(inside.items()):
            data = None
            if sha is not None and may_be_text(path):
                data = await self._raw(place, path, sha, left)
                if isinstance(data, Failure):
                    return data
                left -= len(data)
            files.append(source_file(path_in(path, root), data))
        where = "" if root == "." else f"/{root}"
        return SkillFolder(f"github.com/{place.repo}{where}", tuple(files))

    async def _tree(self, place: _OnGitHub) -> dict[str, str | None] | Failure:
        # Every file of the repository, with the hash git keeps it by, or None
        # for one that isn't a plain file, such as a link to another.
        url = _API.format(repo=place.repo, ref=quote(place.ref, safe=""))
        answer = await self._get(httpx.URL(url), _MOST_TREE_BYTES)
        if isinstance(answer, Failure):
            return answer
        spent = answer.headers.get("x-ratelimit-remaining") == "0"
        if answer.status == _TOO_MANY or (answer.status == _FORBIDDEN and spent):
            return _failed("throttled", SLOWER)
        if answer.status != _OK:
            return not_a_skill(NOTHING_THERE)
        try:
            tree = cast(dict[str, Any], json.loads(answer.body))
            if tree.get("truncated") is True:
                return not_a_skill(TOO_LARGE)
            return {
                str(each["path"]): (
                    str(each["sha"]) if each["mode"] in _PLAIN_FILES else None
                )
                for each in tree["tree"]
                if each["type"] == "blob"
            }
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return _failed("unavailable", NOT_REACHED.format(host="GitHub"))

    async def _raw(
        self, place: _OnGitHub, path: str, sha: str, most: int
    ) -> bytes | Failure:
        url = _RAW.format(
            repo=place.repo, ref=quote(place.ref, safe=""), path=quote(path)
        )
        answer = await self._get(httpx.URL(url), most)
        if isinstance(answer, Failure):
            return answer
        # The branch may have moved since the list was read. The hash says so,
        # and never lets two versions mix.
        if answer.status != _OK or _git_hash(answer.body) != sha:
            return _failed("unavailable", MOVED)
        return answer.body

    async def _get(self, url: httpx.URL, most: int) -> _Answer | Failure:
        # The name as the network spells it: punycode when it isn't ASCII.
        name = url.raw_host.decode("ascii")
        try:
            found = await self._resolve(name, url.port or _HTTPS)
        except socket.gaierror:
            found = ()
        if not found:
            return _failed("unavailable", NOT_REACHED.format(host=url.host))
        if not all(is_public(address) for address in found):
            return not_a_skill(NOT_PUBLIC)
        request = httpx.Request(
            "GET",
            url.copy_with(host=found[0]),
            headers={
                "Host": url.netloc.decode("ascii"),
                "User-Agent": "Lamplighter",
                "Accept": "*/*",
                # A packed answer could unpack to far more than was sent.
                "Accept-Encoding": "identity",
            },
            extensions={"sni_hostname": name},
        )
        try:
            async with httpx.AsyncClient(
                transport=self._transport(), trust_env=False, timeout=None
            ) as http:
                answer = await http.send(request, stream=True)
                try:
                    body = await _body(answer, most)
                finally:
                    await answer.aclose()
        except httpx.HTTPError:
            return _failed("unavailable", NOT_REACHED.format(host=url.host))
        if isinstance(body, Failure):
            return body
        return _Answer(answer.status_code, answer.headers, body)


async def _body(answer: httpx.Response, most: int) -> bytes | Failure:
    packing = answer.headers.get("content-encoding", "identity").strip().lower()
    if packing != "identity":
        return _failed("unavailable", NOTHING_THERE)
    body = bytearray()
    async for chunk in answer.aiter_raw():
        body += chunk
        if len(body) > most:
            return not_a_skill(TOO_LARGE)
    return bytes(body)


def _parsed(link: str) -> httpx.URL | Failure:
    if not link or len(link) > _MOST_LINK_CHARS or any(c.isspace() for c in link):
        return not_a_skill(NOT_A_LINK)
    try:
        # People paste github.com/owner/repo as often as the whole address.
        url = httpx.URL(link if _SCHEME.match(link) else f"https://{link}")
    except httpx.InvalidURL:
        return not_a_skill(NOT_A_LINK)
    if url.scheme != "https":
        return not_a_skill(ONLY_HTTPS)
    if not url.host or "." not in url.host or url.userinfo:
        return not_a_skill(NOT_A_LINK)
    return url


def _on_github(url: httpx.URL) -> _OnGitHub | Failure | None:
    """Give the place on GitHub a link names, or None for any other site.

    A branch whose own name holds a slash can't be told from the path after
    it, so the first part is taken as the branch.
    """
    if url.host not in _GITHUB:
        return None
    parts = [unquote(part) for part in url.raw_path.decode().split("?")[0].split("/")]
    parts = [part for part in parts if part]
    if len(parts) < 2 or ".." in parts:
        return not_a_skill(NOTHING_THERE)
    repo = f"{parts[0]}/{parts[1].removesuffix('.git')}"
    if not is_github_name(repo):
        return not_a_skill(NOTHING_THERE)
    if len(parts) == 2:
        return _OnGitHub(repo, "HEAD", "")
    if parts[2] not in ("tree", "blob") or len(parts) < 4:
        return not_a_skill(NOTHING_THERE)
    path = parts[4:]
    if parts[2] == "blob":
        # The link of a file, most often SKILL.md itself: its folder is meant.
        path = path[:-1]
    return _OnGitHub(repo, parts[3], "/".join(path))


def _git_hash(data: bytes) -> str:
    # How git names a file's contents. It is GitHub's own list that is
    # compared with, so SHA-1 guards against a mix-up and not an attacker.
    head = f"blob {len(data)}\0".encode()
    return hashlib.sha1(head + data, usedforsecurity=False).hexdigest()


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
