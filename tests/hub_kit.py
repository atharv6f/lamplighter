"""A made-up Hugging Face with a few repositories, answering as the real one does."""

import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from lamplighter.app.hub_files import SourceFile
from lamplighter.app.hub_models import HubModel

COMMIT = "d" * 40
CHATS = "{{ messages }} {{ tools }}"


@dataclass
class Repo:
    """One repository: its files, and what the site says of it."""

    files: dict[str, bytes]
    template: str | None = CHATS
    window: int | None = 262_144
    gated: object = False
    job: str = "text-generation"
    architecture: str = "made"
    numbers: int | None = None
    made_from: str = ""

    def facts(self, name: str) -> dict[str, Any]:
        """Give what a list says of it."""
        read = {
            "chat_template": self.template,
            "context_length": self.window,
            "architecture": self.architecture,
            "total": self.numbers,
        }
        gguf = {key: value for key, value in read.items() if value is not None}
        said = {"gated": self.gated, "pipeline_tag": self.job}
        return {"_id": "1", "id": name, **said, "gguf": gguf}

    def tree(self) -> list[dict[str, Any]]:
        """Give its files as the site lists them."""
        listed: list[dict[str, Any]] = [
            {"type": "directory", "oid": "e" * 40, "size": 0, "path": "Q4"}
        ]
        for path, data in self.files.items():
            one: dict[str, Any] = {"type": "file", "size": len(data), "path": path}
            if path.endswith(".gguf"):
                sha = hashlib.sha256(data).hexdigest()
                one["lfs"] = {"oid": sha, "size": len(data), "pointerSize": 136}
            listed.append(one)
        return listed


class Cut(httpx.AsyncByteStream):
    """The first bytes of a body, then a dropped connection."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._data
        raise httpx.ReadError("made-up dropped connection")


@dataclass
class MadeUpHub:
    """The site. `cuts` drops a file's next downloads after so many bytes.

    `gone` is a lost network, and `damaged` gives every file's bytes wrong.
    `status` answers every call whose path starts with a key with an error,
    and `busy_lists` every search, so a repository alone can be read.
    """

    repos: dict[str, Repo]
    cuts: dict[str, list[int]] = field(default_factory=dict[str, list[int]])
    status: dict[str, int] = field(default_factory=dict[str, int])
    busy_lists: bool = False
    gone: bool = False
    damaged: bool = False
    asked: list[httpx.Request] = field(default_factory=list[httpx.Request])

    def client(self) -> httpx.AsyncClient:
        """Give a client that reaches this site alone."""
        transport = httpx.MockTransport(self._answer)
        return httpx.AsyncClient(transport=transport, follow_redirects=True)

    def paths(self) -> list[str]:
        """Give the path of each call so far."""
        return [request.url.path for request in self.asked]

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        assert request.url.host == "huggingface.co"
        if self.gone:
            raise httpx.ConnectError("made-up lost network")
        path = request.url.path
        for start, status in self.status.items():
            if path.startswith(start):
                return httpx.Response(status)
        if path == "/api/models":
            if self.busy_lists:
                return httpx.Response(503)
            return self._list(request.url.params)
        if path.startswith("/api/models/"):
            return self._about(path.removeprefix("/api/models/"))
        return self._file(request, path.removeprefix("/"))

    def _list(self, params: httpx.QueryParams) -> httpx.Response:
        kind, *more = params.get_list("filter")
        assert kind == "gguf"
        assert params.get_list("expand") == ["gguf", "gated", "pipeline_tag"]
        wanted = params.get("search", "").casefold()
        found = [
            repo.facts(name)
            for name, repo in self.repos.items()
            if wanted in name.casefold()
            and name.startswith(params.get("author", ""))
            and all(one == f"base_model:quantized:{repo.made_from}" for one in more)
            and any(path.endswith(".gguf") for path in repo.files)
        ]
        return httpx.Response(200, json=found[: int(params["limit"])])

    def _about(self, rest: str) -> httpx.Response:
        name, _, tree = rest.partition("/tree/")
        repo = self.repos.get(name)
        if repo is None:
            # As the site answers someone who is not signed in.
            return httpx.Response(401)
        if tree:
            assert tree in ("main", COMMIT)
            return httpx.Response(200, json=repo.tree())
        facts = repo.facts(name)
        if not any(path.endswith(".gguf") for path in repo.files):
            del facts["gguf"]
        return httpx.Response(200, json={**facts, "sha": COMMIT})

    def _file(self, request: httpx.Request, rest: str) -> httpx.Response:
        name, _, path = rest.partition(f"/resolve/{COMMIT}/")
        repo = self.repos[name]
        if repo.gated is not False:
            return httpx.Response(401)
        if path not in repo.files:
            return httpx.Response(404)
        ranged = request.headers.get("Range")
        start = int(ranged[len("bytes=") : -1]) if ranged else 0
        data = repo.files[path][start:]
        data = bytes(reversed(data)) if self.damaged else data
        status = 206 if ranged else 200
        cuts = self.cuts.get(path)
        if cuts:
            return httpx.Response(status, stream=Cut(data[: cuts.pop(0)]))
        return httpx.Response(status, content=data)


def weights(size: int, of: str = "made-up") -> bytes:
    """Give made-up weights of this many bytes."""
    return (of.encode() * (size // len(of) + 1))[:size]


def model_of(repo: str, files: dict[str, bytes], first: str) -> HubModel:
    """Give the model of a repository's files whose first one is `first`.

    One in parts has every part there is.
    """
    named = {first: files[first]} if "-of-" not in first else files
    sources = tuple(
        SourceFile(path, len(data), hashlib.sha256(data).hexdigest())
        for path, data in named.items()
    )
    return HubModel(repo, COMMIT, sources, 262_144, True, False)
