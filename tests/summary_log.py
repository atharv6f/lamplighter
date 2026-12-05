"""Reads the log a summary request holds back into its lines, for tests."""

import json
from collections.abc import Sequence
from typing import Any

from lamplighter.core.harness_texts import WORK_LOG_LINE
from lamplighter.ports import Message, TextPart


def log_lines(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Give each line of the log in a summary request's one message, read.

    Raises AssertionError when the messages are not a summary request's.
    """
    (asked,) = messages
    log = asked.parts[0]
    assert isinstance(log, TextPart) and log.text.startswith(WORK_LOG_LINE)
    lines = log.text.removeprefix(f"{WORK_LOG_LINE}\n\n").splitlines()
    return [json.loads(line) for line in lines]


def texts_from(lines: Sequence[dict[str, Any]], side: str) -> list[str]:
    """Give the texts of the log's lines from one side, in order."""
    return [line["text"] for line in lines if line["from"] == side and "text" in line]
