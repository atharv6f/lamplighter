"""Which of CI's jobs a pull request needs, by the files it changes."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.jobs_needed import BENCH_CODE, jobs_needed
from tests.bench_kit import git

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "jobs_needed.py"
ALL = {
    "python",
    "containers",
    "simulation",
    "bench",
    "mac",
    "mac-app-next",
    "mac-link",
    "mac-fixtures",
}
APP = {"mac", "mac-app-next"}
LINK = "mac-link"
FIXTURES = "mac-fixtures"


def needed(*names: str) -> set[str]:
    return {job for job, run in jobs_needed(names).items() if run}


def test_docs_alone_need_only_the_python_checks() -> None:
    # A test may read a doc, so `make check` and the wall still run.
    assert needed("README.md", "docs/threat_model.md", "CONTRIBUTING.md") == {"python"}


@pytest.mark.parametrize(
    "name",
    [
        "src/lamplighter/core/run_turn.py",
        "src/lamplighter/adapters/sqlite/inbox.py",
        "src/lamplighter/app/main.py",
        "tests/crash_table/scenarios.py",
        "tests/harbor_tasks/change-one-port/instruction.md",
    ],
)
def test_the_product_and_its_tests_need_every_job_but_the_task_check_and_the_app(
    name: str,
) -> None:
    assert needed(name) == ALL - {"bench", LINK, FIXTURES} - APP


@pytest.mark.parametrize(
    "name",
    [
        "scripts/measure/session_cost.py",
        "scripts/trial/sessions/made_up.json",
        "scripts/numbers.py",
        "scripts/local_model.sh",
    ],
)
def test_a_script_skips_only_the_task_check_and_the_newest_xcode(name: str) -> None:
    # The tests read the scripts. The task check does not.
    assert needed(name) == ALL - {"bench", "mac-app-next", LINK, FIXTURES}


def test_a_script_ci_chooses_its_jobs_with_still_needs_the_task_check() -> None:
    assert "bench" in needed("scripts/checked_elsewhere.py")


def test_the_owner_links_contract_skips_the_task_check_and_keeps_both_sides_jobs() -> (
    None
):
    # Both sides of the link are made from it, so the app's jobs run too.
    assert needed("contract/owner_link/jobs.json") == ALL - {
        "bench",
        "mac-app-next",
        FIXTURES,
    }


def test_the_bench_code_names_no_script_and_no_contract() -> None:
    # The two rules above rest on this. If code the task check runs came to
    # read a script or the contract, they would hide a failure.
    code = [
        path
        for path in sorted((ROOT / "src").rglob("*.py"))
        if path.relative_to(ROOT).as_posix().startswith(BENCH_CODE)
    ]
    assert len(code) > 10
    folders = ("scripts/", '"scripts"', "contract/", '"contract"')
    assert [
        path.name
        for path in code
        if any(folder in path.read_text() for folder in folders)
    ] == []


def test_the_python_pins_need_every_job_but_the_task_check_and_the_newest_xcode() -> (
    None
):
    assert needed("pyproject.toml") == ALL - {"bench", "mac-app-next", LINK, FIXTURES}


@pytest.mark.parametrize(
    "name",
    [
        "bench/tasks/add-a-flag/solution/solve.sh",
        "bench/tasks/add-a-flag/instruction.md",
        "bench/tiers/hard/Café menu – draft.txt",
    ],
)
def test_a_task_needs_every_job_but_the_simulation_and_the_app(name: str) -> None:
    assert needed(name) == ALL - {"simulation", LINK, FIXTURES} - APP


@pytest.mark.parametrize(
    "name",
    [
        "src/lamplighter/bench/task_rules.py",
        "src/lamplighter/adapters/harbor_jobs/job_file.py",
        "src/lamplighter/app/bench_commands.py",
        "src/lamplighter/app/task_files.py",
        "bench/harbor/uv.lock",
        "bench/bench.toml",
        "bench/rollout_rule.toml",
    ],
)
def test_the_bench_needs_every_job_but_the_app(name: str) -> None:
    assert needed(name) == ALL - {LINK, FIXTURES} - APP


@pytest.mark.parametrize(
    "name",
    [
        "uv.lock",
        ".python-version",
        ".gitignore",
        "lamplighter.toml",
        "a_new_folder/file.txt",
    ],
)
def test_the_pins_and_a_file_no_rule_knows_need_every_job_but_the_newest_xcode(
    name: str,
) -> None:
    assert needed(name) == ALL - {"mac-app-next", LINK, FIXTURES}


@pytest.mark.parametrize(
    "name",
    ["Makefile", ".github/workflows/checks.yml", "scripts/jobs_needed.py"],
)
def test_how_ci_builds_needs_every_job(name: str) -> None:
    assert needed(name) == ALL


@pytest.mark.parametrize(
    "name",
    [
        "mac/Sources/Core/Core.swift",
        "mac/Sources/Screens/Screens.swift",
        "mac/Tests/CoreTests/ImportRules.swift",
    ],
)
def test_the_mac_apps_portable_code_and_views_need_only_its_own_check(
    name: str,
) -> None:
    assert needed(name) == {"mac"}


@pytest.mark.parametrize(
    "name",
    [
        "mac/Sources/MacAdapters/ProcessRunner.swift",
        "mac/App/LamplighterApp.swift",
        "mac/PagesApp/PagesApp.swift",
        "mac/RemindersApp/AppleLists.swift",
        "mac/TrialApp/Info.plist",
        "mac/Gallery/Package.swift",
        "mac/project.yml",
        "mac/scripts/build_app.sh",
    ],
)
def test_what_a_new_xcode_can_break_needs_the_newest_xcode_too(name: str) -> None:
    assert needed(name) == APP


@pytest.mark.parametrize(
    "name",
    [
        "mac/Sources/LinkRecords/Records.swift",
        "mac/Tests/LinkRecordsTests/samples.json",
        "mac/scripts/made_up.py",
    ],
)
def test_the_app_files_python_reads_or_lints_need_the_python_checks(
    name: str,
) -> None:
    assert "python" in needed(name)


@pytest.mark.parametrize(
    "name",
    [
        "contract/owner_link/jobs.json",
        "tests/owner_link/fake.py",
        "tests/owner_link/conversations/first_call.jsonl",
    ],
)
def test_what_the_app_is_built_and_tested_from_needs_its_check(name: str) -> None:
    assert "mac" in needed(name)


@pytest.mark.parametrize(
    "name",
    [
        "tests/owner_link/serve_fake.py",
        "tests/owner_link/serve_real.py",
        "tests/owner_link/fake.py",
        "tests/fake_clock.py",
        "tests/service_kit.py",
        "tests/waiting_clock.py",
        "src/lamplighter/adapters/owner_socket_server.py",
        "src/lamplighter/core/link/listing.py",
        "src/lamplighter/ports/owner_records.py",
        "contract/owner_link/jobs.json",
        "mac/Sources/Core/Link/LinkClient.swift",
        "mac/Sources/LinkRecords/Calls.swift",
        "mac/Tests/TwoSidedTests/TwoSidedTests.swift",
    ],
)
def test_either_side_of_the_owner_link_needs_the_two_sided_test(name: str) -> None:
    assert LINK in needed(name)


@pytest.mark.parametrize(
    "name",
    ["mac/Sources/MacAdapters/SocketTransport.swift", "mac/Package.swift"],
)
def test_the_apps_socket_and_manifest_need_the_newest_xcode_and_the_two_sided_test(
    name: str,
) -> None:
    assert needed(name) == APP | {LINK}


@pytest.mark.parametrize(
    "name",
    [
        "mac/Sources/Core/Acts/ActRunner.swift",
        "mac/Sources/Screens/Screens.swift",
        "src/lamplighter/adapters/sqlite/inbox.py",
        "tests/test_gate.py",
        "uv.lock",
    ],
)
def test_what_neither_side_of_the_link_reads_leaves_the_two_sided_test_out(
    name: str,
) -> None:
    assert LINK not in needed(name)


def test_a_fixture_needs_the_app_and_its_fixture_check() -> None:
    # The Python tests that would also read it are left out, with the wall.
    assert needed("mac/Fixtures/screens/Main.json") == {"mac", FIXTURES}


def test_only_a_fixture_needs_the_fixture_check_of_its_own() -> None:
    assert FIXTURES not in needed("mac/Sources/TestKit/Fixture.swift")
    assert FIXTURES not in needed("mac/Gallery/screens/Main.1.png")


def test_one_file_that_needs_a_job_is_enough_among_many_that_do_not() -> None:
    names = (
        "README.md",
        "tests/test_gate.py",
        "bench/tasks/off-by-one/task.toml",
        "mac/Package.swift",
        "mac/Fixtures/screens/Main.json",
    )
    assert needed(*names) == ALL


# Run in a process of its own, so only what the simulation loads is listed,
# not what other tests of this run loaded.
_LOADED = """
import importlib
import sys
from pathlib import Path
for folder in ("crash_table", "service_table", "sim"):
    for file in sorted(Path("tests", folder).glob("test_*.py")):
        importlib.import_module(f"tests.{folder}.{file.stem}")
