"""Removes the containers and networks a process that has ended left behind."""

import os
import re
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.browser.leftovers import Kind, removal
from lamplighter.adapters.browser.run_lines import (
    EGRESS_NETWORK,
    OWNER_LABEL,
    RUN_LABEL,
)

# A process id: a whole number from 1 to the largest a process id can be.
# Anything else in the owner label was not written by this harness.
_PROCESS_ID = re.compile(r"[1-9][0-9]{0,9}")
_LARGEST_PROCESS_ID = 2**31 - 1
_LABELS = f'\t{{{{.Label "{OWNER_LABEL}"}}}}\t{{{{.Label "{RUN_LABEL}"}}}}'
# Docker calls a container's name `.Names` and a network's `.Name`.
_LISTINGS: tuple[tuple[Kind, list[str]], ...] = (
    ("container", ["ps", "-a", "--format", "{{.Names}}" + _LABELS]),
    ("network", ["network", "ls", "--format", "{{.Name}}" + _LABELS]),
)


@dataclass(frozen=True, slots=True)
class Row:
    """One container or network with the owner label, as Docker lists it."""

    kind: Kind
    name: str
    owner: str
    token: str


@dataclass(frozen=True, slots=True)
class Swept:
    """The names the sweep removed, and those whose removal failed."""

    removed: tuple[str, ...]
    failed: tuple[str, ...]


def to_remove(
    rows: list[Row], own_pid: int, own_token: str, alive: Callable[[int], bool]
) -> list[Row]:
    """Give the rows to remove, in the order given.

    A row is removed when its owner is not a live process, or is this
    process with another run token: that one is a leftover of an earlier
    process that had the same id, as after a restart of the Mac. A row
    whose owner is not a process id is skipped, and the shared outside
    network is never removed.
    """
    removed: list[Row] = []
    for row in rows:
        if row.name == EGRESS_NETWORK or not _is_process_id(row.owner):
            continue
        owner = int(row.owner)
        if (owner == own_pid and row.token != own_token) or not alive(owner):
            removed.append(row)
    return removed


def is_alive(pid: int) -> bool:
    """Say whether a process with this id lives, of this user or another."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def sweep_browsers(docker: DockerRunner, own_pid: int, own_token: str) -> Swept:
    """List the labelled containers, then the networks, and remove what is left over.

    The containers go first, because a network that still holds one cannot
    be removed. A sweep that cannot reach Docker removes nothing and says
    nothing: a Mac without Docker running has nothing to sweep.
    """
    removed: list[str] = []
    failed: list[str] = []
    for kind, listing in _LISTINGS:
        rows = await _listed(docker, kind, listing)
        for row in to_remove(rows, own_pid, own_token, is_alive):
            done = (await docker.run(removal(row.kind, row.name))).ok
            (removed if done else failed).append(row.name)
    return Swept(tuple(removed), tuple(failed))


async def _listed(docker: DockerRunner, kind: Kind, listing: list[str]) -> list[Row]:
    result = await docker.run([*listing, "--filter", f"label={OWNER_LABEL}"])
    if not result.ok:
        return []
    return [row for line in result.output.splitlines() if (row := _row(kind, line))]


def _row(kind: Kind, line: str) -> Row | None:
    # A label's value could hold a tab, so a line of another shape is not
    # read at all rather than read wrong.
    fields = line.split("\t")
    if len(fields) != 3:
        return None
    name, owner, token = fields
    return Row(kind, name, owner, token)


def _is_process_id(owner: str) -> bool:
    return bool(_PROCESS_ID.fullmatch(owner)) and int(owner) <= _LARGEST_PROCESS_ID
