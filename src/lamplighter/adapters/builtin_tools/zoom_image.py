"""The zoom_image tool: a closer look at one part of an image in the session."""

from lamplighter.adapters.builtin_tools.image_use import ImageUse
from lamplighter.ports import (
    Failure,
    ImagePart,
    ImageRegion,
    JsonObject,
    ToolResult,
    ToolSpec,
    from_stored,
)

NAME = "zoom_image"
_SIDES = ("left", "top", "right", "bottom")
_PLACE: JsonObject = {"type": "integer", "minimum": 0, "maximum": 1_000}

SPEC = ToolSpec(
    name=NAME,
    description=(
        "Look closer at one part of an image, to read small text or detail. The sides"
        " go from 0 to 1000 across the image and from 0 to 1000 down it."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "image": {
                "type": "integer",
                "minimum": 1,
                "description": "The number in its label.",
            },
            **{side: _PLACE for side in _SIDES},
        },
        "required": ["image", *_SIDES],
        "additionalProperties": False,
    },
)


async def zoom_image(use: ImageUse, arguments: JsonObject) -> ToolResult:
    """Give the part as an image of its own, or an error result.

    `kept` in the arguments is the image the number names. The core puts it
    there, since only the session's log knows it, and leaves it out for a
    number that names none.
    """
    number, kept = arguments.get("image"), arguments.get("kept")
    region = _region(arguments)
    if region is None:
        return _error("zoom_image needs left before right and top before bottom.")
    if kept is None:
        return _error(f"There is no image {number} in this chat.")
    made = await use.keep_part(from_stored(ImagePart, kept), region)
    if isinstance(made, Failure):
        return _error(f"Image {number} can't be opened again. {made.message}")
    across = f"{region.left} to {region.right} across"
    down = f"{region.top} to {region.bottom} down"
    return ToolResult(
        f"Part of image {number}: {across}, {down}.", False, "none", images=(made,)
    )


def _region(arguments: JsonObject) -> ImageRegion | None:
    sides = [arguments.get(side) for side in _SIDES]
    left, top, right, bottom = (s if type(s) is int else -1 for s in sides)
    if not (0 <= left < right <= 1_000 and 0 <= top < bottom <= 1_000):
        return None
    return ImageRegion(left, top, right, bottom)


def _error(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
