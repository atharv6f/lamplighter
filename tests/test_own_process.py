"""A program of the harness's own, run outside a wall, and the failures it gives."""

import asyncio
import sys
from pathlib import Path

import pytest

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.ports import Failure


def test_a_program_that_cannot_start_names_the_adapter_that_ran_it(
    tmp_path: Path,
) -> None:
    missing = str(tmp_path / "no-such-program")
    ran = asyncio.run(run_own([missing], {}, 5, "The made-up step", source="Shop"))
    assert isinstance(ran, Failure)
    assert (ran.kind, ran.source) == ("unavailable", "Shop")
    assert ran.message.startswith("The made-up step could not be started: ")


def test_a_program_past_its_time_names_the_adapter_that_ran_it() -> None:
    ran = asyncio.run(
        run_own(["/bin/sleep", "5"], {}, 0.2, "The made-up wait", source="Shop")
    )
    assert isinstance(ran, Failure)
    assert (ran.source, ran.message) == (
        "Shop",
        "The made-up wait ran past 0.2 seconds.",
    )


def test_a_program_that_ends_gives_its_code_and_output() -> None:
    ran = asyncio.run(run_own(["/bin/echo", "hi"], {}, 5, "echo", source="Shop"))
    assert ran == ProcessEnd(0, b"hi\n", b"")


def python(code: str) -> list[str]:
    return [sys.executable, "-I", "-c", code]


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_a_program_that_writes_too_much_is_stopped(stream: str) -> None:
    endless = python(f"import sys\nwhile True: sys.{stream}.write('x' * 9999)")
    ran = asyncio.run(
        run_own(endless, {}, 20, "The made-up step", source="Shop", most_out=100_000)
    )
    assert isinstance(ran, Failure)
    assert (ran.kind, ran.message) == (
        "unavailable",
        "The made-up step wrote more than 100000 bytes.",
    )


def test_a_program_within_its_most_gets_its_input_and_gives_its_output() -> None:
    echo = python("import sys; sys.stdout.write(sys.stdin.read()); sys.exit(3)")
    # More than a pipe holds, so it is read while it is written.
    data = b"x" * 1_000_000
    ran = asyncio.run(
        run_own(echo, {}, 20, "echo", source="Shop", stdin=data, most_out=len(data))
    )
    assert ran == ProcessEnd(3, data, b"")


def test_a_program_that_leaves_its_input_unread_still_gives_its_end() -> None:
    ran = asyncio.run(
        run_own(
            python("print('hi')"),
            {},
            20,
            "print",
            source="Shop",
            stdin=b"x" * 5_000_000,
            most_out=100,
        )
    )
    assert ran == ProcessEnd(0, b"hi\n", b"")
