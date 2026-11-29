"""Each workspace adapter the contract tests run on, built over the made-up repos."""

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryWorkspace, MadeUpRepo
from lamplighter.ports import Workspace


@dataclass(frozen=True, slots=True)
class WorkspaceKind:
    """One adapter, and how to read back each source it copies from.

    `source_hash` hashes everything a create could change in a source:
    for a real repository its files, index and `.git`.
    """

    workspace: Workspace
    source_hash: Callable[[str], str]


def _in_memory(root: Path, repos: Mapping[str, MadeUpRepo]) -> WorkspaceKind:
    def source_hash(name: str) -> str:
        digest = hashlib.sha256()
        for branch, files in sorted(repos[name].branches.items()):
            for path, data in sorted(files.items()):
                digest.update(f"{branch}\0{path}\0".encode() + data)
        return digest.hexdigest()

    return WorkspaceKind(InMemoryWorkspace(root, repos), source_hash)


KINDS: dict[str, Callable[[Path, Mapping[str, MadeUpRepo]], WorkspaceKind]] = {
    "in_memory": _in_memory,
}
