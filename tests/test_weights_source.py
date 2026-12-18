import re
from typing import Any

import pytest

from lamplighter.app.weights_source import (
    WeightsSource,
    kept_name,
    read_weights_source,
)

REVISION = "a" * 40
FOLDER = "~/lamplighter-models/weights/made-up-model"


def fields(**changed: Any) -> dict[str, Any]:
    source = {
        "repo": "made-up/made-up-model-GGUF",
        "revision": REVISION,
        "files": ["Q4/made-up-00001-of-00002.gguf", "Q4/made-up-00002-of-00002.gguf"],
    }
    table: dict[str, Any] = {"weights_from": source, "weights_dir": FOLDER}
    for name, value in changed.items():
        if name in source:
            source[name] = value
        else:
            table[name] = value
    return table


def refused(table: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        read_weights_source("models[1]", table)


def test_an_entry_with_both_fields_gives_where_its_weights_come_from() -> None:
    assert read_weights_source("models[1]", fields()) == WeightsSource(
        repo="made-up/made-up-model-GGUF",
        revision=REVISION,
        files=("Q4/made-up-00001-of-00002.gguf", "Q4/made-up-00002-of-00002.gguf"),
        folder=FOLDER,
    )


def test_an_entry_with_neither_field_gives_none() -> None:
    assert read_weights_source("models[1]", {"name": "local"}) is None


@pytest.mark.parametrize("field", ["weights_from", "weights_dir"])
def test_one_field_without_the_other_is_refused(field: str) -> None:
    table = fields()
    del table[field]
    refused(table, rf"models\[1\]\.{field} is missing beside")


def test_a_revision_that_is_not_a_full_commit_id_is_refused() -> None:
    # A branch name could move to other weights after the hash was written.
    for revision in ("main", "a" * 39, "A" * 40):
        refused(fields(revision=revision), r"revision must be a full commit id")


def test_a_repository_without_its_owner_is_refused() -> None:
    for repo in ("made-up-model", "made-up/", "/made-up", "a/b/c", "a b/c"):
        refused(fields(repo=repo), r"repo must be an owner, a /, and a name")


@pytest.mark.parametrize(
    "path", ["../escape.gguf", "Q4/../x.gguf", "./x.gguf", "/x.gguf", "x y.gguf", ""]
)
def test_a_file_path_that_could_leave_the_folder_is_refused(path: str) -> None:
    refused(fields(files=[path]), r"which is not a plain path")


def test_no_files_is_refused() -> None:
    refused(fields(files=[]), r"files must be a list of at least one path")
    refused(fields(files="x.gguf"), r"files must be a list of at least one path")


def test_two_files_kept_under_one_name_are_refused() -> None:
    refused(fields(files=["a/x.gguf", "b/x.gguf"]), r"two files kept as 'x.gguf'")


@pytest.mark.parametrize(
    "folder",
    [
        "~/lamplighter-models/weights/",
        "~/lamplighter-models/weights/../llama",
        "~/lamplighter-models/llama",
        "/tmp/weights",
        "made-up/weights",
    ],
)
def test_a_weights_folder_outside_the_weights_folder_is_refused(folder: str) -> None:
    refused(fields(weights_dir=folder), re.escape("must be a folder inside"))


def test_a_source_with_another_field_or_one_missing_is_refused() -> None:
    table = fields()
    table["weights_from"]["branch"] = "main"
    refused(table, r"weights_from\.branch is not a field of it")
    table = fields()
    del table["weights_from"]["revision"]
    refused(table, r"weights_from\.revision is missing")
    refused(fields(weights_from="made-up"), r"weights_from must be a table")


def test_a_file_is_kept_under_its_last_part() -> None:
    assert kept_name("Q4/made-up.gguf") == "made-up.gguf"
    assert kept_name("made-up.gguf") == "made-up.gguf"
