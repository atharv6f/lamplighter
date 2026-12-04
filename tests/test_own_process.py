"""A program of the harness's own, run outside a wall, and the failures it gives."""

import asyncio
from pathlib import Path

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
