"""The labels a check script states about itself in its first five lines."""

from dataclasses import dataclass

from lamplighter.ports import Strength

_LABEL_LINES = 5
VERIFIES_LINE = "# strength: verifies"
READS_REPLY_LINE = "# reads: reply"


@dataclass(frozen=True, slots=True)
class Labels:
    """The strength a script claims, and whether it reads the run's reply."""

    strength: Strength
    reads_reply: bool


def labels_of(script: str) -> Labels:
    """Read the labels from the script's first five lines, each without its line end.

    A label is a whole line, exactly as written. A script without the
    strength line claims to be necessary only.
    """
    lines = [line.removesuffix("\r") for line in script.split("\n")[:_LABEL_LINES]]
    return Labels(
        strength="verifies" if VERIFIES_LINE in lines else "necessary_only",
        reads_reply=READS_REPLY_LINE in lines,
    )
