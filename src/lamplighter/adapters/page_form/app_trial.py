"""A page tried in the app, and what the app says of it, read with no trust."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast, get_args

from lamplighter.ports import (
    Failure,
    PageFault,
    PageFaultKind,
    page_error_name,
)

_KINDS = get_args(PageFaultKind.__value__)
# A page in a loop fails over and over. The first few say what is wrong.
MOST_FAULTS = 10


@dataclass(frozen=True)
class AppPageTrial:
    """Tries pages in the app.

    `measured` waits for the JSON the app sends for one version of an
    artifact, or gives why there is none.
    """

    measured: Callable[[str, int, str | None], Awaitable[str | Failure]]

    async def try_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> tuple[PageFault, ...] | Failure:
        """Give what went wrong while the page opened."""
        found = await self.measured(artifact_id, version, tab)
        return found if isinstance(found, Failure) else faults_of(found)


def faults_of(told: str) -> tuple[PageFault, ...] | Failure:
    """Give the faults the app told, each once, or a Failure when it told none."""
    try:
        value: object = json.loads(told)
    except (ValueError, RecursionError):
        value = None
    if not isinstance(value, list):
        return _unreadable()
    faults: list[PageFault] = []
    for each in cast("list[object]", value):
        fault = _fault(each)
        if fault is None:
            return _unreadable()
        if fault not in faults:
            faults.append(fault)
    return tuple(faults[:MOST_FAULTS])


def _fault(value: object) -> PageFault | None:
    if not isinstance(value, dict):
        return None
    held = cast("dict[str, object]", value)
    kind, line = held.get("kind"), held.get("line")
    if kind not in _KINDS:
        return None
    return PageFault(
        cast(PageFaultKind, kind),
        line if type(line) is int and line > 0 else None,
        page_error_name(held.get("error")),
    )


def _unreadable() -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message="The app gave no usable answer about the page.",
        source="page_trial",
    )
