"""Decides what the context step does: send, count, trim, compact, or too large. Pure.

The first row of the plan that holds wins. The estimate is on the safe side
and can be twice the real size, so before anything is taken from a request
that seems too large, the model is asked for its own count. A trim is tried
before a compaction, because it calls no model, and no second reduction
follows the first until a step or a message of yours has come between them.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.context_build import (
    Built,
    HistoryRules,
    build_with,
    room_of,
    rules_in_force,
    summary_request,
    summary_share,
)
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.event_types import COMPACTION, CONTEXT_TRIMMED, MODEL_RESPONSE
from lamplighter.core.prompt_front import Front
from lamplighter.core.reductions import (
    Reductions,
    forced_compaction,
    reductions_in_force,
    summary_of,
)
from lamplighter.core.repair_context import RepairShown
from lamplighter.core.reply import Reply
from lamplighter.core.route_table import NamedModel
from lamplighter.core.token_estimate import Rate, fixed_rate, tokens_at
from lamplighter.ports import USER_MESSAGE, Event, Failure, from_stored


@dataclass(frozen=True, slots=True)
class Send:
    """Send the step's request as it is built."""

    built: Built


@dataclass(frozen=True, slots=True)
class Count:
    """Ask the model for its own count of the request, which seems too large."""

    built: Built


@dataclass(frozen=True, slots=True)
class Trim:
    """Stub the results below `upto`. `built` is the request the trim gives."""

    upto: int
    built: Built


@dataclass(frozen=True, slots=True)
class Compact:
    """Ask the model for a summary of the history below `cut`, with `request`.

    `max_output` is the call's whole output allowance: the step's own, or
    what the window leaves when that is less. The summary's length is asked
    for in the request, in words, and not set by this limit: a model that
    reasons spends part of the limit on that, and a limit as small as the
    summary's share can leave no room for the text.
    """

    cut: int
    request: Built
    max_output: int


@dataclass(frozen=True, slots=True)
class TooLarge:
    """Nothing the rules allow fits: the step's request is `estimate` tokens."""

    estimate: int
    limit: int


type Plan = Send | Trim | Compact | TooLarge


@dataclass(frozen=True, slots=True)
class PlanInput:
    """What the plan reads beside the events: the front, the settings and the model.

    `limit` is the model's limit, and `step_output` the most output its
    step's call asks for: the run's `model_max_output`, or the model's own
    most when that is less. A summary call is given it as a step is.
    `repair` is what a repair run is shown of the attempt it repairs: its
    events then start at the repair's `run_started`. `counted` is the rate the
    model's own count gave the request, once it was asked, and a tenth more.
    """

    front: Front
    context: ContextSettings
    model: NamedModel
    limit: int
    step_output: int
    repair: RepairShown | None = None
    counted: Rate | None = None


def plan_context(events: Sequence[Event], given: PlanInput) -> Count | Plan | Failure:
    """Give what the context step does next, by the first row of the plan that holds.

    A Count is answered with `plan_counted`. Gives the builder's `needs_user`
    or `fatal` for a log it cannot read.
    """
    built = _build(events, given, None)
    if isinstance(built, Failure):
        return built
    try:
        forced = forced_compaction(events)
    except ValueError:
        return _does_not_fit()
    if forced:
        # The model refused this request, so its count would say nothing new.
        return _reduced(events, given, built)
    return Send(built) if built.estimate <= given.limit else Count(built)


def plan_counted(
    events: Sequence[Event], given: PlanInput, asked: Count, tokens: int
) -> Plan | Failure:
    """Give what the context step does with the request `asked` holds, of `tokens`."""
    built = replace(asked.built, estimate=tokens)
    if tokens <= given.limit:
        return Send(built)
    # A smaller form of the request holds much the same text.
    counted = Rate(tokens * 11, built.size_bytes * 10)
    return _reduced(events, replace(given, counted=counted), built)


