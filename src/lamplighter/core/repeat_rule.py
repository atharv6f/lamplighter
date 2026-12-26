"""The rules for a model that goes round in circles.

Two calls are the same when the tool name, the arguments and the result
text are all equal. A tool asked the same thing that answers something new
is making progress and is never stopped. The third such call in a row gets
a warning at the end of its result. Once the model has seen that warning,
the next such call ends the run. Only the calls since the run's last
choice of a model count, so a model the run has just moved to is not held
to the calls of the one before it.

A model can also go round a few calls: read a file, write it, read it, write
it. A run has no limit on its steps unless you set one, so this ends it too,
once it has been round the same calls with the same results ten times. That
is far more than for one call, since a run that waits for something may check
on it many times with a wait in between.
"""

from itertools import pairwise

from lamplighter.core.run_view import CallRecord, RunView

# The most calls in one round. A longer one is rare, and each round of it does
# more work before it comes back to where it was.
_LONGEST_ROUND = 8
_ROUNDS = 10


def deserves_warning(view: RunView, index: int, result: str) -> bool:
    """Say whether the result of the call at `index` should carry the warning.

    It should when the two calls before it, in the run's order and across
    replies, are the same call with the same result.
    """
    if index < 2:
        return False
    this = view.calls[index]
    before = view.calls[index - 2 : index]
    return _since_choice(view, before) and all(
        _same(call, this, result) for call in before
    )


def ends_the_run(view: RunView, index: int) -> bool:
    """Say whether the call at `index` must not be run, and ends the run.

    It does when the three calls before it are the same call with the same
    result, and the newest of them, which carries the warning, belongs to
    an earlier reply. The calls of one reply are all written before any of
    their results exist, so they are never held against the model.
    """
    if index < 3:
        return False
    this = view.calls[index]
    before = view.calls[index - 3 : index]
    first_result = before[0].result
    if first_result is None:
        return False
    return (
        _since_choice(view, before)
        and all(_same(call, this, first_result) for call in before)
        and before[-1].reply_seq < this.reply_seq
    )


def goes_in_circles(view: RunView, index: int) -> bool:
    """Say whether the call at `index` would begin one more round of the same calls.

    It would when the calls before it are the same two to eight calls, with
    the same results, ten times over, and it is the first of them again.
    Each round is of a later reply than the one before it, so the model saw
    what the last one gave before it went round again.
    """
    return any(
        _begins_a_round(view, index, length) for length in range(2, _LONGEST_ROUND + 1)
    )


def _begins_a_round(view: RunView, index: int, length: int) -> bool:
    first = index - length * _ROUNDS
    if first < 0 or view.calls[first].key != view.calls[index].key:
        return False
    before = view.calls[first:index]
    starts = [call.reply_seq for call in view.calls[first : index + 1 : length]]
    return (
        _since_choice(view, before)
        and all(earlier < later for earlier, later in pairwise(starts))
        and all(
            call.result is not None and _same(again, call, call.result)
            for call, again in zip(before, before[length:], strict=False)
        )
    )


def _since_choice(view: RunView, calls: tuple[CallRecord, ...]) -> bool:
    after = 0 if view.route is None else view.route.seq
    return all(call.reply_seq > after for call in calls)


def _same(call: CallRecord, this: CallRecord, result: str) -> bool:
    return call.key == this.key and call.result == result
