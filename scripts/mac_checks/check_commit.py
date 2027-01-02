"""Checks one commit: each check it asked for, one after another, in one copy."""

import shutil
import subprocess
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path

from scripts.mac_checks.checks import CHECKS
from scripts.mac_checks.code_copy import (
    GitRefused,
    branch_point,
    changed_files,
    make_copy,
    new_files,
)
from scripts.mac_checks.drawn_before import Before, NoComparison, issues, judged
from scripts.mac_checks.one_command import Clocks, Ended, environment, run_command
from scripts.mac_checks.waiting_line import Request

# Homebrew's Python links Homebrew's SQLite. The one uv downloads links an
# older SQLite than the store takes.
PYTHON = "/opt/homebrew/opt/python@3.13/bin/python3.13"
# Keeps an idle Mac awake while a check runs, and no longer. Shutting the lid
# still puts it to sleep.
STAY_AWAKE = ("caffeinate", "-i")
LSREGISTER = (
    "/System/Library/Frameworks/CoreServices.framework/Frameworks"
    "/LaunchServices.framework/Support/lsregister"
)
# How often a check that failed is run again because the Mac slept in it.
TRIES = 3


def check_commit(
    request: Request,
    clone: Path,
    copy: Path,
    output: Path,
    given: Mapping[str, str],
    clocks: Clocks,
) -> dict[str, Ended]:
    """Run the checks the request names, and give how each ended.

    The first starts from the commit's own files alone, and each later one
    may use what the ones before it built from them. What a check printed is
    kept under the output folder, and so are the pictures it drew that are
    not as the saved ones.
    """
    pictures = output / "pictures"
    pictures.mkdir(parents=True, exist_ok=True)

    def start_clean() -> None:
        # Also here, for a run that was killed before it could do it.
        forget_built_apps(copy)
        make_copy(clone, copy, request.commit)

    ended: dict[str, Ended] = {}
    try:
        start_clean()
        for name in request.checks:
            printed = output / f"{name}.txt"
            run = partial(_run, name, request, copy, pictures, printed, given, clocks)
            ended[name] = run_until_awake(run, start_clean)
            _keep_new_pictures(copy, pictures / "new")
            if name == "pictures":
                draw = partial(_draw_before, request, clone, output, given, clocks)
                ended[name] = judged(ended[name], printed, pictures, draw)
    except (GitRefused, OSError) as error:
        # This commit's end, and not the queue's: the next may be fine.
        for name in request.checks:
            ended.setdefault(name, Ended(f"could not run: {error}", 0, 0))
    finally:
        forget_built_apps(copy)
    return ended


def _run(
    name: str,
    request: Request,
    copy: Path,
    pictures: Path,
    printed: Path,
    given: Mapping[str, str],
    clocks: Clocks,
) -> Ended:
    check = CHECKS[name]
    added = {
        "UV_PYTHON": PYTHON,
        "SNAPSHOT_ARTIFACTS": str(pictures / "differing"),
        "SCREEN_TESTS": " ".join(request.screen_tests),
    }
    return run_command(
        (*STAY_AWAKE, *check.command),
        copy / check.folder,
        check.minutes * 60,
        environment(given, added),
        printed,
        clocks,
    )


def _draw_before(
    request: Request,
    clone: Path,
    output: Path,
    given: Mapping[str, str],
    clocks: Clocks,
) -> Before | NoComparison:
    """Draw the gallery at the commit's branch point.

    In a copy of its own, so what the commit's own checks built stays. What
    goes wrong here is not the commit's doing, so it is given back as the
    reason, and the commit's next check goes on.
    """
    folder = output / "before"
    copy = folder / "copy"
    printed = folder / "pictures.txt"
    try:
        point = branch_point(clone, request.commit)
        if point == request.commit:
            return NoComparison("`next` holds this commit already")
        folder.mkdir(exist_ok=True)
        start_clean = partial(make_copy, clone, copy, point)
        start_clean()
        run = partial(_run, "pictures", request, copy, folder, printed, given, clocks)
        ended = run_until_awake(run, start_clean)
        if ended.outcome != "passed" and issues(printed) is None:
            return NoComparison(f"the branch point's drawing broke, see {printed}")
        saved = changed_files(clone, point, request.commit, "mac/Gallery/*.png")
        return Before(
            folder / "differing", frozenset(Path(name).name for name in saved)
        )
    except (GitRefused, OSError) as error:
        return NoComparison(str(error))
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def run_until_awake(run: Callable[[], Ended], start_clean: Callable[[], None]) -> Ended:
    """Run a check again when it failed and the Mac slept in it.

    Many tests wait on a real clock, so a sleep fails them with nothing
    wrong in the code. Each new try starts clean: a picture that a failed
    try drew would pass as the saved one. The last try's end stands, with
    its sleep.
    """
    ended = run()
    for _ in range(TRIES - 1):
        if ended.outcome == "passed" or not ended.slept_seconds:
            break
        start_clean()
        ended = run()
    return ended


def _keep_new_pictures(copy: Path, folder: Path) -> None:
    """Keep the pictures the gallery drew because none was saved."""
    for picture in new_files(copy, "mac/Gallery/*.png"):
        kept = folder / picture.relative_to(copy / "mac" / "Gallery")
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(picture, kept)


def forget_built_apps(copy: Path) -> None:
    """Take the apps a check built out of macOS's list of apps.

    macOS lists every app it sees, and may open any copy of one for a
    notification's click. The copy built here must never be opened in place
    of the owner's own.
    """
    build = copy / "mac" / "build"
    # A commit could hold a link here, to a folder of apps that are not its own.
    if not build.resolve().is_relative_to(copy.resolve()):
        return
    for app in build.rglob("*.app"):
        # A framework links to the app it holds. The app itself is met too.
        if app.is_symlink():
            continue
        subprocess.run([LSREGISTER, "-u", str(app)], check=False, capture_output=True)
        shutil.rmtree(app)
