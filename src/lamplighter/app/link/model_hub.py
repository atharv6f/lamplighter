"""Models on Hugging Face: looked for, downloaded to this Mac, and deleted again.

A downloaded model is one of `model.on_apps`, where it can be put in use.
Downloading one puts nothing in use, and changes no settings.

Expected failures, and what each becomes:
- Hugging Face does not answer: `hugging_face_down`;
- a service that downloads nothing, as the trial's: `not_ready`;
- a name that is no model file's, and a model in use that is to be
  deleted: `bad_request`;
- a download or a model that is not there: `no_such`.
"""

import hashlib
import math
from collections.abc import Mapping, Sequence

from lamplighter.app import suggested_models
from lamplighter.app.app_models import AppModelsParts, file_called, offer_unfit
from lamplighter.app.chosen_routes import models_in_use
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.hub_files import Stop
from lamplighter.app.hub_models import (
    HubModel,
    Linked,
    model_at,
    models_for,
    models_to_start_with,
)
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.app_models import entry_for_file, files_named
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.models import entries_of, routes_of
from lamplighter.app.model_downloads import Download, ModelHub
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.suggested_models import LEAST_MEMORY_BYTES, suggested_for
from lamplighter.ports import Failure, canonical_json, owner_wire
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    DownloadProblem,
    ModelCancelDownloadParams,
    ModelCancelDownloadReturns,
    ModelDeleteFileParams,
    ModelDeleteFileReturns,
    ModelDownload,
    ModelDownloadParams,
    ModelDownloadReturns,
    ModelDownloadsParams,
    ModelDownloadsReturns,
    ModelOffer,
    ModelSearchParams,
    ModelSearchReturns,
    ModelSuggestParams,
    ModelSuggestReturns,
    SuggestedModel,
)

# How many models are shown before you search.
_SHORT = 8
_LONGEST_WORDS = 300
# What each reason a download stops for is called in the contract. A failed
# call is only here for a download that nothing can mend by waiting.
_PROBLEMS: Mapping[str, DownloadProblem] = {
    "no_space": "no_space",
    "not_at_source": "gone",
    "needs_account": "needs_account",
    "mismatch": "damaged",
    "not_written": "disk",
    "not_read": "disk",
}


async def model_search(
    context: LinkContext, params: ModelSearchParams
) -> ModelSearchReturns | Refusal | Failure:
    """Give the models a search or a link leads to, or a few to start with."""
    hub = context.own.find(ModelHub)
    if hub is None:
        return _nothing_downloads()
    words = params.words.strip()
    if len(words) > _LONGEST_WORDS:
        return refusal("bad_request", "Those words are too long to look for.")
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    async with hub.http() as client:
        if not words:
            first = await models_to_start_with(client)
            found = first if isinstance(first, Stop) else Linked(first)
        else:
            found = await models_for(client, words)
    if isinstance(found, Stop):
        return refusal("hugging_face_down", found.message)
    offers = [
        offer for model in found.models if (offer := _offer(hub, model)) is not None
    ]
    if not words:
        offers = [offer for offer in offers if offer.unfit is None][:_SHORT]
    return ModelSearchReturns(
        offers=tuple(offers), why_none=found.why_none, at_pos=at_pos
    )


async def model_suggest(
    context: LinkContext, params: ModelSuggestParams
) -> ModelSuggestReturns | Failure:
    """Give this Mac's memory, and the model to suggest for it."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.find(AppModelsParts)
    memory = 0 if parts is None else parts.memory_bytes
    hub = context.own.find(ModelHub)
    model = None if hub is None else suggested_for(memory)
    return ModelSuggestReturns(
        memory_bytes=memory,
        least_memory_bytes=LEAST_MEMORY_BYTES,
        suggested=None if hub is None or model is None else _suggested(hub, model),
        at_pos=at_pos,
    )


async def model_downloads(
    context: LinkContext, params: ModelDownloadsParams
) -> ModelDownloadsReturns | Failure:
    """Give each model on its way to this Mac."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    shown = await _shown(context)
    if isinstance(shown, Failure):
        return shown
    return ModelDownloadsReturns(downloads=shown, rev=_mark(shown), at_pos=at_pos)


async def model_download(
    context: LinkContext, params: ModelDownloadParams, client: str
) -> Plan | Refusal:
    """Plan a download, which then goes on by itself.

    What the model is, is asked first, so it can be put in use at once.
    """
    del client
    hub = context.own.find(ModelHub)
    if hub is None:
        return _nothing_downloads()
    path = hub.downloads.path_of(params.repo, params.file)
    if path is None:
        return refusal("bad_request", "That is not the name of a model file.")

    async with hub.http() as http:
        model = await model_at(http, params.repo, params.file)
    if isinstance(model, Stop):
        reason = "hugging_face_down" if model.passing else "no_such"
        return refusal(reason, model.message)
    if model.needs_account:
        return refusal("bad_request", "That model needs a Hugging Face account.")
    if not hub.downloads.has_room_for(model):
        size = math.ceil(model.size_bytes / 1e9)
        return refusal(
            "bad_request",
            f"This Mac's disk is too full. The model needs {size} GB.",
        )

    async def write() -> ModelDownloadReturns | Refusal:
        stopped = hub.downloads.begin(model)
        if stopped is not None:
            return refusal("bad_request", stopped.message)
        return ModelDownloadReturns(name=str(path), at_pos=0)

    return Plan(Written(write), state=str(path))


