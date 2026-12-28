"""The undo of a change to a check: puts the check back as it was. A Compensator."""

from lamplighter.ports import (
    ByLamplighter,
    Clock,
    Compensated,
    Failure,
    JobPut,
    JobStore,
    JsonObject,
    check_changed_in,
    utc_text,
)

PUT_BACK = "The check is as it was before."
CHANGED_SINCE = (
    "The check was changed again since then, or deleted, so it stays as it is."
)


class CheckUndo:
    """Puts back the check a recipe names. Satisfies Compensator.

    One that was changed again since is left alone: the undo would take that later
    change back too.
    """

    def __init__(self, saved: JobStore, clock: Clock) -> None:
        """Put checks back in `saved`."""
        self._saved = saved
        self._clock = clock

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Save the check as it was, unless it was changed since."""
        change = check_changed_in(recipe)
        if change is None:
            raise ValueError("not a recipe of a check")
        put = JobPut(change.before, change.after_hash, ByLamplighter())
        saved = await self._saved.put(put, utc_text(self._clock.now()))
        if not isinstance(saved, Failure):
            return Compensated(is_error=False, text=PUT_BACK)
        if saved.kind == "conflict":
            return Failure("conflict", "none", CHANGED_SINCE, "Compensator/checks")
        return saved
