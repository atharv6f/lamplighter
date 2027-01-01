"""Which runs count in the day's number of runs, the one your cap is on."""

from lamplighter.ports.json_value import JsonObject

# A rehearsal does nothing you asked for. A comment is a line in the margin,
# and ten of them should not use up the runs of your chats. What each costs is
# counted all the same. What a check found is told with no model asked, and a call
# the app hands over asks none either.
_NOT_COUNTED = ("shadow", "comment", "found", "handed")


def counts_as_a_run(started: JsonObject) -> bool:
    """Say whether a run counts, from the payload of its `run_started`."""
    return started.get("trigger") not in _NOT_COUNTED
