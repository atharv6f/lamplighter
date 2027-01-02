"""What you added to a message, found by the ids and links the client names."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.files import files_named
from lamplighter.app.link.images import images_named
from lamplighter.app.link.kept_here import Reach
from lamplighter.app.link.linked import (
    GOES_OUT,
    links_named,
    shown_in,
    with_your_yes,
)
from lamplighter.app.link.skill_reach import why_not_picked
from lamplighter.core.result_share import share_level
from lamplighter.core.session_files import MOST_SHOWN_CHARS, files_of
from lamplighter.core.session_images import own_images
from lamplighter.core.session_links import links_of
from lamplighter.ports import Failure, ImagePart, JsonObject, SentFile, SentLink
from lamplighter.ports.owner_link import Refusal, refusal


@dataclass(frozen=True, slots=True)
class Attached:
    """The images, files and links of one message."""

    images: tuple[ImagePart, ...] = ()
    files: tuple[SentFile, ...] = ()
    links: tuple[SentLink, ...] = ()


NOTHING_ATTACHED = Attached()


async def attached(
    context: LinkContext,
    images: Sequence[str] | None,
    files: Sequence[str] | None,
    links: Sequence[str] | None,
    skill: str | None,
    reach: Reach,
    earlier: JsonObject | None = None,
) -> Attached | Refusal | Failure:
    """Give the images, files and linked things named, or why one is not here.

    `reach` is where the message's words go. A linked thing that is kept on
    this Mac and would go further is refused as `goes_out` without your yes. So is
    the skill you picked, until you let it out.
    `earlier` is the payload of the message this one is sent in place of,
    whose own may be named again.
    """
    stays = await why_not_picked(context, skill, reach)
    if stays is not None:
        return stays
    payload = earlier or {}
    kept = await images_named(context, images, own_images(payload))
    if isinstance(kept, Refusal | Failure):
        return kept
    found = await links_named(context, links, links_of(payload))
    if isinstance(found, Refusal | Failure):
        return found
    allowed = tuple(with_your_yes(each, reach) for each in found)
    if None in allowed:
        return refusal("goes_out", GOES_OUT)
    found = tuple(each for each in allowed if each is not None)
    beside = [each.size for each in found]
    sent = await files_named(context, files, len(kept), files_of(payload), beside)
    if isinstance(sent, Refusal | Failure):
        return sent
    # The same sizes the files were fitted by, so all share one room.
    sizes = [*(each.file.characters for each in sent), *beside]
    level = share_level(sizes, MOST_SHOWN_CHARS)
    shown = tuple(shown_in(each, level) for each in found)
    return Attached(kept, sent, shown)
