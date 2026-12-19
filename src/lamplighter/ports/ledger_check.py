"""The rules a row keeps to enter the book of experiments, shared by every adapter.

A row is read back with the same check that lets it in, so no row that
was let in can make the book unreadable.
"""

import re
from collections.abc import Sequence
from datetime import date
from typing import cast

from lamplighter.ports.experiment_ledger import (
    AUDIT_ROW_VERSION,
    AuditBody,
    AuditRow,
    BakeoffBody,
    BakeoffRow,
    CorrectionRow,
    DecisionRow,
    LedgerRow,
    PlanRow,
    PlantedBody,
    PlantedRow,
    RunSetRow,
    StartRow,
)
from lamplighter.ports.failure import Failure, FailureKind
from lamplighter.ports.json_text import canonical_json, read_saved_json
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.plain import from_plain
from lamplighter.ports.screen_row_rules import screen_row_fault, screen_row_refused
from lamplighter.ports.screen_rows import (
    SCREEN_ROWS,
    ScreenDatasetRow,
    ScreenFitRow,
    ScreenMarkRow,
    ScreenRow,
    ScreenTestRow,
)
from lamplighter.ports.value_rules import is_hash, is_id, is_job_id
from lamplighter.ports.verdict import CLAIMS, CLAIMS_CHECK_HASH, is_check_name

# The answers a comparison row may give, as the bake-off's rule words them.
_VERDICTS = ("better", "worse", "no_clear_difference")

SOURCE = "experiment_ledger"
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MOST_NAME = 40
_ROWS: dict[str, type[LedgerRow]] = {
    "plan": PlanRow,
    "start": StartRow,
    "run_set": RunSetRow,
    "decision": DecisionRow,
    "correction": CorrectionRow,
    "bakeoff": BakeoffRow,
    "planted": PlantedRow,
    "audit": AuditRow,
    "screen_mark": ScreenMarkRow,
    "screen_dataset": ScreenDatasetRow,
    "screen_fit": ScreenFitRow,
    "screen_test": ScreenTestRow,
}
# How many config ids a row of each kind names. A run set of a baseline
# harness names none.
_CONFIG_IDS: dict[str, tuple[int, ...]] = {
    "plan": (2,),
    "start": (1,),
    "run_set": (0, 1),
    "decision": (2,),
    "correction": (0,),
    "bakeoff": (0,),
    "planted": (0,),
    "audit": (0,),
    "screen_mark": (0,),
    "screen_dataset": (0,),
    "screen_fit": (0,),
    "screen_test": (0,),
}
# The fewest planted cases of each kind whose counts say anything.
LEAST_WRONG_CASES = 5
LEAST_RIGHT_CASES = 2


def read_row(text: str) -> LedgerRow:
    """Give the row a line holds. Raises ValueError unless it is a row of its version.

    Every kind is at version 1 but the audit's, at `AUDIT_ROW_VERSION`. An
    audit row of version 1 is read as of the new version, with its new
    fields at their defaults.
    """
    plain = read_saved_json(text)
    kind = plain.get("kind") if isinstance(plain, dict) else None
    if not isinstance(kind, str) or kind not in _ROWS:
        raise ValueError(f"{kind!r} is not a kind of row")
    if kind == "audit" and isinstance(plain, dict):
        plain = _audit_upcast(plain)
    row = from_plain(_ROWS[kind], plain)
    fault = _shape_fault(row)
    if fault is not None:
        raise ValueError(fault)
    return row


def _audit_upcast(plain: JsonObject) -> JsonObject:
    # A label from before the sample was marked and before runs had
    # reasons for a second look: it was of the sample, and its run had none.
    body = plain.get("body")
    if plain.get("v") != 1 or not isinstance(body, dict):
        return plain
    return {
        **plain,
        "v": AUDIT_ROW_VERSION,
        "body": {**body, "sampled": True, "second_look": []},
    }


def row_text(row: LedgerRow) -> str:
    """Give the one line a row is written as, without its newline."""
    return canonical_json(row)


