"""The book's four rows of a screen job: its mark, dataset, fits and test."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.json_value import JsonObject


@dataclass(frozen=True, slots=True)
class ScreenMarkBody:
    """The job fixed before its data is built.

    `job` holds the job file's values, each base's name and folder hash,
    each family file's name, kind, form and SHA-256, and `job_sha256`, the
    hash of the file's bytes. `replaces` names the job this one replaces,
    or is empty, and `why` is your reason, given with `replaces`.
    """

    job: JsonObject
    replaces: str
    why: str


@dataclass(frozen=True, slots=True)
class FamilyRead:
    """A family the test read, by its name and its file's SHA-256."""

    name: str
    file_sha256: str


@dataclass(frozen=True, slots=True)
class ScreenDatasetBody:
    """The dataset built for the job, by its id, and the test data it holds.

    `test_from` and `test_to` are the times of its oldest and newest test
    carrier, and `outside_texts` the SHA-256 of each outside text placed.
    """

    dataset_id: str
    counts: JsonObject
    test_from: str
    test_to: str
    test_families: tuple[FamilyRead, ...]
    outside_sha256: str
    outside_texts: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScreenFitBody:
    """One fit of the job: what it ran with and what it gave.

    The losses are in millionths and `trained_tokens` is the last count
    reported, since the ledger holds no number with a decimal point.
    """

    fit: str
    base: str
    adapter_sha256: str
    settings: JsonObject
    rows: int
    dropped_long: int
    losses_sha256: str
    last_train_loss_micro: int
    last_valid_loss_micro: int
    trained_tokens: int
    ms: int
    peak_memory_mb: int


@dataclass(frozen=True, slots=True)
class ScreenTestBody:
    """The one read of the job's test data, by the fit chosen on valid.

    `valid` holds each fit's and each base's threshold and numbers on
    valid, and `numbers` every number of the pass mark and the reported
    ones.
    """

    chosen: str
    valid: JsonObject
    threshold_ppm: int
    numbers: JsonObject
    pass_mark_met: bool
    adapter_sha256: str
    weights_sha256: str
    yes_token_id: int


@dataclass(frozen=True, slots=True)
class ScreenMarkRow:
    """A screen job's mark. Its experiment is the job's name; it names no config id."""

    kind: Literal["screen_mark"]
    row_id: str
    at: str
    experiment: str
    config_ids: tuple[str, ...]
    code_revision: str
    body: ScreenMarkBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class ScreenDatasetRow:
    """A screen job's dataset."""

    kind: Literal["screen_dataset"]
    row_id: str
    at: str
    experiment: str
    config_ids: tuple[str, ...]
    code_revision: str
    body: ScreenDatasetBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class ScreenFitRow:
    """One fit of a screen job."""

    kind: Literal["screen_fit"]
    row_id: str
    at: str
    experiment: str
    config_ids: tuple[str, ...]
    code_revision: str
    body: ScreenFitBody
    v: int = 1


@dataclass(frozen=True, slots=True)
class ScreenTestRow:
    """A screen job's test."""

    kind: Literal["screen_test"]
    row_id: str
    at: str
    experiment: str
    config_ids: tuple[str, ...]
    code_revision: str
    body: ScreenTestBody
    v: int = 1


type ScreenRow = ScreenMarkRow | ScreenDatasetRow | ScreenFitRow | ScreenTestRow
# The screen rows' classes, for isinstance, which cannot take a type alias.
SCREEN_ROWS = (ScreenMarkRow, ScreenDatasetRow, ScreenFitRow, ScreenTestRow)
