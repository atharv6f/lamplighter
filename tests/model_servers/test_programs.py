"""When a program on a port counts as your model server, working on this Mac."""

import pytest

from lamplighter.adapters.model_servers import Listener, works_here
from lamplighter.ports import ServerKind

OLLAMA = "/Applications/Ollama.app/Contents/Resources/ollama"
LM_STUDIO = "/Applications/LM Studio.app/Contents/MacOS/LM Studio"
LLAMA_CPP = "/opt/homebrew/bin/llama-server"
MODEL = "made-up"


def answer(
    kind: ServerKind,
    listener: Listener | None,
    linked: dict[str, bool] | None = None,
) -> bool | None:
    holds = works_here(kind, MODEL, lambda port, seconds: listener, lambda s: linked)
    return holds(9931, 2.0)


@pytest.mark.parametrize(
    ("kind", "program"),
    [("ollama", OLLAMA), ("lm_studio", LM_STUDIO), ("llama_cpp", LLAMA_CPP)],
)
def test_each_kind_takes_its_own_program_only(kind: ServerKind, program: str) -> None:
    for other in (OLLAMA, LM_STUDIO, LLAMA_CPP, "/usr/bin/ssh"):
        held = answer(kind, Listener(other, False), {MODEL: False})
        assert held is (other == program)


@pytest.mark.parametrize("kind", ["ollama", "lm_studio", "llama_cpp"])
def test_no_program_found_is_not_known(kind: ServerKind) -> None:
    assert answer(kind, None) is None


def test_a_llama_cpp_whose_calls_are_not_known_is_not_another_program() -> None:
    assert answer("llama_cpp", Listener(LLAMA_CPP, None)) is None


@pytest.mark.parametrize(
    ("kind", "program", "shares"),
    [
        ("ollama", OLLAMA, [12.0]),
        ("llama_cpp", LLAMA_CPP, [12.0]),
        ("lm_studio", LM_STUDIO, [9.0, 3.0]),
    ],
)
def test_the_lookups_use_all_of_the_time_they_are_given(
    kind: ServerKind, program: str, shares: list[float]
) -> None:
    given: list[float] = []

    def find(port: int, seconds: float) -> Listener:
        given.append(seconds)
        return Listener(program, False)

    def linked(seconds: float) -> dict[str, bool]:
        given.append(seconds)
        return {MODEL: False}

    assert works_here(kind, MODEL, find, linked)(9931, 12.0) is True
    assert given == shares


def test_a_llama_cpp_that_calls_another_computer_does_not_work_here() -> None:
    assert answer("llama_cpp", Listener(LLAMA_CPP, True)) is False


@pytest.mark.parametrize(
    ("linked", "held"),
    [({MODEL: False}, True), ({MODEL: True}, False), ({}, False), (None, None)],
)
def test_lm_studio_works_here_when_its_command_says_the_model_does(
    linked: dict[str, bool] | None, held: bool | None
) -> None:
    assert answer("lm_studio", Listener(LM_STUDIO, True), linked) is held