def refused_row(rows: Sequence[LedgerRow], row: LedgerRow) -> Failure | None:
    """Give why the row may not be added after these rows, or None.

    The rules are tried in order and the first that applies answers: the
    row's shape, a row id already used, a second plan, start, run set or
    decision, a start or run set that does not agree with its plan, a
    decision without its plan and run sets, a decision with the wrong
    count of held-out uses, and a correction of a row that is not there.

    A planted row is refused when its counts are not those of its cases,
    its case names repeat or break the rule of a job id, or it has fewer
    than 5 wrong cases or 2 right ones.

    An audit row is refused, as `conflict`, when a row already there labels
    the same session and run, in any week.

    A bake-off row is refused when it is a second rule row that does not
    name the latest as the one it replaces and say why, or a first one
    that names one; a candidate or soak row whose rule hash or capture
    set hash is not the latest rule row's; or a chosen choice row whose
    winner has no passing soak row under the same rule.

    A screen job's rows keep their own rules, in `screen_row_refused`.
    """
    try:
        read_row(row_text(row))
    except ValueError as error:
        return _refused("invalid_input", f"The row is not one of the book's: {error}")
    if any(r.row_id == row.row_id for r in rows):
        return _refused("conflict", f"The row id {row.row_id} is already used.")
    if isinstance(row, SCREEN_ROWS):
        return screen_row_refused(rows, row)
    if isinstance(row, AuditRow) and _labelled(
        rows, row.body.session_id, row.body.run_id
    ):
        return _refused("conflict", "That run is labelled already.")
    if _taken(rows, row):
        return _refused("conflict", f"The {row.kind} row of {_who(row)} is there.")
    disagrees = _disagrees(rows, row)
    if disagrees is not None:
        return _refused("invalid_input", disagrees)
    if isinstance(row, DecisionRow):
        uses = held_out_uses([*rows, row])
        if row.body.held_out_uses != uses:
            return _refused("invalid_input", f"The held-out uses are {uses}.")
    if isinstance(row, CorrectionRow) and not any(
        r.row_id == row.body.corrects and r.experiment == row.experiment for r in rows
    ):
        return _refused("invalid_input", "The row to correct is not in the book.")
    return None


def _labelled(rows: Sequence[LedgerRow], session_id: str, run_id: str) -> bool:
    """Say whether an audit row labels the run, known by its session and run id."""
    return any(
        isinstance(r, AuditRow)
        and (r.body.session_id, r.body.run_id) == (session_id, run_id)
        for r in rows
    )


def held_out_uses(rows: Sequence[LedgerRow]) -> int:
    """Count the experiments with a side started on the held-out set."""
    return len(
        {
            r.experiment
            for r in rows
            if isinstance(r, StartRow) and r.body.split == "held_out"
        }
    )


def _shape_fault(row: LedgerRow) -> str | None:
    if row.v != (AUDIT_ROW_VERSION if isinstance(row, AuditRow) else 1):
        return f"version {row.v}"
    if len(row.config_ids) not in _CONFIG_IDS[row.kind]:
        return f"a {row.kind} row with {len(row.config_ids)} config ids"
    if isinstance(row, (BakeoffRow, PlantedRow, AuditRow, *SCREEN_ROWS)):
        return _own_fault(row)
    loose = isinstance(row, RunSetRow) and not row.experiment
    # A correction of a loose run set has the run set's empty experiment.
    unnamed = loose or (isinstance(row, CorrectionRow) and not row.experiment)
    if not unnamed and not _named(row.experiment):
        return f"the experiment name {row.experiment!r}"
    if isinstance(row, StartRow) and row.body.run_set != _side_name(row):
        return f"a start of the run set {row.body.run_set!r}"
    if isinstance(row, RunSetRow):
        return _run_set_fault(row, loose)
    if isinstance(row, DecisionRow) and not isinstance(
        row.body.decision.get("rule_hash"), str
    ):
        return "a decision with no rule hash"
    return None


