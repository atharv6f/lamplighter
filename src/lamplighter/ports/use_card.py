"""What a count of your own use found, as rows the app draws beside the answer."""

from dataclasses import dataclass
from typing import Literal

# What is counted, and what each row is of.
type UseCount = Literal[
    "money",
    "work_time",
    "messages",
    "job_runs",
    "chats",
    "tool_calls",
    "permission_asks",
    "tokens",
]
type UseBy = Literal[
    "total",
    "tool",
    "model",
    "chat",
    "folder",
    "job",
    "day",
    "weekday",
    "hour",
    "part",
    "run",
    "step",
]


@dataclass(frozen=True, slots=True)
class UseRow:
    """One row. `amount` is in micro-dollars, ms or a plain count, as its card counts.

    `label` is a name to show, or for a tool the tool's own. `opens` is the
    link to the chat or job it is of. `outside` says that the label is
    somebody else's words.
    """

    label: str
    amount: int
    opens: str | None = None
    outside: bool = False


@dataclass(frozen=True, slots=True)
class UseCard:
    """The biggest rows of a count, or its newest days, and how many more there are.

    `first` and `last` are dates such as 2026-12-31. `first` is None when every
    day until `last` was counted.
    """

    count: UseCount
    by: UseBy
    first: str | None
    last: str
    rows: tuple[UseRow, ...]
    more: int
