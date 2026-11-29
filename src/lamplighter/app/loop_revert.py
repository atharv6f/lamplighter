"""`loop revert`: the config in use before, or one named, made active again."""

from collections.abc import Sequence
from pathlib import Path

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.folder_writes import (
    draft_differs,
    write_owed,
    writes_done_file,
)
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_try import SHOWN
from lamplighter.app.stored_configs import LEAST_PREFIX
from lamplighter.ports import (
    Approval,
    Failure,
    MoveRow,
    RevertedMove,
    RolloutRow,
    rollout_state,
    utc_text,
)

# A revert is built again when another row lands between its read and
# its append, as the service's may. Three tries is far more than two
# writers make at once.
_TRIES = 3
# The kinds the ledger's rules refuse with. Any other is of the ledger
# itself, and building the row again would not help.
_RULE_REFUSALS = ("conflict", "invalid_input")


async def revert(parts: LoopParts, named: str | None) -> int:
    """Make `state.revert_to` active again, or the config `named`, asking nothing.

    `named` is a config that has been active, by its whole id or a start
    of at least `LEAST_PREFIX` characters. One `reverted` row is
    appended, built from the rows read; when a rule of the ledger refuses
    it because another row landed first, the rows are read again and the
    row is built once more, up to three tries. A row that is found in the
    ledger after a failed answer counts as added. Then your folder is
    written back, as `owed_writes` says.
    """
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    for attempt in range(_TRIES):
        row = _revert_row(parts, rows, named)
        if isinstance(row, str):
            return parts.refuse(row)
        refused = await parts.rollout.append(row)
        if refused is None:
            return await _reverted(parts, rows, row)
        again = await parts.rollout.rows()
        if isinstance(again, Failure):
            return parts.refuse(refused.message)
        if any(r.row_id == row.row_id for r in again):
            # The row was written whole though the answer was a failure,
            # as the ledger allows: the revert is done, and done once.
            return await _reverted(parts, rows, row)
        if refused.kind not in _RULE_REFUSALS or len(again) == len(rows):
            return parts.refuse(refused.message)
        if attempt + 1 < _TRIES:
            print(
                "Another row landed first, so the revert is built again.",
                file=parts.out,
            )
        rows = again
    return parts.refuse(
        f"Other rows landed first {_TRIES} times, so nothing was reverted. Try again."
    )


def _revert_row(
    parts: LoopParts, rows: Sequence[RolloutRow], named: str | None
) -> MoveRow | str:
    state = rollout_state(rows)
    if state.active is None:
        return NO_CONFIG
    if named is None:
        to = state.revert_to
        if to is None:
            return "No config was in use before this one."
    else:
        to = _was_active(state.history, named)
        if to is None:
            return (
                f"No config that has been in use is named {named[:64]!r}. Give at"
                f" least {LEAST_PREFIX} characters of its id."
            )
    if to == state.active:
        return f"Config {to[:SHOWN]} is the config in use."
    return MoveRow(
        kind="move",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=RevertedMove(
            stage="reverted",
            candidate=None,
            approved_by=Approval(kind="you", rule=None),
            to=to,
            leaves=state.active,
        ),
    )


def _was_active(history: Sequence[str], named: str) -> str | None:
    found = [
        config
        for config in history
        if len(named) >= LEAST_PREFIX and config.startswith(named)
    ]
    return found[0] if len(found) == 1 else None


async def _reverted(parts: LoopParts, rows: Sequence[RolloutRow], row: MoveRow) -> int:
    body = row.body
    assert isinstance(body, RevertedMove)
    rollout = rollout_state(rows).rollout
    print(
        f"Config {body.to[:SHOWN]} is in use again. Runs still open on config"
        f" {body.leaves[:SHOWN]} end at the service's next look.",
        file=parts.out,
    )
    if rollout is not None:
        print(
            f"That ended the rollout of candidate {rollout.candidate[:SHOWN]}.",
            file=parts.out,
        )
    own_dir = Path(parts.place.own_dir)
    failed = await write_owed(
        parts.rollout,
        parts.configs,
        own_dir,
        writes_done_file(parts.place.store.dir),
        parts.ids,
        parts.out,
        parts.errors,
    )
    if failed is not None:
        return parts.refuse(failed.message)
    active = await parts.configs.get(body.to)
    if isinstance(active, Failure):
        return parts.refuse(active.message)
    note = draft_differs(parts.settings_file, active)
    if note is not None:
        print(note, file=parts.out)
    return 0
