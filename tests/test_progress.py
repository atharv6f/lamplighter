"""The progress lines: before each model call and tool call, and when a tool fails."""

import asyncio

from lamplighter.app.progress import progress_lines
from lamplighter.core import ToolCallEnded
from lamplighter.ports import ToolCallPart, ToolResultPart
from tests.test_observers import plain_run


def test_a_line_is_printed_before_each_model_call_and_each_tool_call() -> None:
    lines: list[str] = []

    def show_line(text: str) -> None:
        lines.append(text)

    asyncio.run(plain_run(progress_lines(show_line)))
    # The run's first reply calls two tools and its second calls none.
    assert lines == [
        "[model call 1]",
        "[tool current_time]",
        "[tool wait]",
        "[model call 2]",
        "[model call 3]",
    ]


def test_a_tool_call_that_failed_gets_a_line_once_its_result_is_saved() -> None:
    lines: list[str] = []
    ended = progress_lines(lines.append).after_tool
    call = ToolCallPart(id="call_1", name="read_output", arguments={})

    def result(is_error: bool) -> ToolCallEnded:
        made = ToolResultPart(call_id="call_1", text="Made up.", is_error=is_error)
        return ToolCallEnded("s-made-up", "r-made-up", 1, call, made, 5)

    for observer in ended:
        asyncio.run(observer(result(is_error=False)))
        asyncio.run(observer(result(is_error=True)))
    assert lines == ["[tool read_output failed]"]
