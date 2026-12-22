"""What the built-in tools do with an image: keep it, or look closer at a part of it."""

from dataclasses import dataclass

from lamplighter.ports import KeepImage, KeepImagePart


@dataclass(frozen=True, slots=True)
class ImageUse:
    """How a file's image, and a part of an image kept before, reach the model.

    The tools have it only when a model they serve can see images.
    """

    keep: KeepImage
    keep_part: KeepImagePart