def _reduced(events: Sequence[Event], given: PlanInput, built: Built) -> Plan | Failure:
    # What makes room, for a request that does not fit or that the model
    # refused. After a refusal only a summary helps, and an earlier reduction
    # does not stand in its way.
    too_large = TooLarge(built.estimate, given.limit)
    try:
        found = reductions_in_force(events)
        forced = forced_compaction(events)
        reduced_last = _reduced_since_news(events)
    except ValueError:
        return _does_not_fit()
    if reduced_last and not forced:
        return too_large
    cut = _recent_cut(events, given, found)
    if isinstance(cut, Failure):
        return cut
    if cut is None:
        return too_large
    if not forced and cut > found.trim_upto:
        # Measured as the next build shows it, once the trim is saved after
        # every event so far: every reply then loses its reasoning.
        after = replace(found, trim_upto=cut, newest=_after_all(events))
        trimmed = _build(events, given, after)
        if isinstance(trimmed, Failure):
            return trimmed
        if trimmed.estimate <= _after_mark(given):
            return Trim(cut, trimmed)
    places = [place for place in built.places if found.cut < place <= cut]
    compact = _helpful_compaction(events, given, found, cut, places)
    return too_large if compact is None else compact


def _build(
    events: Sequence[Event], given: PlanInput, reductions: Reductions | None
) -> Built | Failure:
    try:
        rules = rules_in_force(events)
    except ValueError:
        return _does_not_fit()
    rules = replace(rules, repair=given.repair)
    if reductions is not None:
        rules = replace(rules, reductions=reductions)
    built = build_with(
        events, given.front, given.context, given.model, given.limit, rules
    )
    return built if isinstance(built, Failure) else _by_count(built, given)


def _by_count(built: Built, given: PlanInput) -> Built:
    # The model's own count says more than the estimate, which is on the safe
    # side and would call a form too large that is not.
    if given.counted is None:
        return built
    tokens = tokens_at(given.counted, built.size_bytes)
    return replace(built, estimate=min(built.estimate, tokens))


def _reduced_since_news(events: Sequence[Event]) -> bool:
    # No second reduction until a step or a message of yours gives the
    # reduced history something new.
    for event in reversed(events):
        if event.type == CONTEXT_TRIMMED:
            return True
        if event.type == COMPACTION and summary_of(from_stored(Reply, event.payload)):
            return True
        if event.type in (MODEL_RESPONSE, USER_MESSAGE):
            return False
    return False


def _recent_cut(
    events: Sequence[Event], given: PlanInput, found: Reductions
) -> int | Failure | None:
    """Give the cut at the start of the recent part, or None with no place for one.

    Walking back over the places above the cut in force, the cut is the
    oldest from which the history to the end fits in the recent part's
    share of the room. It is the newest place when even that does not fit.
    The history is measured whole, since the recent part is kept word for
    word, and with no reasoning, since every reply then comes before a
    reduction.
    """
    measured = replace(found, trim_upto=0, newest=_after_all(events))
    built = _build(events, given, measured)
    if isinstance(built, Failure):
        return built
    # A place counts only when the history before it shows something, or a
    # summary call would be asked to sum up nothing.
    shown = [seq for seq, size in built.sizes if size > 0]
    first = shown[0] if shown else None
    places = [
        place
        for place in built.places
        if place > found.cut and first is not None and place > first
    ]
    if not places:
        return None
    room = room_of(given.front, given.context, given.limit)
    share = room * given.context.keep_recent_permille // 1_000
    fixed = fixed_rate(given.context.estimate_bytes_per_token)
    # The sizes are added from the newest event back, once, and each place
    # is passed on the way.
    newest_first = sorted(built.sizes, reverse=True)
    cut, tail, taken = places[-1], 0, 0
    for place in reversed(places):
        while taken < len(newest_first) and newest_first[taken][0] >= place:
            tail += newest_first[taken][1]
            taken += 1
        if tokens_at(fixed, tail) > share:
            break
        cut = place
    return cut


