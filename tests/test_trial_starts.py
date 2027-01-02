"""The count of a new version's starts, in `mac/Front/trial_start.c`."""

import signal
import subprocess
from pathlib import Path

import pytest

FRONT = Path(__file__).resolve().parents[1] / "mac" / "Front"
# Says what was decided, then hangs as a broken version may.
ASKS = """
#include "trial_start.h"
#include <stdio.h>
#include <unistd.h>
int main(int argc, char **argv) {
    (void)argv;
    int may = may_start("/no/Made Up.app/Contents");
    printf("%d %u\\n", may, alarm(0));
    fflush(stdout);
    if (argc > 1) {
        may_start("/no/Made Up.app/Contents");
        pause();
    }
    return 0;
}
"""


@pytest.fixture(scope="module")
def asks(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("front")
    (folder / "asks.c").write_text(ASKS)
    program = folder / "asks"
    subprocess.run(
        [
            *("cc", "-Wall", "-Wextra", "-Werror", "-DBUILD_NUMBER=9", "-DSECONDS=1"),
            *(f"-I{FRONT}", str(folder / "asks.c"), str(FRONT / "trial_start.c")),
            *("-o", str(program)),
        ],
        check=True,
    )
    return program


class Home:
    """A made-up home folder, and the program that asks in it."""

    def __init__(self, program: Path, home: Path) -> None:
        self._program = program
        self._home = home
        self.state = home / "Library" / "Application Support" / "Lamplighter"
        self.state.mkdir(parents=True)

    def write(self, **files: str) -> None:
        for name, text in files.items():
            (self.state / name).write_text(text)

    def files(self) -> dict[str, str]:
        return {file.name: file.read_text() for file in self.state.iterdir()}

    def start(self, *words: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self._program), *words],
            env={"HOME": str(self._home)},
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )


@pytest.fixture
def home(asks: Path, tmp_path: Path) -> Home:
    return Home(asks, tmp_path)


@pytest.mark.parametrize("accepted", ["", "9\n", "10\n", "not a number\n"])
def test_only_a_version_newer_than_one_that_worked_is_on_trial(
    home: Home, accepted: str
) -> None:
    if accepted:
        home.write(accepted=accepted)
    # The second number is the time left before macOS ends it: none is set.
    assert home.start().stdout == "1 0\n"
    assert set(home.files()) <= {"accepted"}


def test_a_new_version_has_three_starts_then_gives_up(home: Home) -> None:
    home.write(accepted="8\n")
    for count in (1, 2, 3):
        assert home.start().stdout == "1 1\n"
        assert home.files() == {"accepted": "8\n", "trial": f"9 {count}\n"}
    done = home.start()
    # On a Mac the program turns into `open`, which finds no such app.
    assert done.stdout in ("", "0 0\n")
    assert "did not start 3 times" in done.stderr
    assert home.files() == {"accepted": "8\n", "trial": "9 3\n", "failed": "9\n"}


def test_the_starts_of_another_version_do_not_count(home: Home) -> None:
    home.write(accepted="7\n", trial="8 3\n")
    assert home.start().stdout == "1 1\n"
    assert home.files()["trial"] == "9 1\n"


def test_a_start_that_cannot_be_counted_is_none(home: Home) -> None:
    home.write(accepted="8\n")
    (home.state / "trial.new").mkdir()
    done = home.start()
    assert done.stdout == "0 0\n"
    assert "trial" in done.stderr


def test_a_start_that_hangs_is_ended(home: Home) -> None:
    home.write(accepted="8\n")
    assert home.start("hang").returncode == -signal.SIGALRM