for module in list(sys.modules.values()):
    file = getattr(module, "__file__", None)
    if isinstance(file, str):
        print(file)
"""


def test_every_file_the_simulation_loads_needs_the_simulation() -> None:
    found = subprocess.run(
        [sys.executable, "-c", _LOADED],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = {Path(line).resolve() for line in found.stdout.splitlines()}
    ours = [
        path.relative_to(ROOT).as_posix()
        for path in loaded
        if path.is_relative_to(ROOT) and ".venv" not in path.parts
    ]
    assert "tests/run_history.py" in ours
    assert "tests/sim/simulate.py" in ours
    assert [name for name in sorted(ours) if "simulation" not in needed(name)] == []


def test_the_workflow_skips_each_job_only_on_a_no_from_the_script() -> None:
    # A job the workflow asked about under another name would get no
    # answer, so it must run on anything but a `no`.
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text()
    for job in ALL:
        assert f"      {job}: ${{{{ steps.needed.outputs.{job} }}}}\n" in workflow
        assert f"needs.changes.outputs.{job} != 'no'" in workflow
    assert "== 'yes'" not in workflow


def printed(checkout: Path, event: str, base: str = "main", elsewhere: str = "") -> str:
    output = checkout.parent / "output"
    output.write_text("")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), event, base, elsewhere],
        cwd=checkout,
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
    )
    assert output.read_text() == done.stdout
    return done.stdout


def stack_on_main(tmp_path: Path) -> Path:
    """Make a checkout at the top of two branches stacked on `main`.

    The lower branch changes a task and the upper one a doc, and `main`
    has moved on since with a change to the product.
    """
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    git(checkout, "init", "-q", "-b", "main")
    (checkout / "README.md").write_text("Made up.\n")
    git(checkout, "add", "-A")
    git(checkout, "commit", "-q", "-m", "first")
    git(checkout, "checkout", "-q", "-b", "lower")
    task = checkout / "bench" / "tasks" / "made-up"
    task.mkdir(parents=True)
    (task / "Café menu – draft.txt").write_text("Tea.\n")
    git(checkout, "add", "-A")
    git(checkout, "commit", "-q", "-m", "lower")
    git(checkout, "checkout", "-q", "-b", "upper")
    (checkout / "README.md").write_text("Made up, again.\n")
    git(checkout, "commit", "-q", "-am", "upper")
    git(checkout, "checkout", "-q", "main")
    (checkout / "src").mkdir()
    (checkout / "src" / "code.py").write_text("# Made-up code.\n")
    git(checkout, "add", "-A")
    git(checkout, "commit", "-q", "-m", "main moves on")
    git(checkout, "update-ref", "refs/remotes/origin/main", "main")
    git(checkout, "checkout", "-q", "upper")
    return checkout


def test_a_pull_request_is_judged_by_all_it_changes_since_it_left_main(
    tmp_path: Path,
) -> None:
    # The upper branch alone changes a doc. The task its lower branch
    # changed still counts, with its spaces and letters outside ASCII, and
    # what main changed since does not.
    checkout = stack_on_main(tmp_path)
    assert printed(checkout, "pull_request") == (
        "python=yes\ncontainers=yes\nsimulation=no\nbench=yes\nmac=no\nmac-app-next=no\nmac-link=no\nmac-fixtures=no\n"
    )


def test_a_file_moved_out_of_a_task_still_counts_as_a_change_to_the_task(
    tmp_path: Path,
) -> None:
    checkout = stack_on_main(tmp_path)
    git(checkout, "checkout", "-q", "main")
    task = checkout / "bench" / "tasks" / "made-up"
    task.mkdir(parents=True)
    (task / "check.sh").write_text(
        "# A made-up check, long enough to be seen as moved.\n"
    )
    git(checkout, "add", "-A")
    git(checkout, "commit", "-q", "-m", "a task on main")
    git(checkout, "update-ref", "refs/remotes/origin/main", "main")
    git(checkout, "checkout", "-q", "-b", "moved", "main")
    (checkout / "docs").mkdir()
    git(checkout, "mv", "bench/tasks/made-up/check.sh", "docs/check.md")
    git(checkout, "commit", "-q", "-m", "moved")
    assert printed(checkout, "pull_request") == (
        "python=yes\ncontainers=yes\nsimulation=no\nbench=yes\nmac=no\nmac-app-next=no\nmac-link=no\nmac-fixtures=no\n"
    )


def test_a_pull_request_of_docs_alone_needs_no_job(tmp_path: Path) -> None:
    checkout = stack_on_main(tmp_path)
    git(checkout, "checkout", "-q", "-b", "docs", "main")
    (checkout / "README.md").write_text("Made up, once more.\n")
    git(checkout, "commit", "-q", "-am", "docs")
    assert printed(checkout, "pull_request") == (
        "python=yes\ncontainers=no\nsimulation=no\nbench=no\nmac=no\nmac-app-next=no\nmac-link=no\nmac-fixtures=no\n"
    )


def test_a_pull_request_with_another_stacked_on_it_needs_no_job(tmp_path: Path) -> None:
    # The lower branch changes a task, which alone would need the task
    # check. The run of the pull request above checks it instead.
    checkout = stack_on_main(tmp_path)
    git(checkout, "checkout", "-q", "lower")
    assert "bench=yes\n" in printed(checkout, "pull_request")
    assert printed(checkout, "pull_request", elsewhere="#12 #15") == (
        "python=no\ncontainers=no\nsimulation=no\nbench=no\nmac=no\nmac-app-next=no\nmac-link=no\nmac-fixtures=no\n"
    )


def test_the_workflow_gives_the_script_the_base_and_what_else_checks_it() -> None:
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text()
    needed_step = workflow.split("      - id: needed\n")[1].split("\n\n")[0]
    assert "BASE: ${{ github.event.pull_request.base.ref }}\n" in needed_step
    assert "ELSEWHERE: ${{ steps.elsewhere.outputs.by }}\n" in needed_step
    assert '"$EVENT" "$BASE" "$ELSEWHERE"' in needed_step


def test_one_into_next_is_judged_by_what_it_changes_since_it_left_next(
    tmp_path: Path,
) -> None:
    # `next` holds the task's change already, so only the doc is this one's.
    # On a branch of a stack the task counts too: the stack may go to `main`.
    checkout = stack_on_main(tmp_path)
    git(checkout, "update-ref", "refs/remotes/origin/next", "lower")
    assert printed(checkout, "pull_request", base="next").count("yes") == 1
    assert "bench=yes\n" in printed(checkout, "pull_request", base="lower")
    assert "bench=yes\n" in printed(checkout, "pull_request", base="main")


def test_a_push_to_main_or_next_starts_the_checks() -> None:
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text()
    assert "  push:\n    branches: [main, next]\n" in workflow


def test_a_push_to_next_runs_the_simulation_on_seeds_of_its_own() -> None:
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text()
    job = workflow.split("\n  simulation:\n")[1].split("\n  mac-core:\n")[0]
    assert "if: github.ref != 'refs/heads/main' &&" in job
    assert "github.event.pull_request.number || github.run_number" in job


def test_any_other_event_needs_every_job(tmp_path: Path) -> None:
    # A push is not judged by its files: the folder is no checkout.
    assert printed(tmp_path, "push", base="") == (
        "python=yes\ncontainers=yes\nsimulation=yes\nbench=yes\nmac=yes\nmac-app-next=yes\nmac-link=yes\nmac-fixtures=yes\n"
    )
