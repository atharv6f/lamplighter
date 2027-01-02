"""Says which of CI's jobs a run needs, from the files a pull request changes.

GitHub's `changes` job runs it first:

    uv run --no-project python scripts/jobs_needed.py <event> <base> <elsewhere>

It prints one line for each job below, `<job>=yes` or `<job>=no`, to the
file named by `GITHUB_OUTPUT` and to the terminal. The workflow skips a
job only on a `no`.

`<elsewhere>` names what else checks the pull request, as
`scripts/checked_elsewhere.py` found it: the run on `next`, or the pull
requests stacked on this one. It is empty when nothing does. With any
named, every job gets `no`.

A pull request needs a job when a file it changes can change what the job
finds. One whose base is `next` is judged by the files changed since it
left `next`. Any other is judged by those changed since it left `main`,
whatever branch it is opened against, so the top of a stack of pull
requests runs every job any of the stack needs. A stack that will go to
`next` then runs more jobs than it needs, and never too few. Any other
event, such as a push to `main` or `next`, gets `yes` for every job.

Each rule names the files known to leave a job alone. A file no rule
knows makes the job run, so a wrong guess costs time and never hides a
failure. Two jobs have the other form of rule and run only for the files
named. `mac-app-next`, since `mac-app` already builds every change and the
newer Xcode mostly differs where macOS's own frameworks or the build
itself are touched. A view has broken it once all the same, so a push to
`main` or `next` and the nightly run still run it.
`mac-link`, since it meets the two sides of the owner link and nothing
else: the service's socket server and fake, the app's link client and
socket adapter, and the records both are made from.
"""

import os
import subprocess
import sys
from collections.abc import Iterable

# The folders that hold only tasks: what Harbor builds, runs and checks.
TASKS = ("bench/tasks/", "bench/tiers/")
# The code `bench check` runs to make a job of each task, start Harbor and
# read what it left. The rest of `src/` reaches the task check only through
# what every task shares, which `bench-easy` proves on the easy tier.
BENCH_CODE = (
    "src/lamplighter/bench/",
    "src/lamplighter/adapters/harbor_jobs/",
    "src/lamplighter/app/bench_",
    "src/lamplighter/app/task_",
)
# The scripts: measurements and trials the owner runs, the writers of
# generated files, and the shell scripts the service starts from
# `src/lamplighter/app/`. The bench's code names none of them, so they reach
# the task check only as the rest of `src/` does. The tests read them, so the
# other jobs still run.
SCRIPTS = "scripts/"
# The two scripts CI runs to choose its own jobs. A change to one changes
# the run itself, so the task check runs with it once.
CI_SCRIPTS = ("scripts/jobs_needed.py", "scripts/checked_elsewhere.py")
# The owner link's contract. No code reads it when it runs: the records made
# from it are files under `src/` and `mac/`, and the task check never opens
# the link.
CONTRACT = "contract/"
# The Mac app's own folder. Nothing of the service, its tasks or its
# simulation reads it.
MAC = "mac/"
# The Mac app's files a Python test reads: the Swift records and their
# samples that `scripts/owner_records_swift.py` writes, which
# `tests/test_owner_records_swift.py` checks are current.
RECORDS = ("mac/Sources/LinkRecords/", "mac/Tests/LinkRecordsTests/")
# The Mac app's fixtures, which a Python test reads with the service's strict
# reader, so a record or answer the service could never send is found; that
# test, and how CI runs it.
FIXTURE_CHECK = (
    "mac/Fixtures/",
    "tests/owner_link/test_app_fixtures.py",
    "Makefile",
    ".github/workflows/checks.yml",
    "scripts/jobs_needed.py",
)
# The only tests the Mac app reads: the Python fake it is tested against and
# the conversations recorded with it.
APP_TESTS = "tests/owner_link/"
# What can build on one Xcode and not on the next: the code that touches
# macOS, the apps, the manifests, the project, and how CI and make
# build them. Only these run the build with the newest Xcode.
NEXT_XCODE = (
    "mac/Sources/MacAdapters/",
    "mac/App/",
    "mac/PagesApp/",
    "mac/RemindersApp/",
    "mac/TrialApp/",
    "mac/Package.swift",
    "mac/Gallery/Package.swift",
    "mac/project.yml",
    "mac/scripts/",
    "Makefile",
    ".github/workflows/checks.yml",
    "scripts/jobs_needed.py",
)

