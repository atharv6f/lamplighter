"""Which sessions are kept on this Mac, as parts of a query over the events table."""

from lamplighter.core.event_types import CHAT_SENT_OUT, PRIVACY_CHANGED
from lamplighter.ports import RUN_STARTED

# What the condition of `kept_now` reads: your last yes to send each chat to
# a model that isn't on this Mac, and the last time the old switch for private
# chats was turned on in it. Both are in a chat's side log, whose id can't be
# worked out in SQL, so they are found by the session they name.
YOUR_ACTS = f"""
WITH sent_out AS MATERIALIZED (
  SELECT json_extract(payload, '$.session') AS session, max(pos) AS pos
  FROM events WHERE type = '{CHAT_SENT_OUT}' GROUP BY session_id
), switched_on AS MATERIALIZED (
  SELECT json_extract(payload, '$.session') AS session, max(pos) AS pos
  FROM events WHERE type = '{PRIVACY_CHANGED}'
    AND json_extract(payload, '$.to') = 1 GROUP BY session_id
)
"""


# A run saved before the field had this name says `private`, and its event is
# never rewritten, so both names are read.
_BEGAN_KEPT = """coalesce(
        json_extract(r.payload, '$.kept_here'), json_extract(r.payload, '$.private')
      ) = 1"""


def kept_now(session: str) -> str:
    """Give the condition for a session that is kept now, by the core's own rule.

    A run of it was kept since your last yes to send it out, or the switch was
    turned on since. `session` is the SQL of its id, and the query starts with
    `YOUR_ACTS`.
    """
    sent = f"coalesce((SELECT s.pos FROM sent_out AS s WHERE s.session = {session}), 0)"
    return f"""(
  EXISTS (
    SELECT 1 FROM switched_on AS o WHERE o.session = {session} AND o.pos > {sent}
  ) OR EXISTS (
    SELECT 1 FROM events AS r
    WHERE r.session_id = {session} AND r.type = '{RUN_STARTED}'
      AND {_BEGAN_KEPT} AND r.pos > {sent}
  )
)"""


def ever_kept(session: str) -> str:
    """Give the condition for a session with any run that was kept."""
    return f"""EXISTS (
  SELECT 1 FROM events AS r
  WHERE r.session_id = {session} AND r.type = '{RUN_STARTED}'
    AND {_BEGAN_KEPT}
)"""
