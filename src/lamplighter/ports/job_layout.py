"""How the page of one job is laid out: where each part of it stands, and its name.

What each part says is never here, so moving one can't change what a job does
or what its runs wrote.
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Literal, cast, get_args

from lamplighter.ports.json_value import JsonObject

type JobPart = Literal[
    "headline",
    "needs_you",
    "page",
    "result",
    "done_lately",
    "coming_up",
    "what_it_may_do",
]
JOB_PARTS: tuple[JobPart, ...] = get_args(JobPart.__value__)
# The parts with a heading of Lamplighter's own, which you may call something else.
NAMED_PARTS: tuple[JobPart, ...] = ("done_lately", "coming_up")
# The parts that can be moved, and not taken off the page.
STAYING_PARTS: tuple[JobPart, ...] = ("headline", "needs_you")
MOST_PART_NAME_CHARS = 40


@dataclass(frozen=True, slots=True)
class JobLayout:
    """Where the parts of a job's page stand, each in one place.

    `top` goes over the whole width, with `left` and `right` under it. The parts
    of each come from the top down. `off` are those taken off the page. The
    headline and what needs you are never among them. `names` holds what you call
    a part, for those you renamed.
    """

    top: tuple[JobPart, ...]
    left: tuple[JobPart, ...]
    right: tuple[JobPart, ...]
    off: tuple[JobPart, ...] = ()
    names: tuple[tuple[JobPart, str], ...] = ()


_PLACES = ("top", "left", "right", "off")


def layout_fields(layout: JobLayout) -> JsonObject:
    """Give the layout as it is saved with its job."""
    return {
        **{place: list(getattr(layout, place)) for place in _PLACES},
        "names": dict(layout.names),
    }


def layout_from_fields(value: Mapping[str, object]) -> JobLayout:
    """Give the layout back from fields that `layout_problem` found nothing wrong in."""
    places = cast(Mapping[str, list[JobPart]], value)
    names = cast(Mapping[JobPart, str], value["names"])
    return JobLayout(
        top=tuple(places["top"]),
        left=tuple(places["left"]),
        right=tuple(places["right"]),
        off=tuple(places["off"]),
        names=tuple(sorted((part, name.strip()) for part, name in names.items())),
    )


def layout_problem(value: object) -> str | None:
    """Say what is wrong with a layout's saved fields, or give None."""
    if not isinstance(value, dict):
        return "layout must be an object"
    given = cast(dict[str, object], value)
    if set(given) != {field.name for field in fields(JobLayout)}:
        return "layout must have top, left, right, off and names"
    lists = [given[place] for place in _PLACES]
    if not all(isinstance(each, list) for each in lists):
        return "each place of a layout must be a list of parts"
    parts = [part for each in cast(list[list[object]], lists) for part in each]
    if len(parts) != len(JOB_PARTS) or any(part not in parts for part in JOB_PARTS):
        return "a layout must have every part of the page in one place"
    if any(part in cast(list[object], given["off"]) for part in STAYING_PARTS):
        return f"{' and '.join(STAYING_PARTS)} can be moved, and not taken off the page"
    return _names_problem(given["names"])


def _names_problem(value: object) -> str | None:
    if not isinstance(value, dict) or not all(
        part in NAMED_PARTS and _is_name(name)
        for part, name in cast(dict[object, object], value).items()
    ):
        return (
            f"only {' and '.join(NAMED_PARTS)} can have a name of yours, of 1 to"
            f" {MOST_PART_NAME_CHARS} characters on one line"
        )
    return None


def _is_name(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value.strip()) <= MOST_PART_NAME_CHARS
        and value.isprintable()
    )
