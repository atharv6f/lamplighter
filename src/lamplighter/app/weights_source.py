"""Where a local model's weights come from, and the folder they are kept in.

A local `[[models]]` entry may name both: `weights_from`, a Hugging Face
repository at one pinned commit and the files to take from it, and
`weights_dir`, the folder under `~/lamplighter-models/weights/` that holds
them. `lamplighter models fetch` reads them. They say where the weights
are, not how the model behaves, so a stored config leaves them out, as it
leaves out where the server is.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

# The two fields, both or neither.
WEIGHTS_PLACE = frozenset({"weights_from", "weights_dir"})
WEIGHTS_FOLDER = "~/lamplighter-models/weights/"
_SOURCE_FIELDS = frozenset({"repo", "revision", "files"})
# A repository's owner and name, as Hugging Face allows them.
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
# A full commit id: a branch name could move to other weights.
_REVISION = re.compile(r"[0-9a-f]{40}")
_PART = re.compile(r"[A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class WeightsSource:
    """A model's weights: where they are fetched from, and where they are kept.

    `repo` is a Hugging Face repository, such as `unsloth/Qwen4-35B-A3B-GGUF`,
    and `revision` the full commit id the files are taken at. `files` are
    their paths in the repository, and each is kept under `folder` by its
    last part. `folder` is written as in the file, starting with
    `~/lamplighter-models/weights/`.
    """

    repo: str
    revision: str
    files: tuple[str, ...]
    folder: str

    def kept_in(self, home: Path) -> Path:
        """Give the folder the weights are kept in, with `~` as `home`."""
        return home / self.folder.removeprefix("~/")


def read_weights_source(where: str, fields: Mapping[str, Any]) -> WeightsSource | None:
    """Read an entry's two weights fields, or None when it has neither.

    Raises ValueError that names the field.
    """
    present = sorted(WEIGHTS_PLACE & fields.keys())
    if not present:
        return None
    missing = sorted(WEIGHTS_PLACE - fields.keys())
    if missing:
        raise ValueError(f"{where}.{missing[0]} is missing beside {where}.{present[0]}")
    source = _table(f"{where}.weights_from", fields["weights_from"])
    repo = _text(f"{where}.weights_from.repo", source["repo"])
    if not is_repo(repo):
        raise ValueError(f"{where}.weights_from.repo must be an owner, a /, and a name")
    revision = _text(f"{where}.weights_from.revision", source["revision"])
    if _REVISION.fullmatch(revision) is None:
        raise ValueError(
            f"{where}.weights_from.revision must be a full commit id, 40 lowercase"
            " hex characters"
        )
    return WeightsSource(
        repo=repo,
        revision=revision,
        files=_files(f"{where}.weights_from.files", source["files"]),
        folder=_folder(f"{where}.weights_dir", fields["weights_dir"]),
    )


def kept_name(path: str) -> str:
    """Give the name a file of the repository is kept under: its last part."""
    return path.rsplit("/", 1)[-1]


def is_repo(text: str) -> bool:
    """Say whether this is an owner and a name, as Hugging Face allows them."""
    return _REPO.fullmatch(text) is not None


def is_plain_path(path: str) -> bool:
    """Say whether a path cannot climb out of the folder it is joined to."""
    # Parts of plain characters, none of them "." or "..".
    return all(
        _PART.fullmatch(part) and part not in (".", "..") for part in path.split("/")
    )


def _table(where: str, value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be a table")
    table = cast(dict[str, Any], value)
    extra = sorted(table.keys() - _SOURCE_FIELDS)
    if extra:
        raise ValueError(f"{where}.{extra[0]} is not a field of it")
    missing = sorted(_SOURCE_FIELDS - table.keys())
    if missing:
        raise ValueError(f"{where}.{missing[0]} is missing")
    return table


def _files(where: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{where} must be a list of at least one path")
    files = tuple(_text(where, one) for one in cast(list[object], value))
    for path in files:
        if not is_plain_path(path):
            raise ValueError(f"{where} holds {path!r}, which is not a plain path")
    # Each file is kept by its last part, so two with one name would
    # write over each other.
    names = [kept_name(path) for path in files]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"{where} names two files kept as {name!r}")
    return files


def _folder(where: str, value: object) -> str:
    text = _text(where, value)
    rest = text.removeprefix(WEIGHTS_FOLDER)
    if rest == text or not is_plain_path(rest):
        raise ValueError(f"{where} must be a folder inside {WEIGHTS_FOLDER}")
    return text


def _text(where: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where} must be text")
    return value
