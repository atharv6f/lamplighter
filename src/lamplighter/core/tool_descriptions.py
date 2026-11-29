"""Puts a config's own tool descriptions in place of the ones the code gives."""

import dataclasses
from collections.abc import Mapping, Sequence

from lamplighter.ports import ToolEntry


def described(
    entries: Sequence[ToolEntry], descriptions: Mapping[str, str]
) -> tuple[ToolEntry, ...]:
    """Give the entries, each with its config's description when it has one.

    A description for a tool that is not listed is left out: the code may
    no longer have that tool, and a stored config must still be usable.
    """
    return tuple(
        dataclasses.replace(
            entry,
            spec=dataclasses.replace(
                entry.spec, description=descriptions[entry.spec.name]
            ),
        )
        if entry.spec.name in descriptions
        else entry
        for entry in entries
    )
