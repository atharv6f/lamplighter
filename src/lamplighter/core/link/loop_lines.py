"""What a challenge to change the loop's settings says, one line for each change.

Every value here is a switch or a whole number the harness checked, so
the harness writes each line whole.
"""

from lamplighter.core.link.confirm_level import Difference
from lamplighter.core.link.marked_text import marked
from lamplighter.ports.owner_records import MarkedText

# What a switch says when it is on, and when it is off.
_SWITCHES = {
    "wait": (
        "The wait may put a candidate in use when you say nothing.",
        "A candidate goes in use only with your yes.",
    ),
}


def loop_lines(differences: tuple[Difference, ...]) -> tuple[MarkedText, ...]:
    """Give the lines that say what changing the loop's settings does."""
    return tuple(marked(_line(each), "harness") for each in differences)


def _line(difference: Difference) -> str:
    after = difference.after
    match difference.field:
        case "month_dollars":
            return f"Trials may spend up to ${after} a month."
        case "machine_hours" if after is None:
            return "Trials have no limit on machine time."
        case "machine_hours":
            return f"Trials may run for up to {_hours(after)} a month."
        case field:
            on, off = _SWITCHES[field]
            return on if after is True else off


def _hours(hours: object) -> str:
    return "1 hour" if hours == 1 else f"{hours} hours"