def _own_fault(
    row: BakeoffRow | PlantedRow | AuditRow | ScreenRow,
) -> str | None:
    # The kinds that belong to no experiment of the gate, or to a screen
    # job, each check their shape on their own.
    if isinstance(row, BakeoffRow):
        return _bakeoff_fault(row)
    if isinstance(row, PlantedRow):
        return _planted_fault(row)
    if isinstance(row, AuditRow):
        return _audit_fault(row)
    return screen_row_fault(row)


def _run_set_fault(row: RunSetRow, loose: bool) -> str | None:
    found = row.body.run_set
    name = found.get("run_set")
    if not all(isinstance(found.get(k), str) for k in ("split", "task_set_hash")):
        return "a run set with no split or task set hash"
    if type(found.get("trials_per_task")) is not int:
        return "a run set with no trials per task"
    if loose != (row.body.side == ""):
        return "a run set whose side does not fit its experiment"
    if loose and not (isinstance(name, str) and _named(name)):
        return f"a loose run set named {name!r}"
    if not loose and name != f"{row.experiment}--{row.body.side}":
        return f"a run set named {name!r} for its side"
    return None


def _bakeoff_fault(row: BakeoffRow) -> str | None:
    body = row.body
    if row.experiment:
        return f"a bakeoff row of the experiment {row.experiment!r}"
    if not is_hash(body.rule_hash):
        return "a bakeoff row with no rule hash"
    if body.stage == "soak" and _soak_passed(body) is None:
        return "a soak row with no stays_up result"
    named = all((body.server, body.model, body.weights_sha256))
    unnamed = not any((body.server, body.model, body.weights_sha256))
    if body.stage == "choice" and not (named if body.chosen else unnamed):
        return "a choice row whose winner does not fit whether one is chosen"
    if body.stage == "comparison" and not (named and _compared(body) is not None):
        return "a comparison row without its two models and its verdict"
    return None


def _planted_fault(row: PlantedRow) -> str | None:
    body = row.body
    if row.experiment:
        return f"a planted row of the experiment {row.experiment!r}"
    if not is_check_name(body.check) or not is_hash(body.check_hash):
        return "a planted row with no check name or hash"
    names = [case.case for case in body.cases]
    if len(set(names)) != len(names) or not all(is_job_id(name) for name in names):
        return "a planted row whose case names repeat or break the rule"
    if _planted_counts(body) != (body.wrong, body.caught, body.right, body.passed):
        return "a planted row whose counts are not those of its cases"
    if body.wrong < LEAST_WRONG_CASES or body.right < LEAST_RIGHT_CASES:
        return "a planted row with fewer than 5 wrong cases or 2 right ones"
    return None


def _audit_fault(row: AuditRow) -> str | None:
    body = row.body
    if row.experiment:
        return f"an audit row of the experiment {row.experiment!r}"
    if body.week != _iso_week_of(row.at):
        return f"an audit row of the week {body.week!r}, given at {row.at!r}"
    if not is_id(body.session_id) or not is_id(body.run_id):
        return "an audit row whose session or run id breaks the rule of an id"
    if not is_hash(body.packet_hash):
        return "an audit row whose packet hash is not a hash"
    if body.packet != audit_packet(body.session_id, body.run_id):
        return "an audit row whose packet is not that of its run"
    return _audit_check_fault(body)


def _iso_week_of(at: str) -> str | None:
    # The week a label was given in is the ISO week of its time's day in
    # UTC, so no label can be counted in a week it was not given in.
    try:
        year, week, _ = date.fromisoformat(at[:10]).isocalendar()
    except ValueError:
        return None
    return f"{year}-W{week:02d}"


def _audit_check_fault(body: AuditBody) -> str | None:
    # The same rules as a verdict's, so a label names a verdict that could
    # have passed the run.
    if body.check_id != CLAIMS and not is_check_name(body.check_id):
        return "an audit row whose check id is not claims or a name"
    if not is_hash(body.check_hash):
        return "an audit row whose check hash is not a hash"
    claims_hash = body.check_hash == CLAIMS_CHECK_HASH
    if body.check_id == CLAIMS and (
        not claims_hash or body.strength != "necessary_only"
    ):
        return "an audit row of the claim check with another hash or strength"
    if body.check_id != CLAIMS and claims_hash:
        return "an audit row of a check with the claim check's hash"
    return None


