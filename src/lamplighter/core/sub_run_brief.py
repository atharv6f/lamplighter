"""What a parent's call saves for the child it starts: the brief and the limits."""

from dataclasses import dataclass

from lamplighter.core.limits import time_left_ms
from lamplighter.core.run_limits import RunLimits
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, SavedIntent
from lamplighter.core.sub_run_kinds import SubRunKind
from lamplighter.ports import BlobHandle, JsonObject, from_stored, to_plain


@dataclass(frozen=True, slots=True)
class SubRunBrief:
    """Everything the child of one call is given, saved in the call's intent.

    `child` is the child's session id, `kind` the sub-run's kind and `text`
    its one message. The four `max_` values are the child's limits, None for
    one it does not have. They are worked out once at the start and read
    back from the intent ever after, so a child resumed after a kill keeps
    the limits it began with. `depth` is the child's depth. `settings` are
    what the child's tools are built with, such as a reader's site, saved
    for the same reason. `inputs` are the blobs the text names, such as a
    reviewer's diff: kept here whole, the store's sweep sees them in use
    while the child may still read them.
    """

    child: str
    kind: str
    text: str
    max_steps: int
    max_seconds: int | None
    max_tokens: int | None
    max_micro_dollars: int | None
    depth: int
    settings: JsonObject
    # An intent saved before a brief had inputs has none.
    inputs: tuple[BlobHandle, ...] = ()


def child_limits(kind: SubRunKind, view: RunView, spec: RunSpec) -> RunLimits:
    """Give the child's limits: the kind's steps, and what the parent has left.

    Steps are the kind's alone, since a child's model calls are not the
    parent's steps. The seconds are whole seconds, rounded down. A limit the
    parent does not have, its child does not have either.
    """
    seconds = None if spec.max_seconds is None else time_left_ms(view, spec) // 1000
    return RunLimits(
        steps=kind.max_steps,
        seconds=seconds,
        tokens=_left(spec.max_tokens, view.used_tokens),
        micro_dollars=_left(spec.max_micro_dollars, view.used_micro_dollars),
    )


def _left(limit: int | None, used: int) -> int | None:
    return None if limit is None else max(0, limit - used)


def brief_payload(brief: SubRunBrief) -> JsonObject:
    """Give the brief as the plain data its intent saves under `sub_run`."""
    plain = to_plain(brief)
    if not isinstance(plain, dict):
        raise ValueError("a brief is a record")
    # A brief that names no blob saves no inputs, as one saved before any
    # brief could, so an explorer's or a reader's intent keeps its shape.
    if not brief.inputs:
        return {key: value for key, value in plain.items() if key != "inputs"}
    return plain


def brief_of(intent: SavedIntent) -> SubRunBrief | None:
    """Give the brief an intent saved, or None for an intent of no sub-run.

    Raises ValueError for a `sub_run` that does not fit, since only this
    code writes it.
    """
    saved = intent.payload.get("sub_run")
    if saved is None:
        return None
    return from_stored(SubRunBrief, saved)
