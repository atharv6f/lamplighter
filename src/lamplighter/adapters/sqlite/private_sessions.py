"""Which sessions are private, as parts of a query over the events table."""

# What you last set Private to for each chat you set it for. In a query with
# one `max`, SQLite takes the other columns from the row that has it.
SET = """
WITH set_private AS MATERIALIZED (
  SELECT json_extract(payload, '$.session') AS session,
    json_extract(payload, '$.to') AS private, max(pos) AS pos
  FROM events WHERE type = '{changed}' GROUP BY session_id
)
"""

# Whether the session is private now, as the fold says: you last set it to
# private, or a run of it was private since, or ever if you never set it.
PRIVATE_NOW = """(
  EXISTS (
    SELECT 1 FROM set_private AS p WHERE p.session = {session} AND p.private = 1
  ) OR EXISTS (
    SELECT 1 FROM events AS r
    WHERE r.session_id = {session} AND r.type = '{run}'
      AND json_extract(r.payload, '$.private') = 1
      AND r.pos > coalesce(
        (SELECT p.pos FROM set_private AS p WHERE p.session = {session}), 0
      )
  )
)"""

# Whether any run of the session was private.
EVER_PRIVATE = """EXISTS (
  SELECT 1 FROM events AS r
  WHERE r.session_id = {session} AND r.type = '{run}'
    AND json_extract(r.payload, '$.private') = 1
)"""