# The folder, below the store, of the audit's packets: one folder for each
# session, so a session's delete removes its packets whole.
AUDIT_FOLDER = "audit"


def audit_packet(session_id: str, run_id: str) -> str:
    """Give the path, below the store, of the text shown for a run's label."""
    return f"{AUDIT_FOLDER}/{session_id}/{run_id}.txt"


def _planted_counts(body: PlantedBody) -> tuple[int, int, int, int]:
    wrong = [case for case in body.cases if case.expect == "wrong"]
    right = [case for case in body.cases if case.expect == "right"]
    return (
        len(wrong),
        sum(case.outcome == "fail" for case in wrong),
        len(right),
        sum(case.outcome == "pass" for case in right),
    )


def _compared(body: BakeoffBody) -> tuple[str, str, str] | None:
    # The model in use a comparison row names, when it names one whole
    # and gives one of the three verdicts.
    against = body.criteria.get("against")
    if body.criteria.get("verdict") not in _VERDICTS or not isinstance(against, dict):
        return None
    named = tuple(against.get(key) for key in ("server", "model", "weights_sha256"))
    if not all(isinstance(part, str) and part for part in named):
        return None
    return cast(tuple[str, str, str], named)


def _soak_passed(body: BakeoffBody) -> bool | None:
    found = body.criteria.get("stays_up")
    passed = found.get("passed") if isinstance(found, dict) else None
    return passed if isinstance(passed, bool) else None


def _taken(rows: Sequence[LedgerRow], row: LedgerRow) -> bool:
    # One plan, one start and one run set for each side, and one decision.
    if isinstance(row, RunSetRow) and not row.experiment:
        return False
    if isinstance(row, CorrectionRow | BakeoffRow | PlantedRow | AuditRow):
        return False
    return any(
        r.kind == row.kind and r.experiment == row.experiment and _side(r) == _side(row)
        for r in rows
    )


def _disagrees(rows: Sequence[LedgerRow], row: LedgerRow) -> str | None:
    if isinstance(row, BakeoffRow):
        return _bakeoff_disagrees(rows, row.body)
    if isinstance(row, RunSetRow) and not row.experiment:
        split = row.body.run_set.get("split")
        return (
            "A loose run set may not use the held-out set."
            if split == "held_out"
            else None
        )
    plan = next(
        (r for r in rows if isinstance(r, PlanRow) and r.experiment == row.experiment),
        None,
    )
    if isinstance(row, StartRow):
        return _start_disagrees(plan, row)
    if isinstance(row, RunSetRow):
        return _run_set_disagrees(plan, rows, row)
    if isinstance(row, DecisionRow):
        return _decision_disagrees(plan, rows, row)
    return None


def _start_disagrees(plan: PlanRow | None, row: StartRow) -> str | None:
    if plan is None:
        return f"The experiment {row.experiment} has no plan."
    if row.body.split != plan.body.split:
        return "The start's split is not the plan's."
    if row.config_ids != (_planned_id(plan, row.body.side),):
        return "The start's config id is not the plan's for its side."
    return None


def _run_set_disagrees(
    plan: PlanRow | None, rows: Sequence[LedgerRow], row: RunSetRow
) -> str | None:
    side = row.body.side
    started = any(isinstance(r, StartRow) and _same_side(r, row) for r in rows)
    if plan is None or side == "" or not started:
        return f"The {side} side of {row.experiment} has not started."
    found: JsonObject = row.body.run_set
    planned = (plan.body.split, plan.body.task_set_hash, plan.body.trials_per_task)
    if (found["split"], found["task_set_hash"], found["trials_per_task"]) != planned:
        return "The run set's split, task set or trials per task are not the plan's."
    if row.config_ids != (_planned_id(plan, side),):
        return "The run set's config id is not the plan's for its side."
    return None


