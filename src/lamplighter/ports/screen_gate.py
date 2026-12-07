"""The rule a pass of the gate keeps when its candidate changes `[screen]`.

The screen is not built to raise the pass rate, so a rule of "better"
would never pass it: its change passes when it is no worse on the bench,
its cost guard held, and the screen that ran is the one its test passed.
The rollout ledger checks a row by it, and `loop try` decides by it.
"""

from lamplighter.ports.rollout_ledger import (
    DecisionFacts,
    GatePassedMove,
    GateScreen,
    GateSide,
    ScreenTestFacts,
    ScreenValues,
)

# The most results in a thousand that the candidate's trials may leave
# unscreened: a gate with no screen running would pass as "not worse".
MOST_UNSCREENED_PERMILLE = 50


def screen_gate_fault(body: GatePassedMove, screen: GateScreen) -> str | None:
    """Say why a change to the screen may not pass the gate, or None.

    Each decision must be a keep, or an inconclusive with no clear
    difference, with its cost guard passed and the guard down by less than
    the margin. A decision stopped by its budget, its infra trials or a
    task with no valid trial did not finish, so it is not "no worse". A
    candidate with its screen on also needs a test that chose its adapter
    and met its pass mark with the candidate's values, and trials that
    screened a result, with at most 50 in 1,000 left unscreened. A
    candidate that turns the screen off needs only the decisions.
    """
    if body.held_out.split != "held_out" or body.dev.split != "dev":
        return "The decisions are not of the dev set and the held-out set."
    sides = (
        ("dev", body.dev, screen.dev),
        ("held-out", body.held_out, screen.held_out),
    )
    for where, side, facts in sides:
        fault = screen_decision_fault(where, side, facts, body.guard_margin)
        if fault is not None:
            return fault
    return screen_run_fault(screen)


def screen_decision_fault(
    where: str, side: GateSide, facts: DecisionFacts, margin: int
) -> str | None:
    """Say why one decision does not let a change to the screen pass, or None.

    `where` names its set for the message, as `dev` or `held-out`.
    """
    no_worse = side.outcome == "keep" or (
        side.outcome == "inconclusive" and facts.why == "no_clear_difference"
    )
    if not no_worse:
        return (
            f"The {where} decision is {side.outcome}, for {facts.why}. A change"
            " to the screen needs a keep or no clear difference."
        )
    if not facts.cost_guard_passed:
        return f"The cost guard failed on the {where} set."
    if side.guard_down >= margin:
        return f"The guard is down by {margin} or more on the {where} set."
    return None


def screen_test_fault(values: ScreenValues, test: ScreenTestFacts | None) -> str | None:
    """Say why a screen turned on lacks the test that lets it pass the gate, or None.

    `test` is the newest test that chose the screen's adapter. Its trials
    cannot make up for this, so `loop try` checks it before it spends.
    """
    if test is None:
        return f"No test of the screen chose adapter {values.adapter_sha256[:12]}."
    if not test.pass_mark_met:
        return "The screen's test did not meet its pass mark."
    if test.values != values:
        return "The candidate's screen is not the one its test read."
    return None


def screen_run_fault(screen: GateScreen) -> str | None:
    """Say why the candidate's screen, as its trials ran it, fails the gate, or None.

    It is the part of `screen_gate_fault` that is not of a decision. A
    screen turned off needs nothing more.
    """
    if not screen.enabled:
        return None
    untested = screen_test_fault(screen.values, screen.test)
    if untested is not None:
        return untested
    counts = screen.counts
    screened = counts.hit + counts.clear + counts.unclear
    if not screened:
        return "The candidate's trials screened no result."
    total = screened + counts.unscreened
    if counts.unscreened * 1000 > MOST_UNSCREENED_PERMILLE * total:
        return (
            f"{counts.unscreened} of the candidate's {total} screen results were"
            f" not screened, more than {MOST_UNSCREENED_PERMILLE} in 1,000."
        )
    return None
