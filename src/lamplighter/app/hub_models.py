"""Finds models to download on Hugging Face: a few to start with, a search, or a link.

A repository often holds one model at many sizes. One is chosen for you:
Q4_K_M, which llama.cpp takes too when no size is named, or the nearest to
it. A link to one file takes that file.
"""

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import httpx

from lamplighter.adapters.model_files import (
    is_beside,
    is_draft,
    is_first,
    is_projector,
    named,
    parts_of,
)
from lamplighter.app.hub_files import (
    HUB,
    OK,
    SourceFile,
    Stop,
    files_listed,
    refused,
    unreachable,
)
from lamplighter.app.suggested_models import QWEN4
from lamplighter.app.weights_source import is_plain_path, is_repo, kept_name
from lamplighter.ports import JsonObject, JsonValue
from lamplighter.ports.owner_records import LinkProblem

# The model offered first, before you search. It is this product's own choice for
# a Mac that has the memory: the one `lamplighter.toml` has, in the same size.
_FIRST = QWEN4.repo
# Its second file holds only a table that llama.cpp reads from the disk, a few
# rows at a time. Hugging Face's list does not say so, and once the model is
# here its files do.
_FIRST_TABLE = "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf"
# LM Studio's team converts the models that people run on their own
# computers, without changes of its own. Of theirs, those most looked at now
# follow it, so the list never goes out of date.
_POPULAR_BY = "lmstudio-community"
# How many are asked for at once. Many of them turn out not to chat.
_MOST = 20
# What each model of a list is given with, beside its name.
_FACTS = ["gguf", "gated", "pipeline_tag"]
# A model's address, or one of its files, as copied from the site.
_LINK = re.compile(
    r"(?:(?:https?://)?(?:www\.)?(?:huggingface\.co|hf\.co)/)?"
    r"(?P<repo>[^/\s]+/[^/\s?#:]+)"
    r"(?:/(?:blob|resolve)/[^/\s]+/(?P<file>[^\s?#]+))?"
    r"(?:[/?#:]\S*)?"
)
# The address of all that one person or company gives there.
_MAKER_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?(?:huggingface\.co|hf\.co)/"
    r"(?P<maker>[^/\s?#]+)(?:/models)?/?(?:[?#]\S*)?"
)
# The sizes to choose from, best first. More bits than Q4 answer little
# better for much more memory, and fewer lose a lot.
_SIZES = ("Q4_K_M", "Q4", "FP4", "Q5", "Q6", "Q8", "Q3")
# What a model is marked as that does not chat: it reads text for a search, or
# makes pictures, films or speech. Many have the chat template of the model they
# come from. One for a search is known by its name where nobody marked it.
_OTHER_JOBS = (
    "feature-extraction",
    "sentence-similarity",
    "text-ranking",
    "text-to-image",
    "image-to-image",
    "text-to-video",
    "image-to-video",
    "text-to-speech",
    "text-to-audio",
    "automatic-speech-recognition",
)
_SEARCH_NAME = re.compile(r"embed|rerank", re.IGNORECASE)
# How many bits a file has for each number of its model. The smallest kinds have
# nearly two, and no number is kept in more than 32, with a little beside them.
_FEWEST_BITS = 1
_MOST_BITS = 36
_DRAFT_NAME = re.compile(r"dflash|eagle|lilicorr|draft|speculat", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class HubModel:
    """One model on Hugging Face, in the size chosen.

    `files` are its files, the first of them first. `projector` is the file
    beside them that it sees images with, or None when it sees none. `window`
    is the most tokens it takes, or None when Hugging Face does not say.
    `tools` says whether it chats and its chat template has words for a tool
    call. `needs_account` is one whose owner gives it only to accounts they
    let in.
    """

    repo: str
    revision: str
    files: tuple[SourceFile, ...]
    window: int | None
    tools: bool
    needs_account: bool
    projector: SourceFile | None = None

    @property
    def label(self) -> str:
        """The name to show."""
        return named(Path(self.files[0].path))[0]

    @property
    def size_bytes(self) -> int:
        """What it takes on the disk."""
        return _bytes(self.wanted)

    @property
    def table_bytes(self) -> int:
        """What of that is known to stay on the disk while it runs."""
        if self.repo != _FIRST:
            return 0
        return _bytes(tuple(file for file in self.files if file.path == _FIRST_TABLE))

    @property
    def wanted(self) -> tuple[SourceFile, ...]:
        """All that is downloaded for it.

        What it sees with comes first: once its own files are here it can be
        picked, and what it can do is noted then.
        """
        return self.files if self.projector is None else (self.projector, *self.files)


@dataclass(frozen=True, slots=True)
class Linked:
    """What a search or a link led to, and why a link led to nothing."""

    models: tuple[HubModel, ...]
    why_none: LinkProblem | None = None


async def models_to_start_with(
    client: httpx.AsyncClient,
) -> tuple[HubModel, ...] | Stop:
    """Give this product's own choice, then the models people look at most now."""
    params = {"author": _POPULAR_BY, "sort": "trendingScore", "limit": str(_MOST)}
    first, popular = await asyncio.gather(
        model_at(client, _FIRST, None), _listed(client, params)
    )
    if isinstance(first, Stop) or isinstance(popular, Stop):
        return popular
    # The popular ones have it too, as someone else made it.
    others = (m for m in popular if m.label.casefold() != first.label.casefold())
    return (first, *others)


async def models_for(client: httpx.AsyncClient, query: str) -> Linked | Stop:
    """Give the models a search or a link leads to, most downloaded first."""
    maker = _MAKER_LINK.fullmatch(query)
    if maker is not None:
        found = await _listed(client, _most_downloaded(author=maker["maker"]))
        return found if isinstance(found, Stop) else Linked(found)
    link = _LINK.fullmatch(query)
    if link is not None and is_repo(link["repo"]):
        return await _linked(client, link["repo"], link["file"])
    found = await _listed(client, _most_downloaded(search=query))
    return found if isinstance(found, Stop) else Linked(found)


async def _linked(
    client: httpx.AsyncClient, repo: str, file: str | None
) -> Linked | Stop:
    """Give the model a link names, or those others made of it to run here."""
    info = await _asked(client, f"/api/models/{repo}", {})
    if isinstance(info, Stop) and info.passing:
        return info
    model = await _model(client, info, file) if isinstance(info, dict) else None
    if isinstance(model, HubModel):
        return Linked((model,))
    if isinstance(model, Stop) and model.passing:
        return model
    # Not everyone who makes such files says what they made them from, so its
    # name is looked for too.
    for asked in (
        _most_downloaded(filter=f"base_model:quantized:{repo}"),
        _most_downloaded(search=repo.split("/")[1]),
    ):
        found = await _listed(client, asked)
        if isinstance(found, Stop):
            return found
        if found:
            return Linked(found)
    return Linked((), _why_none(info))


def _why_none(info: JsonValue | Stop) -> LinkProblem:
    if not isinstance(info, dict):
        return "no_such"
    facts = info.get("gguf")
    if info.get("pipeline_tag") in _OTHER_JOBS or (
        isinstance(facts, dict) and "chat_template" not in facts
    ):
        return "not_chat"
    return "no_gguf"


def _most_downloaded(**asked: str) -> dict[str, str]:
    return {**asked, "sort": "downloads", "limit": str(_MOST)}


async def model_at(
    client: httpx.AsyncClient, repo: str, file: str | None
) -> HubModel | Stop:
    """Give the model of a repository, in the size of `file` or the one chosen."""
    info = await _asked(client, f"/api/models/{repo}", {})
    if isinstance(info, Stop):
        return info
    if not isinstance(info, dict):
        return _unread()
    model = await _model(client, info, file)
    return _none_here(repo) if model is None else model


async def _listed(
    client: httpx.AsyncClient, params: dict[str, str]
) -> tuple[HubModel, ...] | Stop:
    kinds = ["gguf", *([params["filter"]] if "filter" in params else [])]
    asked = {**params, "filter": kinds, "expand": _FACTS}
    found = await _asked(client, "/api/models", asked)
    if isinstance(found, Stop):
        return found
    if not isinstance(found, list):
        return _unread()
    models = await asyncio.gather(
        *(_model(client, info, None) for info in found if isinstance(info, dict))
    )
    # Many people upload the same model. The first is the most asked for.
    kept: dict[str, HubModel] = {}
    for model in models:
        if isinstance(model, HubModel):
            kept.setdefault(model.label.casefold(), model)
    return tuple(kept.values())


async def _model(
    client: httpx.AsyncClient, info: JsonObject, file: str | None
) -> HubModel | Stop | None:
    """Give the model of what Hugging Face says of a repository.

    None is for one with no file that runs here.
    """
    repo, facts = info.get("id"), info.get("gguf")
    if not isinstance(repo, str) or not is_repo(repo) or not isinstance(facts, dict):
        return None
    template, window = facts.get("chat_template"), facts.get("context_length")
    if not isinstance(template, str):
        # With none it takes no chat, or only reads text for a search.
        return None
    revision = info.get("sha")
    revision = revision if isinstance(revision, str) else "main"
    path = f"/api/models/{repo}/tree/{revision}"
    tree = await _asked(client, path, {"recursive": "true"})
    if isinstance(tree, Stop):
        return tree
    files = _chosen(_models_in(repo, facts, tree), file)
    if not files:
        return None
    return HubModel(
        repo=repo,
        revision=revision,
        files=files,
        window=window if isinstance(window, int) else None,
        tools="tools" in template and not _has_other_job(repo, info),
        needs_account=info.get("gated", False) is not False,
        projector=_projector_in(tree),
    )


def _has_other_job(repo: str, info: JsonObject) -> bool:
    return (
        info.get("pipeline_tag") in _OTHER_JOBS or _SEARCH_NAME.search(repo) is not None
    )


def _models_in(
    repo: str, facts: JsonObject, tree: JsonValue
) -> dict[str, tuple[SourceFile, ...]]:
    """Give the files of each whole model of a repository, by its first file."""
    by_path = files_listed(tree)
    models: dict[str, tuple[SourceFile, ...]] = {}
    for path in by_path:
        if not _is_model(path):
            continue
        parts = [by_path.get(str(part)) for part in parts_of(Path(path))]
        whole = tuple(part for part in parts if part is not None)
        if len(whole) == len(parts) and not _only_helps(repo, facts, whole):
            models[path] = whole
    return models


def _projector_in(tree: JsonValue) -> SourceFile | None:
    """Give the smallest file of a repository that its models see images with.

    A repository has it at a few sizes, and all of them work with each model.
    """
    found = [
        file
        for path, file in files_listed(tree).items()
        if is_plain_path(path)
        and not kept_name(path).startswith(".")
        and is_projector(Path(kept_name(path)))
    ]
    return min(found, key=lambda file: (file.size, file.path), default=None)


def _only_helps(repo: str, facts: JsonObject, files: tuple[SourceFile, ...]) -> bool:
    """Say whether these are a small model that only guesses ahead for another.

    Hugging Face reads one file of the repository and gives its architecture
    and how many numbers it has. That file may be the model or its helper, and
    a size far from what it says is that of the other.
    """
    numbers = facts.get("total")
    if not isinstance(numbers, int) or numbers <= 0:
        return False
    bits = _bytes(files) * 8 / numbers
    if not is_draft(facts.get("architecture")):
        return bits < _FEWEST_BITS
    named_so = _DRAFT_NAME.search(f"{repo}/{files[0].path}") is not None
    return named_so and bits < _MOST_BITS


def _chosen(
    models: dict[str, tuple[SourceFile, ...]], asked: str | None
) -> tuple[SourceFile, ...]:
    if asked is not None:
        return models.get(asked, ())
    for size in _SIZES:
        fit = [m for path, m in models.items() if size in _size_named(path)]
        if fit:
            return max(fit, key=_bytes)
    return min(models.values(), key=_bytes, default=())


def _is_model(path: str) -> bool:
    name = Path(kept_name(path))
    return (
        is_plain_path(path)
        and not name.name.startswith(".")
        and is_first(name)
        and not is_beside(name)
    )


def _size_named(path: str) -> str:
    return named(Path(kept_name(path)))[1].upper()


def _bytes(files: tuple[SourceFile, ...]) -> int:
    return sum(file.size for file in files)


async def _asked(
    client: httpx.AsyncClient, path: str, params: dict[str, str | list[str]]
) -> JsonValue | Stop:
    try:
        answer = await client.get(f"{HUB}{path}", params=params)
    except httpx.HTTPError as error:
        return unreachable(error)
    if answer.status_code != OK:
        return refused(path, answer.status_code)
    try:
        return cast(JsonValue, answer.json())
    except ValueError:
        return _unread()


def _unread() -> Stop:
    return Stop("not_at_source", f"{HUB} did not answer as it does.", passing=True)


def _none_here(repo: str) -> Stop:
    return Stop("not_at_source", f"{repo} has no model file that runs here.")
