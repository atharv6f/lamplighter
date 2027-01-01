"""What a call of the artifact tools is named as, by the type it is about."""

from lamplighter.core.artifact_tools import (
    ARTIFACT_KINDS,
    CHANGE_ARTIFACT,
    FIND_ARTIFACTS,
    MAKE_ARTIFACT,
    READ_ARTIFACT,
)
from lamplighter.core.fill_sheet import FILL_SHEET
from lamplighter.ports import JsonObject, JsonValue

# A call with the type alone asks how to write one, and makes nothing.
_ASKED_HOW = "asked_how_to_make"
_LABELS = {
    READ_ARTIFACT: "read_artifact",
    CHANGE_ARTIFACT: "changed_artifact",
    FIND_ARTIFACTS: "searched_artifacts",
    FILL_SHEET: "changed_artifact",
}


def artifact_label(tool: str, arguments: JsonObject) -> str | None:
    """Give the label of an artifact tool's call as it starts, or None for another."""
    if tool != MAKE_ARTIFACT:
        return _LABELS.get(tool)
    kind = arguments.get("type")
    if "text" not in arguments or kind not in ARTIFACT_KINDS:
        return _ASKED_HOW
    return f"made_{kind}"


def saved_artifact_label(saved: JsonValue) -> str | None:
    """Give the label of a call that saved one: a change's names no type before."""
    if not isinstance(saved, dict):
        return None
    what, kind = saved.get("what"), saved.get("type")
    if what not in ("made", "changed") or kind not in ARTIFACT_KINDS:
        return None
    return f"{what}_{kind}"
