"""The footer's Undo and Cannot undo lines: how to undo the run, and what cannot be.

They are worked out when the run ends, from the run's rows and the
undoer, so the Cannot undo line gives the reasons the plan of the Undo
line's command would give for its "cannot undo" heading.
"""

from collections.abc import Sequence

from lamplighter.core.claim_check import SHELL
from lamplighter.core.reply_footer import one_line
from lamplighter.core.run_view import RunView
from lamplighter.core.undo_plan import cannot_undo_reason, undo_scope
from lamplighter.ports import Effect, Failure, Undoer

# The recipes that hold all an undo needs: a file tool's, and a command's
# copy of the folder. `no_copy` is a command's that was too large to copy.
WHOLE_RECIPES = ("remove_file", "restore_file", "restore_tree")


async def undo_lines(
    session_id: str, view: RunView, effects: Sequence[Effect], undoer: Undoer | None
) -> list[str] | Failure:
    """Give the open run's Undo and Cannot undo lines, each when it has one.

    `effects` are the session's rows. A process with no undoer, such as a
    trial of the bench, cannot undo, so it gives neither line.
    """
    if undoer is None:
        return []
    replies = {call.reply_seq for call in view.calls}
    scope = undo_scope(
        effect for effect in effects if effect.action.reply_seq in replies
    )
    lines: list[str] = []
    if any(_has_whole_recipe(effect) for effect in scope):
        lines.append(
            f"[Undo at the Mac: lamplighter undo {session_id} {view.run_number}]"
        )
    reasons: list[tuple[str, bool]] = []
    for effect in scope:
        change_set = await undoer.changes(effect)
        if isinstance(change_set, Failure):
            return change_set
        reason = cannot_undo_reason(effect, change_set)
        if reason is not None:
            reasons.append((reason, effect.action.tool == SHELL))
    if reasons:
        lines.append(f"[Cannot undo: {cannot_undo_phrases(reasons)}.]")
    return lines


def cannot_undo_phrases(reasons: Sequence[tuple[str, bool]]) -> str:
    """Give one phrase a reason, with a count and a noun, as `1 command, <reason>`.

    Each reason comes with whether its change was a command. Commands and
    other changes with the same reason are counted apart, since their
    nouns differ. The phrases are in the order their reasons first come,
    and a semicolon parts them, since a reason may hold a comma.
    """
    counts: dict[tuple[str, bool], int] = {}
    for reason in reasons:
        counts[reason] = counts.get(reason, 0) + 1
    return "; ".join(
        f"{count} {_noun(is_command, count)}, {one_line(reason)}"
        for (reason, is_command), count in counts.items()
    )


def _has_whole_recipe(effect: Effect) -> bool:
    return effect.undo is not None and effect.undo.get("kind") in WHOLE_RECIPES


def _noun(is_command: bool, count: int) -> str:
    noun = "command" if is_command else "change"
    return noun if count == 1 else f"{noun}s"
