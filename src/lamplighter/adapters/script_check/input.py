"""The one argument a check script gets: the run's result as JSON, cut to fit.

A wake test gets its occurrence instead, which always fits.
"""

from collections.abc import Callable, Sequence

from lamplighter.ports import (
    Change,
    JobResult,
    JsonObject,
    JsonValue,
    ToolReads,
    saved_json,
)

# One argument may be at most 131,071 bytes on Linux, and macOS caps only
# the total, at 1 MiB. This leaves room for the script beside it.
MOST_INPUT_BYTES = 100_000
# Long enough for a mail or a page, and 25 of them still fit.
MOST_ARGUMENT_CHARS = 4_000


def check_input(result: JobResult, reads_reply: bool) -> str:
    """Give the input object as compact JSON, keys sorted, within 100,000 bytes.

    The reply is in it only for a check that reads it. When the object is
    too large, the reply is cut first, to the longest front that fits, and
    marked. When the changes alone do not fit, the reply is empty and
    marked, and the newest changes that fit are kept, marked too. A reply
    that was empty to begin with is never marked as cut. The reads are
    never cut: there is one short entry for each tool. A long argument of
    a change always is, and says so at its end. A command is among the
    changes and is counted among the reads, since it may be either.
    """
    base: JsonObject = {
        "v": 1,
        "job_id": result.job_id,
        "attempt": result.attempt,
        "reads": [_reads(each) for each in _looks(result)],
    }
    changes = [_change(change) for change in result.changes]
    reply = result.reply if reads_reply else None
    whole = _text(base, changes, reply, reply_cut=False)
    if _fits(whole):
        return whole
    if reply and _fits(_text(base, changes, "", reply_cut=True)):
        return _longest(
            len(reply), lambda n: _text(base, changes, reply[:n], reply_cut=True)
        )
    kept = None if reply is None else ""
    cut_base: JsonObject = {**base, "changes_cut": True}
    return _longest(
        len(changes),
        lambda n: _text(
            cut_base, changes[len(changes) - n :], kept, reply_cut=bool(reply)
        ),
    )


def wake_input(job_id: str, due_at: str) -> str:
    """Give a wake test's input object as compact JSON, keys sorted."""
    return saved_json({"v": 1, "job_id": job_id, "due_at": due_at})


def _change(change: Change) -> JsonObject:
    item: JsonObject = {
        "tool": change.tool,
        "target": change.target,
        "happened": change.happened,
        "is_error": change.is_error,
        "arguments": {
            name: _shortened(value) for name, value in change.arguments.items()
        },
    }
    if change.command is not None:
        item["command"] = change.command
    return item


def _shortened(value: JsonValue) -> JsonValue:
    # A long text, such as a file's, is cut and marked, so that one change does
    # not take the room of the others. A list or an object is given as its JSON
    # then, since a cut one is neither.
    text = value if isinstance(value, str) else saved_json(value)
    if len(text) <= MOST_ARGUMENT_CHARS:
        return value
    return f"{text[:MOST_ARGUMENT_CHARS]} (cut)"


def _looks(result: JobResult) -> list[ToolReads]:
    # A command may read, and no list of commands says which do. The ledger has
    # each as a change, so a check that asks whether the run looked anything up
    # would fail one that did all its work with a single command.
    commands = [each for each in result.changes if each.command is not None]
    tools = {each.tool for each in commands}
    counted = [each for each in result.reads if each.tool not in tools]
    for tool in tools:
        ran = [each for each in commands if each.tool == tool]
        worked = sum(each.happened is True and not each.is_error for each in ran)
        counted.append(ToolReads(tool, worked, len(ran) - worked))
    return sorted(counted, key=lambda each: each.tool)


def _reads(reads: ToolReads) -> JsonObject:
    return {"tool": reads.tool, "worked": reads.worked, "failed": reads.failed}


def _text(
    base: JsonObject,
    changes: Sequence[JsonValue],
    reply: str | None,
    reply_cut: bool,
) -> str:
    whole: JsonObject = {**base, "changes": list(changes)}
    if reply is not None:
        whole["reply"] = reply
        if reply_cut:
            whole["reply_cut"] = True
    return saved_json(whole)


def _fits(text: str) -> bool:
    return len(text.encode("utf-8")) <= MOST_INPUT_BYTES


def _longest(most: int, make: Callable[[int], str]) -> str:
    """Give `make(n)` for the largest n from 0 to `most` that fits.

    The caller has seen that `make(0)` fits. The size grows with n, so a
    search by halves finds the largest.
    """
    low, high = 0, most
    while low < high:
        middle = (low + high + 1) // 2
        if _fits(make(middle)):
            low = middle
        else:
            high = middle - 1
    return make(low)