# What the test of the two sides of the owner link runs: the service's
# socket server and the fake it serves, the kit that builds the whole
# service for it, the app's link client and socket, the contract and both
# sides' records, and how CI and make set it up. A change to the Python
# pins, or to the service behind its link, waits for the push to `next`,
# which runs every job: GitHub's Macs are few.
LINK = (
    "tests/owner_link/",
    "tests/fake_clock.py",
    "tests/service_kit.py",
    "tests/waiting_clock.py",
    "src/lamplighter/adapters/owner_socket_server.py",
    "src/lamplighter/core/link/",
    "src/lamplighter/ports/owner_",
    "contract/",
    "mac/Sources/Core/Link/",
    "mac/Sources/LinkRecords/",
    "mac/Sources/MacAdapters/SocketTransport.swift",
    "mac/Tests/TwoSidedTests/",
    "mac/Package.swift",
    "Makefile",
    ".github/workflows/checks.yml",
    "scripts/jobs_needed.py",
)


def is_doc(name: str) -> bool:
    """Say whether the file is a page for people: under `docs/`, or `.md` at the root.

    A `.md` file deeper down may be a task's instruction or a test's
    input, so it is not counted as one.
    """
    return name.startswith("docs/") or ("/" not in name and name.endswith(".md"))


def leaves_python_alone(name: str) -> bool:
    """Say whether a change to the file cannot change what lint, tests or the wall find.

    Only the Mac app's own files leave them alone, since no Python reads
    them, apart from the records a test checks against the schema. A
    Python file there would still be linted.
    """
    return (
        name.startswith(MAC)
        and not name.startswith(RECORDS)
        and not name.endswith((".py", ".pyi"))
    )


def leaves_tasks_alone(name: str) -> bool:
    """Say whether a change to the file cannot change the check of one task alone.

    `pyproject.toml` is here because a pin changed in it changes `uv.lock`
    too, which is not.
    """
    if name.startswith("src/"):
        return not name.startswith(BENCH_CODE)
    if name.startswith(SCRIPTS):
        return name not in CI_SCRIPTS
    if name.startswith(("tests/", MAC, CONTRACT)):
        return True
    return is_doc(name) or name == "pyproject.toml"


def leaves_mac_alone(name: str) -> bool:
    """Say whether a change to the file cannot change what the Mac app's checks find.

    The app is built from its own folder and the contract's schema, and its
    tests read the Python fake and its recorded conversations. The service's
    code, the tasks and the service's other tests it never reads.
    """
    if name.startswith("tests/"):
        return not name.startswith(APP_TESTS)
    return is_doc(name) or name.startswith(("src/", "bench/"))


def jobs_needed(names: Iterable[str]) -> dict[str, bool]:
    """Give, for each job a pull request can skip, whether these changes need it.

    `python` is `make check`'s lint and tests, and the wall's tests on a
    Mac, which any file but the Mac app's own needs, docs included.
    `containers` runs the product, so any file but a doc or the Mac app
    needs it. `simulation` runs it too, and reads no task. `bench` checks
    every task, which only a change to a task or to the bench can break.
    `mac` builds and tests the Mac app, on Linux and on a Mac.
    `mac-app-next` builds it again with the newest Xcode. `mac-link` runs
    the app's link against the service's fake on a socket. `mac-fixtures`
    reads the app's fixtures with the service's strict reader: a change to
    the app alone skips the Python tests, which would read them too.
    """
    names = list(names)
    service = [name for name in names if not is_doc(name) and not name.startswith(MAC)]
    return {
        "python": any(not leaves_python_alone(name) for name in names),
        "containers": bool(service),
        "simulation": any(not name.startswith(TASKS) for name in service),
        "bench": any(not leaves_tasks_alone(name) for name in names),
        "mac": any(not leaves_mac_alone(name) for name in names),
        "mac-app-next": any(name.startswith(NEXT_XCODE) for name in names),
        "mac-link": any(name.startswith(LINK) for name in names),
        "mac-fixtures": any(name.startswith(FIXTURE_CHECK) for name in names),
    }


def changed_files(line: str) -> list[str]:
    """Give the files this branch changes since it left the line, `main` or `next`.

    A moved file is given under both names: the folder it left may need a
    job that the folder it went to does not.
    """
    found = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"origin/{line}...HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in found.stdout.split("\0") if name]


def main(arguments: list[str]) -> int:
    """Print which jobs the run needs, for the event and what else checks it."""
    event, base, elsewhere = arguments
    if elsewhere:
        needed = dict.fromkeys(jobs_needed([]), False)
    elif event == "pull_request":
        needed = jobs_needed(changed_files("next" if base == "next" else "main"))
    else:
        needed = dict.fromkeys(jobs_needed([]), True)
    lines = "".join(f"{job}={'yes' if run else 'no'}\n" for job, run in needed.items())
    print(lines, end="")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
