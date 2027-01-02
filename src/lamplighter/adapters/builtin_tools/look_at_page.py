"""The look_at_page tool: one page of a PDF you added to the chat, as an image."""

from lamplighter.adapters.builtin_tools.image_use import ImageUse
from lamplighter.ports import (
    AttachedFile,
    Failure,
    JsonObject,
    ToolResult,
    ToolSpec,
    from_stored,
)

NAME = "look_at_page"

SPEC = ToolSpec(
    name=NAME,
    description=(
        "See one page of a PDF the user added, as an image: for a page with no text, a"
        " chart, a table, or anything its text alone doesn't tell."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "file": {
                "type": "integer",
                "minimum": 1,
                "description": "The file's number.",
            },
            "page": {"type": "integer", "minimum": 1},
        },
        "required": ["file", "page"],
        "additionalProperties": False,
    },
)


async def look_at_page(use: ImageUse, arguments: JsonObject) -> ToolResult:
    """Give the page as an image, or an error result.

    `kept` in the arguments is the file the number names. The core puts it
    there, since only the session's log knows it, and leaves it out for a
    number that names none.
    """
    number, page, kept = (arguments.get(key) for key in ("file", "page", "kept"))
    if kept is None:
        return _error(f"There is no file {number} in this chat.")
    file = from_stored(AttachedFile, kept)
    if file.pages is None:
        return _error(f"File {number} is no PDF, so it has no pages.")
    if type(page) is not int or not 1 <= page <= file.pages:
        return _error(f"File {number} has pages 1 to {file.pages}.")
    made = await use.keep_page(file, page)
    if isinstance(made, Failure):
        return _error(f"Page {page} of file {number} can't be shown. {made.message}")
    return ToolResult(f"Page {page} of file {number}.", False, "none", images=(made,))


def _error(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
