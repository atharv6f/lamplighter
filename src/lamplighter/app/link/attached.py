"""What you added to a message, found by the ids the client names."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.files import files_named
from lamplighter.app.link.images import images_named
from lamplighter.core.session_files import files_of
from lamplighter.core.session_images import own_images
from lamplighter.ports import Failure, ImagePart, JsonObject, SentFile
from lamplighter.ports.owner_link import Refusal


@dataclass(frozen=True, slots=True)
class Attached:
    """The images and files of one message."""

    images: tuple[ImagePart, ...] = ()
    files: tuple[SentFile, ...] = ()


NOTHING_ATTACHED = Attached()


async def attached(
    context: LinkContext,
    images: Sequence[str] | None,
    files: Sequence[str] | None,
    earlier: JsonObject | None = None,
) -> Attached | Refusal | Failure:
    """Give the images and files with these ids, or why one is not here.

    `earlier` is the payload of the message this one is sent in place of,
    whose own may be named again.
    """
    payload = earlier or {}
    kept = await images_named(context, images, own_images(payload))
    if isinstance(kept, Refusal | Failure):
        return kept
    sent = await files_named(context, files, len(kept), files_of(payload))
    return sent if isinstance(sent, Refusal | Failure) else Attached(kept, sent)
