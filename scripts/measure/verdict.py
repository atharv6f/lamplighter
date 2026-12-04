"""Prints a measurement's result beside its rule, and gives the exit code."""


def judged(what: str, saw: str, rule: str, held: bool) -> int:
    """Print what was seen, the rule, and PASS or FAIL. Give 0 for a pass."""
    print(f"\n== {what}")
    print(f"Saw: {saw}")
    print(f"Rule: {rule}")
    print("PASS" if held else "FAIL")
    return 0 if held else 1
