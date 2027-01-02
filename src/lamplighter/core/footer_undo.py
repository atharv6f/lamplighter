"""The footer's Undo and Cannot undo lines: how to undo the run, and what cannot be.

They are worked out when the run ends, from the run's rows and the
undoer, so the Cannot undo line gives the reasons the plan of the Undo
line's command would give for its "cannot undo" heading.
"""

from collections.abc import Sequence

from lamplighter.core.claim_check import SHELL
from lamplighter.core.reply_footer import one_line
from lamplighter.core.run_changes import chain_replies
from lamplighter.core.run_view import RunView
from lamplighter.core.undo_plan import COMPENSATE, cannot_undo_reason, undo_scope
from lamplighter.ports import ChangeSet, Effect, Failure, Undoer

# The recipes that hold all an undo needs: a file tool's, a command's copy
# of the folder, and a connector's call that makes up for its change.
# `no_copy` is a command's that was too large to copy.
WHOLE_RECIPES = ("remove_file", "restore_file", "restore_tree", COMPENSATE)
NOT_WORKED_OUT = "its undo could not be worked out: {message}"


async def undo_lines(
    session_id: str, view: RunView, effects: Sequence[Effect], undoer: Undoer | None
) -> list[str]:
    """Give the open run's Undo and Cannot undo lines, each when it has one.

    For a repair, both cover every attempt of the chain, and the Undo line
    names the first attempt's run with `--and-later`, so one command
    takes back what any attempt did, held or not. `effects` are the
    session's rows. A process with no undoer, such as a
    trial of the bench, cannot undo, so it gives neither line. A change
    whose undo could not be worked out, such as when its copy could not be
    read, is named with the failure, so the reply is never held up by
    lines that are only advice.
    """
    if undoer is None:
        return []
    replies = chain_replies(view)
    scope = undo_scope(
        effect for effect in effects if effect.action.reply_seq in replies
    )
    lines: list[str] = []
    if any(_has_whole_recipe(effect) for effect in scope):
        lines.append(f"[Undo at the Mac: lamplighter undo {session_id} {_runs(view)}]")
    reasons: list[tuple[str, str]] = []
    for effect in scope:
        reason = _why_not(effect, await undoer.changes(effect))
        if reason is not None:
            noun = "command" if effect.action.tool == SHELL else "change"
            reasons.append((reason, noun))
    if reasons:
        lines.append(f"[Cannot undo: {cannot_undo_phrases(reasons)}.]")
    return lines


def _runs(view: RunView) -> str:
    if not view.earlier:
        return str(view.run_number)
    return f"{view.earlier[0].run_number} --and-later"


def cannot_undo_phrases(reasons: Sequence[tuple[str, str]]) -> str:
    """Give one phrase a reason, with a count and a noun, as `1 command, <reason>`.

    Each reason comes with the noun of its change, `command` or `change`.
    Commands and other changes with the same reason are counted apart,
    since their nouns differ. The phrases are in the order their reasons first come,
    and a semicolon parts them, since a reason may hold a comma.
    """
    counts: dict[tuple[str, str], int] = {}
    for reason in reasons:
        counts[reason] = counts.get(reason, 0) + 1
    return "; ".join(
        f"{count} {noun if count == 1 else noun + 's'}, {one_line(reason)}"
        for (reason, noun), count in counts.items()
    )


def _why_not(effect: Effect, change_set: ChangeSet | Failure) -> str | None:
    if isinstance(change_set, Failure):
        return NOT_WORKED_OUT.format(message=change_set.message)
    return cannot_undo_reason(effect, change_set)


def _has_whole_recipe(effect: Effect) -> bool:
    # A command that changed nothing has nothing to put back.
    undo = effect.undo
    return (
        undo is not None
        and undo.get("kind") in WHOLE_RECIPES
        and undo.get("changed") is not False
    )
