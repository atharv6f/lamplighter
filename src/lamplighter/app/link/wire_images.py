"""What the capability `images` is given: the image preparer and the blob store."""

from dataclasses import dataclass

from lamplighter.app.link.images import ImageParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import ImagePreparer


@dataclass(frozen=True)
class ImageSource:
    """The preparer that opens images, built by `app/main.py`."""

    preparer: ImagePreparer


def wire_images(sources: WireSources) -> ImageParts | None:
    """Give the parts in the service, and none in the reader, which saves nothing."""
    built = sources.built.find(ImageSource)
    if sources.service is None or built is None:
        return None
    return ImageParts(built.preparer, sources.service.opened.stores.blobs)