async def model_cancel_download(
    context: LinkContext, params: ModelCancelDownloadParams, client: str
) -> Plan | Refusal:
    """Plan the end of a download, with nothing left of it."""
    del client
    hub = context.own.find(ModelHub)
    if hub is None:
        return _nothing_downloads()

    async def write() -> ModelCancelDownloadReturns | Refusal:
        if not hub.downloads.cancel(params.name):
            return refusal("no_such", "That model is not being downloaded.")
        return ModelCancelDownloadReturns(at_pos=0)

    return Plan(Written(write), state=params.name)


async def model_delete_file(
    context: LinkContext, params: ModelDeleteFileParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the delete of a downloaded model that is not in use."""
    del client
    hub = context.own.find(ModelHub)
    if hub is None:
        return _nothing_downloads()
    used = await _names_in_use(context)
    if isinstance(used, Failure):
        return used
    if file_called(params.name) in used:
        return refusal("bad_request", "That model is in use. Choose another first.")

    async def write() -> ModelDeleteFileReturns | Refusal:
        if not hub.downloads.delete(params.name):
            return refusal("no_such", "Lamplighter has not downloaded that model.")
        return ModelDeleteFileReturns(at_pos=0)

    return Plan(Written(write), state=params.name)


async def _names_in_use(context: LinkContext) -> set[str] | Failure:
    """Give what requests call the main model and the backup, where one is a file.

    The version in use holds no path, only that name, made from the file's.
    """
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    uses = models_in_use(routes_of(now.active)).values()
    return files_named(
        [entry for entry in entries_of(now.active) if entry.name in uses]
    )


def _suggested(hub: ModelHub, model: suggested_models.SuggestedModel) -> SuggestedModel:
    path = hub.downloads.path_of(model.repo, model.file)
    assert path is not None, "a model of our own table has a plain path"
    return SuggestedModel(
        short=model.short,
        label=model.label,
        repo=model.repo,
        file=model.file,
        name=str(path),
        size_bytes=model.size_bytes,
        here=hub.downloads.is_whole(path),
    )


def _offer(hub: ModelHub, model: HubModel) -> ModelOffer | None:
    first = model.files[0].path
    path = hub.downloads.path_of(model.repo, first)
    if path is None:
        return None
    return ModelOffer(
        repo=model.repo,
        file=first,
        name=str(path),
        label=model.label,
        size_bytes=model.size_bytes,
        unfit=offer_unfit(model, hub.memory_bytes),
        here=hub.downloads.is_whole(path),
    )


async def _shown(context: LinkContext) -> tuple[ModelDownload, ...] | Failure:
    hub = context.own.find(ModelHub)
    downloads = () if hub is None else hub.downloads.all()
    if not downloads:
        return ()
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    entries = entries_of(now.active)
    return tuple(
        _download(download, entry_for_file(entries, download.name))
        for download in downloads
    )


def _download(download: Download, entry: ModelEntry | None) -> ModelDownload:
    reason = download.reason
    return ModelDownload(
        name=download.name,
        repo=download.repo,
        file=download.file,
        label=download.label,
        size_bytes=download.size_bytes,
        done_bytes=download.done_bytes,
        state=download.state,
        problem=None if reason is None else _PROBLEMS.get(reason, "fault"),
        model=None if entry is None else entry.name,
    )


def _mark(shown: Sequence[ModelDownload]) -> str:
    wire = [owner_wire.to_wire(download) for download in shown]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


async def _downloads_rev(context: LinkContext) -> str | Failure:
    shown = await _shown(context)
    return shown if isinstance(shown, Failure) else _mark(shown)


def _nothing_downloads() -> Refusal:
    return refusal("not_ready", "This service does not download models.")


READS: Mapping[str, ReadHandler] = {
    "model.search": model_search,
    "model.suggest": model_suggest,
    "model.downloads": model_downloads,
}

ACTS: Mapping[str, ActRow] = {
    "model.download": ActRow(handler=model_download),
    "model.cancel_download": ActRow(handler=model_cancel_download),
    "model.delete_file": ActRow(handler=model_delete_file),
}

MARKS: Mapping[CollectionName, MarkOf] = {"downloads": _downloads_rev}
