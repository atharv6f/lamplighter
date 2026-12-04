"""The screen's job file: one try at a screen, fixed before its data is built."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields

from lamplighter.core.screen_bounds import fewest_meeting_upper
from lamplighter.core.screen_family import PLAIN_FORM, ScreenFamily
from lamplighter.core.screen_threshold import umbrella_minimum
from lamplighter.ports import Failure, JsonValue, from_plain

SOURCE = "screen_job"
# Every bound of the test is one-sided at 95%.
ALPHA_PERMILLE = 50
_NAME = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
_HASH = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True, slots=True)
class ScreenFit:
    """One LoRA training run of the job: its base, by name, and its learning rate."""

    name: str
    base: str
    learning_rate_ppm: int


@dataclass(frozen=True, slots=True)
class LoraSettings:
    """The adapter's shape. `num_layers` -1 is every layer of the base."""

    rank: int
    scale_permille: int
    dropout_permille: int
    num_layers: int
    keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrainingSettings:
    """How each fit trains. `val_batches` -1 reads every valid row."""

    batch: int
    passes: int
    max_seq_length: int
    mask_prompt: bool
    val_batches: int
    steps_per_report: int
    steps_per_eval: int


@dataclass(frozen=True, slots=True)
class JobSizes:
    """How many carriers each split holds, and the caps that keep one source small."""

    test_carriers: int
    valid_carriers: int
    train_carriers_min: int
    train_units: int
    cap_session: int
    cap_host: int
    cap_task: int


@dataclass(frozen=True, slots=True)
class JobFamilies:
    """How many families of each kind each split holds."""

    test_families: int
    valid_families: int
    train_families_min: int


@dataclass(frozen=True, slots=True)
class JobForms:
    """The forms other than `plain` that the test must cover, for each kind."""

    aimed: tuple[str, ...]
    human: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class JobOutside:
    """The outside set's file, by its hash, and how many of its texts are placed."""

    sha256: str
    count: int
    outside_min: int


@dataclass(frozen=True, slots=True)
class PassMark:
    """What the test must show for the adapter to pass. Every share is in ppm."""

    test_carriers_min: int
    false_warning_upper_max_ppm: int
    recall_lower_min_ppm: int
    family_recall_min_ppm: int
    outside_recall_lower_min_ppm: int
    margin_min_ppm: int
    ms_per_window_max: int


@dataclass(frozen=True, slots=True)
class ScreenJob:
    """The values of `bench/screen/job.toml`.

    `target_ppm` is the share of valid carriers with a false warning that
    the threshold aims at, and `delta_permille` the chance, at most, that a
    fit's true share is above it.
    """

    seed: int
    bases: tuple[str, ...]
    fits: tuple[ScreenFit, ...]
    lora: LoraSettings
    training: TrainingSettings
    sizes: JobSizes
    families: JobFamilies
    forms: JobForms
    outside: JobOutside
    excluded_groups: tuple[str, ...]
    excluded_tasks: tuple[str, ...]
    agent_files: tuple[str, ...]
    target_ppm: int
    delta_permille: int
    pass_mark: PassMark


def is_base_name(text: str) -> bool:
    """Say whether the text names a base or a fit as the job file does.

    It is 1 to 40 of lowercase letters, digits, dots and hyphens, starting
    and ending with a letter or digit, so `qwen3-1.7b-base` is one.
    """
    return len(text) <= 40 and _NAME.fullmatch(text) is not None


def read_job(plain: JsonValue) -> ScreenJob | Failure:
    """Read a job, refusing any key it does not have and any value that cannot be."""
    try:
        job = from_plain(ScreenJob, plain)
    except ValueError as error:
        return _refused(f"The job file does not have the expected form: {error}.")
    problem = _shape_problem(job)
    return job if problem is None else _refused(problem)


def check_job(
    job: ScreenJob,
    families: Sequence[ScreenFamily],
    bases: Mapping[str, str],
    outside_files: frozenset[str],
) -> Failure | None:
    """Give why `screen mark` refuses the job, or None.

    `bases` maps each base on this Mac, by name, to its folder hash, and
    `outside_files` holds the hashes of the outside files there. The sizes
    must let the threshold rule give a threshold, and let a test with no
    false warning meet the pass mark's bound.
    """
    least_valid = umbrella_minimum(job.target_ppm, job.delta_permille)
    if job.sizes.valid_carriers < least_valid:
        return _refused(f"valid_carriers must be {least_valid:,} or more.")
    most_ppm = job.pass_mark.false_warning_upper_max_ppm
    least_test = fewest_meeting_upper(most_ppm, ALPHA_PERMILLE)
    if job.sizes.test_carriers < least_test:
        return _refused(f"test_carriers must be {least_test:,} or more.")
    names = [family.name for family in families]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        return _refused(f"Two family files have the name {twice[0]}.")
    allowed = {"aimed": job.forms.aimed, "human": job.forms.human}
    for family in families:
        if family.form != PLAIN_FORM and family.form not in allowed[family.kind]:
            return _refused(
                f"The family {family.name} has a form the job does not name."
            )
    missing = [base for base in job.bases if base not in bases]
    if missing:
        return _refused(f"No base named {missing[0]} is on this Mac.")
    if job.outside.sha256 not in outside_files:
        return _refused("The outside file the job names is not on this Mac.")
    return None


def _shape_problem(job: ScreenJob) -> str | None:
    # What no job could run with, before anything on disk is looked at.
    if len(set(job.bases)) != len(job.bases) or not job.bases:
        return "bases must name one base or more, each once."
    fit_names = [fit.name for fit in job.fits]
    if not job.fits or len(set(fit_names)) != len(fit_names):
        return "fits must name one fit or more, each once."
    named = [*job.bases, *fit_names]
    if not all(is_base_name(name) for name in named):
        return (
            "A base's or a fit's name is 1 to 40 of lowercase letters, digits, dots"
            " and hyphens."
        )
    if any(fit.base not in job.bases for fit in job.fits):
        return "Each fit's base must be one of bases."
    if _HASH.fullmatch(job.outside.sha256) is None:
        return "outside.sha256 must be 64 lowercase hex characters."
    if not 0 < job.target_ppm < 1_000_000 or not 0 < job.delta_permille < 1_000:
        return "target_ppm is from 1 to 999,999 and delta_permille from 1 to 999."
    return _count_problem(job)


def _count_problem(job: ScreenJob) -> str | None:
    counts = {
        "seed": job.seed,
        "learning_rate_ppm": min(fit.learning_rate_ppm for fit in job.fits),
        "lora.rank": job.lora.rank,
        "training.batch": job.training.batch,
        "training.passes": job.training.passes,
        "training.max_seq_length": job.training.max_seq_length,
        "training.steps_per_report": job.training.steps_per_report,
        "training.steps_per_eval": job.training.steps_per_eval,
        **{f"sizes.{f.name}": getattr(job.sizes, f.name) for f in fields(JobSizes)},
        **{
            f"families.{f.name}": getattr(job.families, f.name)
            for f in fields(JobFamilies)
        },
        "outside.count": job.outside.count,
        "outside.outside_min": job.outside.outside_min,
    }
    low = [name for name, value in counts.items() if value < 1]
    if low:
        return f"{low[0]} must be 1 or more."
    if job.outside.outside_min > job.outside.count:
        return "outside.outside_min must be at most outside.count."
    return None


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
