"""The `screen` commands: the screen's env and its files, kept under its own lock."""

import argparse
import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.base_add import BaseParts, BaseRequest, add_base
from lamplighter.app.outside_file import add_outside
from lamplighter.app.screen_adapters import (
    KeptAdapter,
    print_adapters,
    print_adapters_json,
)
from lamplighter.app.screen_dataset_job import DatasetParts, build_job_dataset
from lamplighter.app.screen_env import RunUv, make_env
from lamplighter.app.screen_fit import FitParts, fit_job
from lamplighter.app.screen_fit_check import CheckParts, fit_check
from lamplighter.app.screen_fit_run import RunParts
from lamplighter.app.screen_forget import ForgetParts, forget_adapter
from lamplighter.app.screen_mark import MarkParts, MarkRequest, mark_job
from lamplighter.app.screen_python import RunPython
from lamplighter.app.screen_survey import SurveyParts, survey
from lamplighter.app.screen_test import ScreenTestParts, run_screen_test
from lamplighter.app.served_screens import Screens, agent_line
from lamplighter.app.server_check import check_server
from lamplighter.app.single_instance import lock_store
from lamplighter.core import Serving
from lamplighter.ports import Clock, Failure

BUSY = "Another screen command is running."

# Opens what the survey reads, and gives it with what closes them.
type OpenSurvey = Callable[[], tuple[SurveyParts, Callable[[], None]] | Failure]
# Opens the bench's ledger and the rest a mark takes.
type OpenMark = Callable[[], MarkParts | Failure]
# Opens what a dataset build reads, and gives it with what closes them.
type OpenDataset = Callable[[], tuple[DatasetParts, Callable[[], None]] | Failure]
# Opens the bench's ledger and the rest a fit takes.
type OpenFit = Callable[[], FitParts | Failure]
# Opens the bench's ledger and the rest a test takes.
type OpenTest = Callable[[], ScreenTestParts | Failure]
# Opens the rollout, the configs and the bench's ledger a forget reads.
type OpenForget = Callable[[], ForgetParts | Failure]
# Gives the active config's screen and the candidate's in rollout.
type ReadScreens = Callable[[], Screens | Failure]
# Gives each kept adapter, with its test and its newest decision.
type ReadAdapters = Callable[[], tuple[KeptAdapter, ...] | Failure]
# Sweeps the screen's datasets against your store.
type Sweep = Callable[[], Failure | None]


@dataclass(frozen=True, slots=True)
class ScreenParts:
    """What the `screen` commands work with.

    `home` is the screen's folder, with `~` written out, and `user_home`
    your home folder. `repo` is the checkout, which holds the env's lock.
    `path` is the search path uv is run with. `open_survey` is called
    only by `screen survey`, since it opens your store and reads the
    Keychain's secrets for the scan, and `open_dataset` only by `screen
    dataset`, for the same reason. `open_mark`, `open_fit` and
    `open_test` are called only by `screen mark`, `screen fit` and
    `screen test`, since they read the bench's settings, and
    `read_screens` and `open_forget` only by `screen field` and `screen
    forget`, since they read your store's configs. `read_adapters` is
    called only by `screen adapters`, since it reads the bench's ledger.
    """

    home: Path
    user_home: str
    repo: Path
    path: str
    run_uv: RunUv
    run_python: RunPython
    open_survey: OpenSurvey
    open_mark: OpenMark
    open_dataset: OpenDataset
    open_fit: OpenFit
    open_test: OpenTest
    read_screens: ReadScreens
    open_forget: OpenForget
    read_adapters: ReadAdapters
    sweep: Sweep
    clock: Clock
    out: TextIO
    errors: TextIO


