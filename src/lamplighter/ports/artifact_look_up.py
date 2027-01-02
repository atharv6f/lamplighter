"""The record of a look-up that filled a table of a sheet, so it can be run again."""

from dataclasses import dataclass

from lamplighter.ports.json_value import JsonObject

# The most that one sheet keeps. Each is one call at a press of "Update now", made
# one after another.
MOST_LOOK_UPS = 20


@dataclass(frozen=True, slots=True)
class FilledColumn:
    """A column by its part's id, and where its cell is in each thing found.

    `found_at` are the names on the way, with a dot between them, such as
    `start.dateTime`.
    """

    column: str
    found_at: str


@dataclass(frozen=True, slots=True)
class SavedLookUp:
    """One call of a read tool, and how its answer became the rows of a table.

    `table` is the part's id. `rows_at` is where the list is in the answer, and
    empty when the answer is the list. `takes_out_rest` says that a row the
    answer no longer has leaves the table. `session_id` is the run that made it,
    and `looked_at` when its tool answered last. `only_here` says that a press of
    "Update now" asked an account that only models on this Mac may read.
    """

    table: str
    tool: str
    arguments: JsonObject
    rows_at: str
    columns: tuple[FilledColumn, ...]
    takes_out_rest: bool
    session_id: str
    looked_at: str
    only_here: bool = False

    def same_call(self, other: "SavedLookUp") -> bool:
        """Say whether both look the same thing up for the same table."""
        return (self.table, self.tool, self.arguments, self.rows_at) == (
            other.table,
            other.tool,
            other.arguments,
            other.rows_at,
        )
