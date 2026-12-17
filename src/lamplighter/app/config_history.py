"""Each stored config as the owner link lists it: in use or not, since when, and why.

It is read from the rollout rows alone: the store of configs gives only
which ids are stored.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from lamplighter.ports import (
    Approval,
    CandidateRow,
    MoveRow,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutRow,
    RolloutState,
)
from lamplighter.ports.owner_records import StoredConfig, WhoApproved


@dataclass(frozen=True, slots=True)
class _PutInUse:
    # The last row that put a config in use: when, and what approved it.
    at: str
    approval: Approval
    unmeasured: bool


def stored_configs(
    ids: Collection[str], rows: Sequence[RolloutRow], state: RolloutState
) -> tuple[StoredConfig, ...]:
    """Give every stored config, the one last put in use first.

    Configs never put in use, such as a candidate still on trial, follow,
    the newest candidate first and then by id.
    """
    last = _last_put_in_use(rows)
    candidates = _candidates(rows)
    listed = [
        _stored(config_id, last.get(config_id), candidates, state) for config_id in ids
    ]
    order = {config_id: place for place, config_id in enumerate(candidates)}
    return tuple(
        sorted(
            listed,
            key=lambda each: (
                each.since or "",
                order.get(each.id, -1),
                each.id,
            ),
            reverse=True,
        )
    )


def _stored(
    config_id: str,
    put: _PutInUse | None,
    candidates: dict[str, CandidateRow],
    state: RolloutState,
) -> StoredConfig:
    candidate = candidates.get(config_id)
    unmeasured = (put is not None and put.unmeasured) or (
        candidate is not None and candidate.body.unmeasured
    )
    return StoredConfig(
        id=config_id,
        in_use=config_id == state.active,
        since=None if put is None else put.at,
        put_in_use_by=None if put is None else _who(put.approval),
        candidate=candidate is not None,
        not_measured=unmeasured,
        out_of_use=config_id in state.out_of_use,
    )


def _last_put_in_use(rows: Sequence[RolloutRow]) -> dict[str, _PutInUse]:
    # Later rows overwrite earlier ones, so each config keeps its last.
    found: dict[str, _PutInUse] = {}
    for row in rows:
        if isinstance(row, OverrideRow):
            body = row.body
            found[body.config] = _PutInUse(row.at, body.approved_by, body.unmeasured)
        elif isinstance(row, MoveRow):
            moved = row.body
            if isinstance(moved, PromotedMove) and moved.candidate is not None:
                found[moved.candidate] = _PutInUse(row.at, moved.approved_by, False)
            elif isinstance(moved, RevertedMove):
                found[moved.to] = _PutInUse(row.at, moved.approved_by, False)
    return found


def _candidates(rows: Sequence[RolloutRow]) -> dict[str, CandidateRow]:
    # In the order they were made, so the newest is last.
    return {row.body.candidate: row for row in rows if isinstance(row, CandidateRow)}


def _who(approval: Approval) -> WhoApproved:
    return WhoApproved(by=approval.kind, rule=approval.rule)