def _decision_disagrees(
    plan: PlanRow | None, rows: Sequence[LedgerRow], row: DecisionRow
) -> str | None:
    if plan is None or plan.body.rule_hash != row.body.decision["rule_hash"]:
        return f"The experiment {row.experiment} has no plan with this rule."
    sides = {
        r.body.side
        for r in rows
        if isinstance(r, RunSetRow) and r.experiment == row.experiment
    }
    if sides != {"baseline", "candidate"}:
        return f"The experiment {row.experiment} lacks a run set for a side."
    return None


def _bakeoff_disagrees(rows: Sequence[LedgerRow], body: BakeoffBody) -> str | None:
    rules = [
        r.body for r in rows if isinstance(r, BakeoffRow) and r.body.stage == "rule"
    ]
    latest = rules[-1] if rules else None
    if body.stage == "rule":
        return _rule_disagrees(latest, body)
    under = latest is not None and (body.rule_hash, body.capture_set_hash) == (
        latest.rule_hash,
        latest.capture_set_hash,
    )
    if not under:
        return f"The {body.stage} row is not under the latest rule."
    if body.chosen and not any(_passing_soak(r, body) for r in rows):
        return f"The winner {body.server} {body.model} has no passing soak row."
    if body.stage == "comparison":
        return _unmeasured(rows, body)
    return None


def _unmeasured(rows: Sequence[LedgerRow], comparison: BakeoffBody) -> str | None:
    # Both models of a comparison were measured under its rule row.
    against = _compared(comparison)
    if against is None:
        return "The comparison row names no model in use."
    tried = (comparison.server, comparison.model, comparison.weights_sha256)
    for named in (tried, against):
        if not any(_measured_as(r, comparison, named) for r in rows):
            return (
                f"The comparison names {named[0]} {named[1]}, which has no"
                " candidate row under its rule."
            )
    return None


def _measured_as(
    row: LedgerRow, under: BakeoffBody, named: tuple[str, str, str]
) -> bool:
    if not isinstance(row, BakeoffRow) or row.body.stage != "candidate":
        return False
    body = row.body
    return (body.rule_hash, body.capture_set_hash) == (
        under.rule_hash,
        under.capture_set_hash,
    ) and (body.server, body.model, body.weights_sha256) == named


def _rule_disagrees(latest: BakeoffBody | None, body: BakeoffBody) -> str | None:
    if latest is None:
        return "There is no rule row to replace." if body.replaces else None
    if body.replaces != latest.rule_hash or not body.why:
        return (
            "A rule row is there: a new one names the latest as the one it"
            " replaces, and says why."
        )
    return None


def _passing_soak(row: LedgerRow, choice: BakeoffBody) -> bool:
    if not isinstance(row, BakeoffRow) or row.body.stage != "soak":
        return False
    soak = row.body
    same = (
        soak.rule_hash,
        soak.capture_set_hash,
        soak.server,
        soak.model,
        soak.weights_sha256,
    ) == (
        choice.rule_hash,
        choice.capture_set_hash,
        choice.server,
        choice.model,
        choice.weights_sha256,
    )
    return same and _soak_passed(soak) is True


def _planned_id(plan: PlanRow, side: str) -> str:
    return plan.config_ids[0 if side == "baseline" else 1]


def _side(row: LedgerRow) -> str:
    if isinstance(row, StartRow | RunSetRow):
        return row.body.side
    return ""


def _same_side(start: StartRow, row: RunSetRow) -> bool:
    return start.experiment == row.experiment and start.body.side == row.body.side


def _side_name(row: StartRow) -> str:
    return f"{row.experiment}--{row.body.side}"


def _named(name: str) -> bool:
    return len(name) <= MOST_NAME and _NAME.fullmatch(name) is not None


def _who(row: LedgerRow) -> str:
    side = _side(row)
    return f"{row.experiment} {side}".strip()


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=SOURCE)
