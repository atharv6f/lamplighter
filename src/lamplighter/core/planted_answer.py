"""Whether a check answered a planted case right. Pure."""

from lamplighter.ports import PlantedCase


def right_answer(case: PlantedCase) -> bool:
    """Say whether the check failed a wrong case or passed a right one."""
    return case.outcome == ("fail" if case.expect == "wrong" else "pass")