def add_screen_parts(screen: argparse.ArgumentParser) -> None:
    """Add the `screen` commands' words to the parser."""
    actions = screen.add_subparsers(dest="action", required=True)
    looked = actions.add_parser(
        "survey", help="count your log's tainting results, and time each base"
    )
    looked.add_argument("--days", type=_days, default=30)
    mark = actions.add_parser("mark", help="fix a job's values in the bench's ledger")
    mark.add_argument("job")
    mark.add_argument("--replaces", default="")
    mark.add_argument("--why", default="")
    dataset = actions.add_parser("dataset", help="build a marked job's dataset")
    dataset.add_argument("job")
    fit = actions.add_parser("fit", help="train each fit of a job with a dataset")
    fit.add_argument("job")
    tested = actions.add_parser(
        "test", help="choose a job's fit on valid, and read its test data once"
    )
    tested.add_argument("job")
    fit_check = actions.add_parser(
        "fit-check", help="train the job file's first fit on a made-up dataset"
    )
    fit_check.add_argument("dataset", type=Path)
    actions.add_parser("env", help="make the screen's Python from the lock")
    outside = actions.add_parser("outside", help="keep the outside set's file")
    steps = outside.add_subparsers(dest="step", required=True)
    added = steps.add_parser("add", help="copy the file in, named by its hash")
    added.add_argument("file", type=Path)
    base = actions.add_parser("base", help="add a base the screen is trained from")
    base_steps = base.add_subparsers(dest="step", required=True)
    base_add = base_steps.add_parser("add", help="download, convert and check one")
    base_add.add_argument("name")
    base_add.add_argument("--repo", required=True)
    base_add.add_argument("--revision", required=True)
    forget = actions.add_parser(
        "forget", help="remove an adapter no config in use and no untested job needs"
    )
    forget.add_argument("adapter")
    field = actions.add_parser(
        "field", help="print the line a service's screen server starts with, or off"
    )
    field.add_argument(
        "--for", dest="serving", choices=("active", "candidate"), required=True
    )
    adapters = actions.add_parser(
        "adapters", help="list each kept adapter, its test and its newest decision"
    )
    adapters.add_argument("--json", action="store_true", help="one JSON object a line")
    check = actions.add_parser(
        "check-server", help="check a screen server's base and adapter, for its script"
    )
    for word in ("port", "weights", "adapter", "concurrency"):
        check.add_argument(word)


def screen_command(args: argparse.Namespace, parts: ScreenParts) -> int:
    """Run one `screen` command, holding the screen's lock, and give its exit code.

    Each command that takes the lock sweeps the datasets first, so none
    reads or trains on a dataset that holds a session you deleted or made
    kept here since; a sweep that fails stops the command. The lock is held
    for the whole command, so two commands never share
    the training server's port or remove each other's files. It is let go
    once the process and every script it started have ended, however they
    end. `check-server` takes no lock: it only reads, and a server the
    service's agents start must not wait on a fit that holds the lock for
    hours. A sweep that deletes under it renames first, so it reads a whole
    folder or none. Nor does `mark`, which only
    reads the screen's folder and appends to the ledger, as the bench's
    own commands do. Nor does `field`, which a service agent's script
    runs and which changes nothing; it runs no sweep either, so a sweep
    that fails never keeps a screen server down. Nor does `adapters`,
    which only reads, so it answers while a fit runs.
    """
    if args.action == "mark":
        return _marked(args, parts)
    if args.action == "field":
        return _fielded(args.serving, parts)
    if args.action == "adapters":
        return _listed(args.json, parts)
    if args.action == "check-server":
        return _printed_failure(
            check_server(
                parts.home, args.port, args.weights, args.adapter, args.concurrency
            ),
            parts.errors,
        )
    held = lock_store(parts.home)
    if held is None:
        print(BUSY, file=parts.errors)
        return 1
    # Every script the command starts holds the lock too, so a training
    # left running by a kill of this command keeps the next one out
    # until it ends, rather than writing into that one's folders.
    os.set_inheritable(held, True)
    try:
        swept = parts.sweep()
        if swept is not None:
            return _printed_failure(swept, parts.errors)
        return _locked_command(args, parts)
    finally:
        os.close(held)


def _locked_command(args: argparse.Namespace, parts: ScreenParts) -> int:
    if args.action == "env":
        return make_env(
            parts.repo / "models" / "screen",
            parts.home / "env",
            parts.user_home,
            parts.path,
            parts.run_uv,
        )
    if args.action == "base":
        return _base_added(args, parts)
    if args.action == "survey":
        return _surveyed(args.days, parts)
    if args.action == "dataset":
        return _dataset_built(args.job, parts)
    if args.action == "fit":
        return _fitted(args.job, parts)
    if args.action == "fit-check":
        return _fit_checked(args.dataset, parts)
    if args.action == "test":
        return _tested(args.job, parts)
    if args.action == "forget":
        return _forgotten(args.adapter, parts)
    added = add_outside(args.file, parts.home / "outside")
    if isinstance(added, Failure):
        return _printed_failure(added, parts.errors)
    print(added, file=parts.out)
    return 0


