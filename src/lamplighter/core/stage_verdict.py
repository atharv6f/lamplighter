"""What a stage's report found: within limits or why not, and what it counted."""

from dataclasses import dataclass

from lamplighter.ports import JsonObject, ReportWhy


@dataclass(frozen=True, slots=True)
class StageVerdict:
    """A report's finding. `why` is None exactly when it is within limits."""

    why: ReportWhy | None
    numbers: JsonObject
