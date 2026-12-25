"""What the built-in tools do with an image or a page: keep it, or look closer."""

from dataclasses import dataclass

from lamplighter.ports import KeepImage, KeepImagePart, KeepPage


@dataclass(frozen=True, slots=True)
class ImageUse:
    """How a file's image, a part of an image and a PDF's page reach the model.

    The tools have it only when a model they serve can see images.
    """

    keep: KeepImage
    keep_part: KeepImagePart
    keep_page: KeepPage
