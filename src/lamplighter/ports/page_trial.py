"""The port that opens a page out of sight and says what goes wrong as it opens.

Only a browser runs a page, so nothing else can tell that its script stops
halfway or that it shows nothing.
"""

from dataclasses import dataclass
from typing import Literal, Protocol, cast, get_args

from lamplighter.ports.failure import Failure

# A script that stopped. A call to the app for rows that was refused. Something
# the walls round the page blocked. A page still busy with itself after seconds,
# so nothing on it can be pressed. One that shows nothing, that is wider
# than a narrow window, or that shows a word such as `undefined` or `NaN`. One that
# has rows and asked for none, or that tried to save with nobody touching it.
type PageFaultKind = Literal[
    "stopped",
    "refused",
    "blocked",
    "stuck",
    "empty",
    "wide",
    "no_value",
    "rows_not_asked",
    "saved_by_itself",
]
# The errors a browser itself raises. A page can name an error after a row of
# yours, so no other name goes any further.
type PageErrorName = Literal[
    "Error",
    "EvalError",
    "RangeError",
    "ReferenceError",
    "SyntaxError",
    "TypeError",
    "URIError",
]


@dataclass(frozen=True, slots=True)
class PageFault:
    """Something wrong with a page as it runs.

    `line` is the line of the page's text it comes from, from 1 on, or None
    when nobody knows. What an error says is left out: it can hold words of a
    row, and those may be kept here or from outside when the page is not.
    """

    kind: PageFaultKind
    line: int | None = None
    error: PageErrorName = "Error"


def page_error_name(name: object) -> PageErrorName:
    """Give the name when a browser itself raises such errors, or else `Error`."""
    known = get_args(PageErrorName.__value__)
    return cast(PageErrorName, name) if name in known else "Error"


class PageTrial(Protocol):
    """Opens one version of a page, where no one sees it.

    `tab` is the tab the page is in, or None for an artifact without tabs.

    Callers can rely on this:

    - The page gets the rows it asks for and can't save any.
    - Nothing on the page is pressed, so only what goes wrong while it opens
      is found.
    - A Failure is `unavailable` when nothing that can open a page is there,
      such as when the app is closed, `timeout` when it gave no answer in
      time, and `invalid_input` when there is no such version, or when what
      came back can't be read.
    - An expected failure is never raised, and a cancelled call leaves
      nothing waiting.
    """

    async def try_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> tuple[PageFault, ...] | Failure:
        """Give what went wrong, which is empty for a page that works."""
        ...
