"""A Ctrl-C at a prompt inside an event loop stops the command before the answer."""

import asyncio
import os
import signal
import time

import pytest

from lamplighter.app.prompt_stop import stops_at_ctrl_c


def typed_yes_after_ctrl_c(prompt: str = "") -> str:
    """Stand in for a prompt: a Ctrl-C comes, then you type yes."""
    os.kill(os.getpid(), signal.SIGINT)
    # The handler runs while the prompt waits, as it would in `input`.
    time.sleep(1)
    return "yes"


def test_a_ctrl_c_at_a_prompt_stops_the_command_at_once() -> None:
    acted_on: list[str] = []

    async def command() -> None:
        acted_on.append(stops_at_ctrl_c(typed_yes_after_ctrl_c)("Type yes: "))

    with pytest.raises(KeyboardInterrupt):
        asyncio.run(command())
    assert acted_on == []


def test_the_handler_before_the_prompt_is_put_back() -> None:
    def read(prompt: str) -> str:
        return prompt + "!"

    def own_handler(number: int, frame: object) -> None:
        pass

    before = signal.signal(signal.SIGINT, own_handler)
    try:
        assert stops_at_ctrl_c(read)("ok") == "ok!"
        assert signal.getsignal(signal.SIGINT) is own_handler
    finally:
        signal.signal(signal.SIGINT, before)