def _forgotten(adapter: str, parts: ScreenParts) -> int:
    opened = parts.open_forget()
    if isinstance(opened, Failure):
        return _printed_failure(opened, parts.errors)
    return _printed_failure(asyncio.run(forget_adapter(adapter, opened)), parts.errors)


def _fielded(serving: Serving, parts: ScreenParts) -> int:
    screens = parts.read_screens()
    line = screens if isinstance(screens, Failure) else agent_line(serving, screens)
    if isinstance(line, Failure):
        return _printed_failure(line, parts.errors)
    print(line, file=parts.out)
    return 0


def _listed(as_json: bool, parts: ScreenParts) -> int:
    adapters = parts.read_adapters()
    if isinstance(adapters, Failure):
        return _printed_failure(adapters, parts.errors)
    shown = print_adapters_json if as_json else print_adapters
    shown(adapters, parts.out)
    return 0


def _base_added(args: argparse.Namespace, parts: ScreenParts) -> int:
    base_parts = BaseParts(
        home=parts.home,
        scripts=parts.repo / "models" / "screen",
        user_home=parts.user_home,
        run_python=parts.run_python,
    )
    added = add_base(BaseRequest(args.name, args.repo, args.revision), base_parts)
    if isinstance(added, Failure):
        return _printed_failure(added, parts.errors)
    print(added, file=parts.out)
    return 0


def _marked(args: argparse.Namespace, parts: ScreenParts) -> int:
    opened = parts.open_mark()
    if isinstance(opened, Failure):
        return _printed_failure(opened, parts.errors)
    request = MarkRequest(args.job, args.replaces, args.why)
    return _printed_failure(asyncio.run(mark_job(request, opened)), parts.errors)


def _fitted(job: str, parts: ScreenParts) -> int:
    opened = parts.open_fit()
    if isinstance(opened, Failure):
        return _printed_failure(opened, parts.errors)
    return _printed_failure(asyncio.run(fit_job(job, opened)), parts.errors)


def _tested(job: str, parts: ScreenParts) -> int:
    opened = parts.open_test()
    if isinstance(opened, Failure):
        return _printed_failure(opened, parts.errors)
    return _printed_failure(asyncio.run(run_screen_test(job, opened)), parts.errors)


def _fit_checked(dataset: Path, parts: ScreenParts) -> int:
    run = RunParts(
        home=parts.home,
        scripts=parts.repo / "models" / "screen",
        user_home=parts.user_home,
        run_python=parts.run_python,
        clock=parts.clock,
    )
    job_file = parts.repo / "bench" / "screen" / "job.toml"
    checked = fit_check(dataset, CheckParts(run, job_file, parts.out))
    return _printed_failure(checked, parts.errors)


def _dataset_built(job: str, parts: ScreenParts) -> int:
    opened = parts.open_dataset()
    if isinstance(opened, Failure):
        return _printed_failure(opened, parts.errors)
    dataset_parts, close = opened
    try:
        built = asyncio.run(build_job_dataset(job, dataset_parts))
    finally:
        close()
    return _printed_failure(built, parts.errors)


def _surveyed(days: int, parts: ScreenParts) -> int:
    opened = parts.open_survey()
    if isinstance(opened, Failure):
        return _printed_failure(opened, parts.errors)
    survey_parts, close = opened
    try:
        return _printed_failure(asyncio.run(survey(days, survey_parts)), parts.errors)
    finally:
        close()


def _days(text: str) -> int:
    # A whole number of days from 1, so the survey counts at least today.
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("the days are a whole number from 1")
    return int(text)


def _printed_failure(failure: Failure | None, errors: TextIO) -> int:
    if failure is None:
        return 0
    print(failure.message, file=errors)
    return 1