def _helpful_compaction(
    events: Sequence[Event],
    given: PlanInput,
    found: Reductions,
    cut: int,
    places: Sequence[int],
) -> Compact | Failure | None:
    """Give the compaction at `cut`, or None when none fits or none would help.

    A summary does not help when what stays word for word does not fit
    beside it: the summary call would be paid for and the run would still
    stop.
    """
    summed = _after_a_summary(events, given, found, cut)
    if isinstance(summed, Failure):
        return summed
    if summed > given.limit:
        return None
    return _compaction(events, given, found, cut, places)


def _after_a_summary(
    events: Sequence[Event], given: PlanInput, found: Reductions, cut: int
) -> int | Failure:
    """Give the estimate of the next step's request once a summary cut at `cut`.

    The summary stands in at the longest it may be, so the estimate is on
    the safe side, and every reply then loses its reasoning, as after any
    reduction.
    """
    share = summary_share(given.front, given.context, given.limit)
    longest = "x" * (share * given.context.estimate_bytes_per_token)
    saved_at = _after_all(events)
    summed = replace(
        found, cut=cut, summary=longest, newest=saved_at, compacted=saved_at
    )
    rules = HistoryRules(summed, cut, repair=given.repair)
    built = build_with(
        events, given.front, given.context, given.model, given.limit, rules
    )
    return built if isinstance(built, Failure) else _by_count(built, given).estimate


def _after_all(events: Sequence[Event]) -> int:
    # The seq of a reduction saved after every event so far.
    return (events[-1].seq if events else 0) + 1


def _after_mark(given: PlanInput) -> int:
    # After a reduction the estimate must leave the share of the room that
    # `after_reduction_permille` does not take, so the request then grows
    # for many steps before the next reduction.
    room = room_of(given.front, given.context, given.limit)
    free = 1_000 - given.context.after_reduction_permille
    return given.limit - (-(-room * free // 1_000))


def _compaction(
    events: Sequence[Event],
    given: PlanInput,
    found: Reductions,
    cut: int,
    places: Sequence[int],
) -> Compact | Failure | None:
    """Give the first form of the summary request that fits the model's window.

    The plain form shows the history as it is in force. The shorter form
    stubs every result below the cut and cuts each message of yours to a
    result's share. The shortest leaves out the oldest steps, place by
    place, up to the cut itself when a summary is in force, which that
    form then carries on alone. With none in force it stops at the last
    place before the cut, since the instruction alone asks the model to
    sum up nothing.
    """
    share = min(
        summary_share(given.front, given.context, given.limit), given.step_output
    )
    window = given.model.profile.window
    for rules in summary_forms(found, cut, places, given.repair):
        request = summary_request(
            events, given.front, given.context, given.model, given.limit, rules, cut
        )
        if isinstance(request, Failure):
            return request
        request = _by_count(request, given)
        # A form fits when the window leaves at least the summary's share,
        # and the call is given the rest, up to the step's own, to reason in.
        allowed = min(given.step_output, window - request.estimate)
        if allowed >= share:
            return Compact(cut, request, allowed)
    return None


def summary_forms(
    found: Reductions, cut: int, places: Sequence[int], repair: RepairShown | None
) -> list[HistoryRules]:
    """Give the forms of a summary request at `cut`, in the order they are tried.

    `places` are the places for a cut above the cut in force and up to
    `cut`, from the step's request.
    """
    plain = HistoryRules(found, found.cut, repair=repair)
    shorter = HistoryRules(
        replace(found, trim_upto=cut),
        found.cut,
        stub_over=None,
        cut_yours=True,
        repair=repair,
    )
    forms = [plain, shorter]
    shown = [p for p in places if p < cut or found.summary is not None]
    forms.extend(replace(shorter, start=place) for place in shown)
    return forms


def _does_not_fit() -> Failure:
    return Failure(
        kind="fatal",
        effect="none",
        message="A reduction event of the session does not fit.",
        source="context_plan",
    )
