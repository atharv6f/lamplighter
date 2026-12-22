"""The images of your messages: which updates are one message, and their files."""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Any

from lamplighter.adapters.telegram.api import BotApi
from lamplighter.adapters.telegram.updates import FILE_TOO_LARGE, Arrived
from lamplighter.adapters.wire_json import Unreadable, as_object, whole_in
from lamplighter.ports import Failure, ImagePart, Inbound

# Prepares an image's bytes and keeps its file, for a message to name.
type KeepImage = Callable[[bytes], Awaitable[ImagePart | Failure]]

NOT_OPENED = "An image in your message can't be opened. Send it again as a PNG or JPEG."
NOT_DOWNLOADED = "An image in your message didn't download. Send it again."


@dataclass(frozen=True, slots=True)
class OneMessage:
    """One message of yours: an update, or an album, which comes as one each image.

    `last_update_id` is its last update's, which may be a video that is not read.
    """

    last_update_id: int
    inbound: Inbound
    file_ids: tuple[str, ...]


def album_of(update: object) -> str | None:
    """Give the id of the album an update belongs to, or None."""
    try:
        album = as_object(as_object(update).get("message")).get("media_group_id")
    except Unreadable:
        return None
    return album if isinstance(album, str) else None


def by_message(updates: Sequence[Any]) -> list[list[Any]]:
    """Split updates into messages: each on its own, and an album's together."""

    def key(update: Any) -> tuple[str | None, int]:
        album = album_of(update)
        return (album, 0 if album is not None else whole_in(update, "update_id"))

    return [list(group) for _, group in groupby(updates, key)]


def as_one(arrived: Sequence[Arrived], last_update_id: int) -> OneMessage:
    """Join an album's updates: the first one's id, every caption, all the images."""
    first = arrived[0].inbound
    captions = [one.inbound.text for one in arrived if one.inbound.text]
    return OneMessage(
        last_update_id=last_update_id,
        inbound=dataclasses.replace(first, text="\n\n".join(captions)),
        file_ids=tuple(one.file_id for one in arrived if one.file_id is not None),
    )


async def fetched(
    api: BotApi, keep: KeepImage, file_ids: Sequence[str]
) -> tuple[ImagePart, ...] | Failure:
    """Download and keep each image, or give the first failure."""
    images: list[ImagePart] = []
    for file_id in file_ids:
        data = await api.download(file_id)
        image = data if isinstance(data, Failure) else await keep(data)
        if isinstance(image, Failure):
            return image
        images.append(image)
    return tuple(images)


def why_not_read(failure: Failure) -> str:
    """Say on the phone why a message with an image was not read."""
    if failure.kind == "too_large":
        return FILE_TOO_LARGE
    return NOT_OPENED if failure.kind == "invalid_input" else NOT_DOWNLOADED
