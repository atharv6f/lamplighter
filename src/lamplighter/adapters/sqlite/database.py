"""Opens the store's SQLite file, applies its settings and updates its layout."""

import contextlib
import functools
import os
import sqlite3
import time
from pathlib import Path

from lamplighter.adapters.drive import is_full
from lamplighter.adapters.sqlite.errors import failure_for
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import Failure

# The letters LAMP read as one number, so a file of another program is never
# mistaken for a store.
APPLICATION_ID = 1279348048
LAYOUT_VERSION = 25

# SQLite's WAL page describes a bug, fixed in 3.51.3, that can damage a file
# when two connections write or checkpoint at the same instant. A retention
# command is a second connection, so this is the oldest version accepted.
OLDEST_SQLITE = (3, 51, 3)

_SOURCE = "store/sqlite"

_WAL_RETRY_S = 0.02

LAYOUT = (
    """CREATE TABLE events (
  pos          INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id   TEXT    NOT NULL,
  seq          INTEGER NOT NULL CHECK (seq >= 1),
  type         TEXT    NOT NULL,
  v            INTEGER NOT NULL CHECK (v >= 1),
  event_id     TEXT    NOT NULL,
  run_id       TEXT,
  step         INTEGER,
  at           TEXT    NOT NULL,
  duration_ms  INTEGER,
  cause        TEXT,
  payload      TEXT    NOT NULL,
  UNIQUE (session_id, seq),
  UNIQUE (event_id)
) STRICT""",
    # Both names are fixed for good, so a partial index on them is safe.
    """CREATE INDEX events_run_marks ON events (session_id, seq, type)
  WHERE type IN ('run_started', 'run_end')""",
    # The six states are not listed in a CHECK, because SQLite cannot change a
    # CHECK without rebuilding the table. The adapter writes only those six.
    """CREATE TABLE effects (
  effect_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  effect_key   TEXT    NOT NULL UNIQUE,
  v            INTEGER NOT NULL CHECK (v >= 1),
  session_id   TEXT    NOT NULL,
  state        TEXT    NOT NULL,
  action       TEXT    NOT NULL,
  probe        TEXT,
  undo         TEXT,
  result       TEXT,
  resolution   TEXT,
  begun_at     TEXT    NOT NULL,
  finished_at  TEXT,
  resolved_at  TEXT
) STRICT""",
    """CREATE INDEX effects_unresolved ON effects (effect_id)
  WHERE state IN ('intended', 'unknown')""",
    """CREATE TABLE inbox (
  inbox_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  channel            TEXT    NOT NULL,
  native_id          TEXT    NOT NULL,
  inbound            TEXT    NOT NULL,
  routed_session_id  TEXT,
  routed_seq         INTEGER,
  UNIQUE (channel, native_id)
) STRICT""",
    """CREATE INDEX inbox_pending ON inbox (inbox_id)
  WHERE routed_session_id IS NULL""",
)

# What layout version 2 added to version 1: the outbox. A new store is made
# with it, and a version 1 store gains it when it is opened.
OUTBOX_LAYOUT = (
    """CREATE TABLE outbox (
  outbox_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  out_id           TEXT    NOT NULL UNIQUE,
  session_id       TEXT    NOT NULL,
  v                INTEGER NOT NULL CHECK (v >= 1),
  state            TEXT    NOT NULL,
  outbound         TEXT    NOT NULL,
  maybe_duplicate  INTEGER NOT NULL DEFAULT 0,
  receipt          TEXT,
  last_failure     TEXT,
  enqueued_at      TEXT    NOT NULL,
  sent_at          TEXT
) STRICT""",
    """CREATE INDEX outbox_due ON outbox (outbox_id)
  WHERE state IN ('pending', 'sending')""",
)

# What layout version 3 added to version 2: the run ledger of the jobs and
# each job's horizon. The states are not listed in a CHECK, as for effects.
JOBS_LAYOUT = (
    """CREATE TABLE occurrences (
  key         TEXT    PRIMARY KEY,
  job_id      TEXT    NOT NULL,
  due_at      TEXT    NOT NULL,
  state       TEXT    NOT NULL,
  reason      TEXT,
  mode        TEXT,
  session_id  TEXT,
  deliver_to  TEXT    NOT NULL,
  jobs_hash   TEXT    NOT NULL,
  job_hash    TEXT    NOT NULL,
  job_json    TEXT    NOT NULL,
  claimed_at  TEXT    NOT NULL,
  ended_at    TEXT,
  v           INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    """CREATE INDEX occurrences_open ON occurrences (due_at, key)
  WHERE state IN ('running', 'waiting')""",
    "CREATE INDEX occurrences_due ON occurrences (due_at, key)",
    "CREATE INDEX occurrences_job ON occurrences (job_id, due_at)",
    """CREATE TABLE horizons (
  job_id  TEXT PRIMARY KEY,
  at      TEXT NOT NULL
) STRICT""",
)

# What layout version 4 added to version 3: the reason a message was given
# up, the approval id of a question, for finding its session, the native
# ids each sent message was shown with, for finding the session of a reply,
# and the current session of each conversation of a channel.
LOOKUPS_LAYOUT = (
    "ALTER TABLE outbox ADD COLUMN reason TEXT",
    "ALTER TABLE outbox ADD COLUMN approval_id TEXT",
    """CREATE INDEX outbox_approval ON outbox (approval_id)
  WHERE approval_id IS NOT NULL""",
    """CREATE TABLE sent_native_ids (
  channel     TEXT NOT NULL,
  native_id   TEXT NOT NULL,
  out_id      TEXT NOT NULL,
  session_id  TEXT NOT NULL,
  PRIMARY KEY (channel, native_id)
) STRICT""",
    "CREATE INDEX sent_native_ids_session ON sent_native_ids (session_id)",
    """CREATE TABLE conversations (
  channel       TEXT NOT NULL,
  conversation  TEXT NOT NULL,
  session_id    TEXT NOT NULL,
  PRIMARY KEY (channel, conversation)
) STRICT""",
    "CREATE INDEX conversations_session ON conversations (session_id)",
)

# What layout version 5 added to version 4: which undo's own effect put an
# effect back, and when.
UNDONE_LAYOUT = (
    "ALTER TABLE effects ADD COLUMN undone_by INTEGER",
    "ALTER TABLE effects ADD COLUMN undone_at TEXT",
)

# What layout version 6 added to version 5: the hashes of an occurrence's
# check and wake test at its claim, so a restart judges with the same ones.
CHECKED_JOBS_LAYOUT = (
    "ALTER TABLE occurrences ADD COLUMN check_hash TEXT",
    "ALTER TABLE occurrences ADD COLUMN wake_hash TEXT",
)

# What layout version 7 added to version 6, for the owner link: each act a
# client made, by its request id, so a repeat gives the first result; each
# long piece of work; the owner's folders of chats; the due times of a job
# the owner skipped; and whether the owner took a waiting message back.
# The states of an operation are not in a CHECK, as for effects.
LINK_LAYOUT = (
    """CREATE TABLE act_requests (
  request_id  TEXT    PRIMARY KEY,
  call        TEXT    NOT NULL,
  args_hash   TEXT    NOT NULL,
  result      TEXT    NOT NULL,
  proof       TEXT,
  session_id  TEXT,
  saved_at    TEXT    NOT NULL,
  v           INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    "CREATE INDEX act_requests_age ON act_requests (saved_at)",
    """CREATE INDEX act_requests_session ON act_requests (session_id)
  WHERE session_id IS NOT NULL""",
    """CREATE TABLE operations (
  operation_id  TEXT    PRIMARY KEY,
  started_by    TEXT    NOT NULL,
  state         TEXT    NOT NULL,
  started_at    TEXT    NOT NULL,
  ended_at      TEXT,
  done          INTEGER,
  of            INTEGER,
  line          TEXT,
  failure       TEXT,
  result        TEXT,
  params        TEXT    NOT NULL,
  session_id    TEXT,
  cancel_asked  INTEGER NOT NULL DEFAULT 0,
  v             INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    """CREATE INDEX operations_running ON operations (operation_id)
  WHERE state = 'running'""",
    """CREATE INDEX operations_session ON operations (session_id)
  WHERE session_id IS NOT NULL""",
    """CREATE TABLE folders (
  folder_id   TEXT    PRIMARY KEY,
  name        TEXT    NOT NULL,
  created_at  TEXT    NOT NULL,
  v           INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    """CREATE TABLE job_skips (
  job_id    TEXT    NOT NULL,
  due_at    TEXT    NOT NULL,
  saved_at  TEXT    NOT NULL,
  v         INTEGER NOT NULL CHECK (v >= 1),
  PRIMARY KEY (job_id, due_at)
) STRICT""",
    "ALTER TABLE inbox ADD COLUMN taken_back INTEGER NOT NULL DEFAULT 0",
)

# What layout version 8 added to version 7: the session each run started in,
# found from the run's id. Run ids are random, and the owner link names a
# run by its id alone. The name `run_started` is fixed for good, so a
# partial index on it is safe.
RUN_LOOKUP_LAYOUT = (
    """CREATE INDEX events_run ON events (run_id)
  WHERE type = 'run_started'""",
)

# What layout version 9 added to version 8: whether a row by hand of the
# run ledger is to run with only the model on this Mac. A row saved before
# it is not.
BY_HAND_PLACE_LAYOUT = (
    "ALTER TABLE occurrences ADD COLUMN on_this_mac INTEGER NOT NULL DEFAULT 0",
)

# What layout version 10 added to version 9: the things that need you that
# you put off until later.
PUT_OFF_LAYOUT = (
    """CREATE TABLE put_off (
  entry_id  TEXT    PRIMARY KEY,
  since     TEXT    NOT NULL,
  until     TEXT    NOT NULL,
  v         INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
)

# What layout version 11 added to version 10: the links between saved things.
# A link's how-word is not in a CHECK, as for an effect's states. The last
# statement fills the table from the folders the chats are in already: each
# side log's newest `session_named` that has a `folder` key names the chat's
# folder, or takes it out of one with a null.
LINKS_LAYOUT = (
    """CREATE TABLE links (
  link_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  from_kind  TEXT    NOT NULL,
  from_id    TEXT    NOT NULL,
  from_part  TEXT,
  how        TEXT    NOT NULL,
  to_kind    TEXT    NOT NULL,
  to_id      TEXT    NOT NULL,
  to_part    TEXT,
  to_at      INTEGER,
  saved_at   TEXT    NOT NULL
) STRICT""",
    "CREATE INDEX links_from ON links (from_kind, from_id, how)",
    "CREATE INDEX links_to ON links (to_kind, to_id)",
    """INSERT INTO links (from_kind, from_id, how, to_kind, to_id, saved_at)
SELECT 'chat', json_extract(e.payload, '$.session'), 'in',
  'folder', json_extract(e.payload, '$.folder'), e.at
FROM events AS e
WHERE e.type = 'session_named' AND json_type(e.payload, '$.folder') = 'text'
  AND json_type(e.payload, '$.session') = 'text'
  AND e.seq = (
    SELECT max(x.seq) FROM events AS x
    WHERE x.session_id = e.session_id AND x.type = 'session_named'
      AND json_type(x.payload, '$.folder') IS NOT NULL
  )
ORDER BY e.pos""",
)

# What layout version 12 added to version 11: what changed of each saved
# thing, and who changed it.
CHANGES_LAYOUT = (
    """CREATE TABLE changes (
  change_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  kind       TEXT    NOT NULL,
  thing_id   TEXT    NOT NULL,
  what       TEXT    NOT NULL,
  made_at    TEXT    NOT NULL,
  made_by    TEXT    NOT NULL,
  was        TEXT,
  became     TEXT,
  v          INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    "CREATE INDEX changes_thing ON changes (kind, thing_id, change_id)",
)

# What layout version 13 added to version 12: the artifacts, and the version
# of the thing that a change made, for a kind that counts them. A part's
# layout, what it holds, and the artifact's look are each kept in rows that
# hold from the version in `since` until the one in `until`, or still when
# that is empty. `artifact_words` and `artifact_titles` are SQLite's word
# indexes over the two columns they name, and keep no copy of the text.
# Without `secure-delete` an index would keep a deleted word until it next
# tidies up, and the setting is kept in the index itself. The parts'
# contents are unique by part first, so a search by version never takes
# that index in place of its own.
ARTIFACTS_LAYOUT = (
    "ALTER TABLE changes ADD COLUMN at_version INTEGER",
    """CREATE INDEX changes_at_version ON changes
  (kind, thing_id, at_version, change_id) WHERE at_version IS NOT NULL""",
    """CREATE TABLE artifacts (
  artifact_no  INTEGER PRIMARY KEY,
  artifact_id  TEXT    NOT NULL UNIQUE,
  type         TEXT    NOT NULL,
  title        TEXT    NOT NULL,
  private      INTEGER NOT NULL,
  outside      INTEGER NOT NULL,
  version      INTEGER NOT NULL CHECK (version >= 1),
  made_at      TEXT    NOT NULL,
  changed_at   TEXT    NOT NULL,
  deleted_at   TEXT,
  emptied_at   TEXT,
  v            INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    """CREATE INDEX artifacts_kept ON artifacts (changed_at)
  WHERE deleted_at IS NULL""",
    """CREATE TABLE artifact_layouts (
  artifact_id  TEXT    NOT NULL,
  part_id      TEXT    NOT NULL,
  since        INTEGER NOT NULL,
  until        INTEGER CHECK (until > since),
  kind         TEXT    NOT NULL,
  parent       TEXT,
  place        TEXT    NOT NULL,
  name         TEXT    NOT NULL,
  settings     TEXT    NOT NULL,
  went_with    TEXT,
  PRIMARY KEY (artifact_id, part_id, since)
) STRICT, WITHOUT ROWID""",
    """CREATE UNIQUE INDEX artifact_layouts_now ON artifact_layouts
  (artifact_id, part_id) WHERE until IS NULL""",
    """CREATE INDEX artifact_layouts_order ON artifact_layouts
  (artifact_id, parent, place) WHERE until IS NULL""",
    """CREATE INDEX artifact_layouts_columns ON artifact_layouts
  (artifact_id, parent, place) WHERE until IS NULL AND kind = 'column'""",
    """CREATE INDEX artifact_layouts_since ON artifact_layouts
  (artifact_id, since)""",
    """CREATE INDEX artifact_layouts_until ON artifact_layouts
  (artifact_id, until) WHERE until IS NOT NULL""",
    """CREATE TABLE artifact_contents (
  contents_id  INTEGER PRIMARY KEY,
  artifact_id  TEXT    NOT NULL,
  part_id      TEXT    NOT NULL,
  since        INTEGER NOT NULL,
  until        INTEGER CHECK (until > since),
  body         TEXT    NOT NULL,
  words        TEXT    NOT NULL,
  UNIQUE (part_id, artifact_id, since)
) STRICT""",
    """CREATE UNIQUE INDEX artifact_contents_now ON artifact_contents
  (artifact_id, part_id) WHERE until IS NULL""",
    """CREATE INDEX artifact_contents_since ON artifact_contents
  (artifact_id, since)""",
    """CREATE INDEX artifact_contents_until ON artifact_contents
  (artifact_id, until, part_id) WHERE until IS NOT NULL""",
    """CREATE TABLE artifact_looks (
  artifact_id  TEXT    NOT NULL,
  since        INTEGER NOT NULL,
  until        INTEGER CHECK (until > since),
  look         TEXT    NOT NULL,
  PRIMARY KEY (artifact_id, since)
) STRICT, WITHOUT ROWID""",
    """CREATE TABLE artifact_saves (
  artifact_id    TEXT    NOT NULL,
  change_id      TEXT    NOT NULL,
  change_hash    TEXT    NOT NULL,
  version        INTEGER NOT NULL,
  made_version   INTEGER NOT NULL,
  title_changed  INTEGER NOT NULL,
  line           TEXT    NOT NULL,
  PRIMARY KEY (artifact_id, change_id)
) STRICT, WITHOUT ROWID""",
    """CREATE UNIQUE INDEX artifact_saves_version ON artifact_saves
  (artifact_id, version) WHERE made_version = 1""",
    """CREATE TABLE artifact_comments (
  comment_id   TEXT    PRIMARY KEY,
  artifact_id  TEXT    NOT NULL,
  part_id      TEXT,
  at_version   INTEGER NOT NULL,
  marked       TEXT,
  session_id   TEXT
) STRICT""",
    """CREATE INDEX artifact_comments_on ON artifact_comments (artifact_id)""",
    """CREATE TABLE artifact_comment_lines (
  comment_id  TEXT    NOT NULL,
  number      INTEGER NOT NULL CHECK (number >= 1),
  at          TEXT    NOT NULL,
  made_by     TEXT    NOT NULL,
  state       TEXT    NOT NULL,
  text        TEXT    NOT NULL,
  landed_in   INTEGER,
  PRIMARY KEY (comment_id, number)
) STRICT, WITHOUT ROWID""",
    """CREATE VIRTUAL TABLE artifact_words USING fts5 (
  words, content='artifact_contents', content_rowid='contents_id',
  prefix='1 2 3', tokenize='unicode61 remove_diacritics 2'
)""",
    "INSERT INTO artifact_words (artifact_words, rank) VALUES ('secure-delete', 1)",
    """CREATE VIRTUAL TABLE artifact_titles USING fts5 (
  title, content='artifacts', content_rowid='artifact_no',
  prefix='1 2 3', tokenize='unicode61 remove_diacritics 2'
)""",
    "INSERT INTO artifact_titles (artifact_titles, rank) VALUES ('secure-delete', 1)",
)

# What layout version 14 added to version 13: your jobs, each with its setup
# and where it stands. A row of the run ledger no longer holds the hash of
# the file jobs were once kept in.
SAVED_JOBS_LAYOUT = (
    """CREATE TABLE jobs (
  job_id    TEXT    PRIMARY KEY,
  made_at   TEXT    NOT NULL,
  setup     TEXT    NOT NULL,
  standing  TEXT,
  v         INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    "ALTER TABLE occurrences DROP COLUMN jobs_hash",
)

# What layout version 15 added to version 14: the things you deleted, and
# the rows each one had, so it can be brought back. The first table keeps its
# row once the thing is emptied, so an id deleted once is known for good.
DELETED_LAYOUT = (
    """CREATE TABLE deleted_things (
  kind        TEXT    NOT NULL,
  thing_id    TEXT    NOT NULL,
  title       TEXT,
  private     INTEGER NOT NULL,
  deleted_at  TEXT    NOT NULL,
  emptied_at  TEXT,
  kept        TEXT    NOT NULL,
  v           INTEGER NOT NULL CHECK (v >= 1),
  PRIMARY KEY (kind, thing_id)
) STRICT""",
    """CREATE TABLE deleted_rows (
  row_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  kind        TEXT    NOT NULL,
  thing_id    TEXT    NOT NULL,
  from_table  TEXT    NOT NULL,
  row         TEXT    NOT NULL
) STRICT""",
    "CREATE INDEX deleted_rows_thing ON deleted_rows (kind, thing_id)",
)

# What layout version 16 added to version 15: up to where each job's mail was
# looked at, and the new email that started a run.
MAIL_LAYOUT = (
    """CREATE TABLE mail_marks (
  job_id   TEXT NOT NULL,
  account  TEXT NOT NULL,
  at       TEXT NOT NULL,
  place    TEXT,
  PRIMARY KEY (job_id, account)
) STRICT, WITHOUT ROWID""",
    "ALTER TABLE occurrences ADD COLUMN mail TEXT",
)

# What layout version 17 added to version 16: the folders of this Mac you
# opened to the file tools.
DISK_FOLDERS_LAYOUT = (
    """CREATE TABLE disk_folders (
  path       TEXT    PRIMARY KEY,
  access     TEXT    NOT NULL CHECK (access IN ('read', 'change')),
  opened_at  TEXT    NOT NULL,
  v          INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
)

# What layout version 18 added to version 17: the names you gave chats and your
# turns of Private, each found without going through the whole log. A search
# reads both, and there are few of them among many events.
SEARCH_LAYOUT = (
    "CREATE INDEX events_named ON events (pos) WHERE type = 'session_named'",
    "CREATE INDEX events_privacy ON events (session_id) WHERE type = 'privacy_changed'",
)

# What layout version 19 added to version 18: the files a model on this Mac
# wrote, a note of each of its commands that has not ended, and your yeses to
# send a chat out, which a search reads as it does your turns of Private.
FILES_KEPT_HERE_LAYOUT = (
    """CREATE TABLE files_kept_here (
  path    TEXT    PRIMARY KEY,
  inode   INTEGER,
  writer  TEXT,
  other   INTEGER
) STRICT""",
    """CREATE TABLE commands_kept_here (
  number    INTEGER PRIMARY KEY,
  writer    TEXT    NOT NULL,
  since_ns  INTEGER NOT NULL
) STRICT""",
    "CREATE INDEX events_sent_out ON events (session_id) WHERE type = 'chat_sent_out'",
)

# What layout version 20 added to version 19: the copies of your artifacts that
# you sent to another app, each with the file that was made for it.
SENDS_LAYOUT = (
    """CREATE TABLE artifact_sends (
  send_no      INTEGER PRIMARY KEY AUTOINCREMENT,
  send_id      TEXT    NOT NULL UNIQUE,
  artifact_id  TEXT    NOT NULL,
  version      INTEGER NOT NULL CHECK (version >= 1),
  place        TEXT    NOT NULL,
  made_at      TEXT    NOT NULL,
  session_id   TEXT,
  file         TEXT,
  settled      TEXT,
  v            INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    "CREATE INDEX artifact_sends_of ON artifact_sends (artifact_id)",
)

# What layout version 21 added to version 20: whether you wrote a comment in the
# chat or at the part itself. Its answer is read in the same place.
COMMENT_PLACE_LAYOUT = (
    """ALTER TABLE artifact_comments ADD COLUMN
  written_in_chat INTEGER NOT NULL DEFAULT 1 CHECK (written_in_chat IN (0, 1))""",
)

# What layout version 22 added to version 21: the tab that a copy is of.
SENT_TAB_LAYOUT = ("ALTER TABLE artifact_sends ADD COLUMN tab TEXT",)

# What layout version 23 added to version 22: the look-ups that filled a sheet,
# so the app can run them again without a model.
LOOK_UPS_LAYOUT = (
    """CREATE TABLE artifact_look_ups (
  artifact_id  TEXT    NOT NULL,
  number       INTEGER NOT NULL,
  look_up      TEXT    NOT NULL,
  PRIMARY KEY (artifact_id, number)
) STRICT""",
)

# What layout version 24 added to version 23: what the looks of your checks found,
# and how far each came on its way to you.
FINDINGS_LAYOUT = (
    """CREATE TABLE findings (
  finding_id  TEXT    PRIMARY KEY,
  job_id      TEXT    NOT NULL,
  found_at    TEXT    NOT NULL,
  found       TEXT    NOT NULL,
  due_at      TEXT,
  counted     INTEGER NOT NULL,
  told_at     TEXT,
  dropped_at  TEXT,
  v           INTEGER NOT NULL CHECK (v >= 1)
) STRICT""",
    "CREATE INDEX findings_job ON findings (job_id, found_at)",
    """CREATE INDEX findings_waiting ON findings (found_at)
  WHERE told_at IS NULL AND dropped_at IS NULL""",
)

# What layout version 25 added to version 24: `kept_here` as the name of the mark
# for what stays on this Mac, which was `private`.
KEPT_HERE_NAME_LAYOUT = (
    "ALTER TABLE artifacts RENAME COLUMN private TO kept_here",
    "ALTER TABLE deleted_things RENAME COLUMN private TO kept_here",
)

# Each setting, the value it is set to, and what reading it back must give.
# Only journal_mode is kept in the file. The others belong to the connection,
# so they are set on every open, here and nowhere else.
_SETTINGS = (
    ("synchronous", "FULL", 2),
    ("fullfsync", "ON", 1),
    ("secure_delete", "ON", 1),
)


def open_database(path: Path, timeout_s: float) -> sqlite3.Connection | Failure:
    """Open the store at `path`, creating it if the file is missing.

    `timeout_s` is how long a write waits for another process that holds the
    write lock. A file of another program is refused before anything is
    written to it. A store at an older layout is brought to the newest, one
    step per transaction. The connection may only be used on the thread that
    opened it, and every adapter shares it.
    """
    if sqlite3.sqlite_version_info < OLDEST_SQLITE:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"SQLite {sqlite3.sqlite_version} is older than 3.51.3.",
            source=_SOURCE,
        )
    try:
        _create_empty(path)
    except OSError as error:
        return _os_failure(error)
    try:
        connection = sqlite3.connect(path, timeout=timeout_s, autocommit=True)
    except sqlite3.Error as error:
        return _sqlite_failure(error)
    try:
        refused = _prepare(connection, timeout_s)
    except BaseException as error:
        connection.close()
        if isinstance(error, sqlite3.Error):
            return _sqlite_failure(error)
        raise
    if refused is not None:
        connection.close()
        return refused
    return connection


def open_read_only(path: Path, timeout_s: float) -> sqlite3.Connection | Failure:
    """Open the store at `path` to read only, beside the process that writes it.

    Nothing is written to the file: no setting, no change of layout. The
    WAL mode the writer set lets this read while it writes. A missing
    file, one of another program, and a store at a layout other than this
    code's are refused, the last since only the writer may bring it up to
    date.
    """
    if not path.is_file():
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"There is no store at {path}.",
            source=_SOURCE,
        )
    try:
        connection = sqlite3.connect(
            f"{path.as_uri()}?mode=ro", timeout=timeout_s, autocommit=True, uri=True
        )
    except sqlite3.Error as error:
        return _sqlite_failure(error)
    try:
        refused = _read_only_refusal(connection)
    except BaseException as error:
        connection.close()
        if isinstance(error, sqlite3.Error):
            return _sqlite_failure(error)
        raise
    if refused is not None:
        connection.close()
        return refused
    return connection


def _read_only_refusal(connection: sqlite3.Connection) -> Failure | None:
    identity = read(connection, _SOURCE, _identity)
    if isinstance(identity, Failure):
        return identity
    refused = _refusal(*identity)
    if refused is not None:
        return refused
    application_id, version, _ = identity
    # Only an empty file passes the refusal with another id: no store was
    # ever made in it.
    if application_id != APPLICATION_ID:
        return Failure(
            kind="needs_user",
            effect="none",
            message="The store is empty: nothing has run in it yet.",
            source=_SOURCE,
        )
    if version < LAYOUT_VERSION:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"The store is at layout {version}, older than this code's"
            f" {LAYOUT_VERSION}. Start the service or a chat once to bring it up"
            " to date.",
            source=_SOURCE,
        )
    return None


def _create_empty(path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Made here with mode 0600, so SQLite gives its two side files the same.
    # Another process may make it first, which is fine.
    with contextlib.suppress(FileExistsError):
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))


def _prepare(connection: sqlite3.Connection, timeout_s: float) -> Failure | None:
    # Who owns the file is read before any setting is applied, because
    # setting journal_mode writes to the file. The three values are read in
    # one transaction, or a store being made by another process at the same
    # moment could show its tables and not yet its id.
    identity = read(connection, _SOURCE, _identity)
    if isinstance(identity, Failure):
        return identity
    refused = _refusal(*identity)
    if refused is not None:
        return refused
    refused = _switch_to_wal(connection, timeout_s)
    if refused is not None:
        return refused
    for name, value, expected in _SETTINGS:
        connection.execute(f"PRAGMA {name} = {value}")
        (found,) = connection.execute(f"PRAGMA {name}").fetchone()
        if found != expected:
            return _not_taken(name, value, found)
    is_new = identity[2] == 0
    if is_new:
        created = write(connection, _SOURCE, _create_layout)
        if isinstance(created, Failure):
            return created
    else:
        for start in range(identity[1], LAYOUT_VERSION):
            moved = write(connection, _SOURCE, functools.partial(_step, start=start))
            if isinstance(moved, Failure):
                return moved
    # Clears the write-ahead log, so rows that a killed retention command
    # deleted do not stay readable there past this start. A busy answer means
    # another process is at work, and is not an error.
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return None


def _switch_to_wal(connection: sqlite3.Connection, timeout_s: float) -> Failure | None:
    # SQLite does not wait for the lock this switch needs: it answers "busy"
    # at once while another connection has the file open. That only happens
    # when two processes make a new store at the same moment, because the
    # mode is kept in the file and every later open finds it set. So the
    # switch is tried again for about as long as a write would wait.
    tries_left = max(1, round(timeout_s / _WAL_RETRY_S))
    while True:
        try:
            (mode,) = connection.execute("PRAGMA journal_mode = WAL").fetchone()
            break
        except sqlite3.OperationalError as error:
            tries_left -= 1
            if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY or not tries_left:
                raise
            time.sleep(_WAL_RETRY_S)
    return None if mode == "wal" else _not_taken("journal_mode", "WAL", mode)


def _not_taken(name: str, value: str, found: object) -> Failure:
    return Failure(
        kind="fatal",
        effect="none",
        message=f"SQLite did not take the setting {name} = {value}.",
        source=_SOURCE,
        detail={"found": str(found)},
    )


def _identity(connection: sqlite3.Connection) -> tuple[int, int, int]:
    (application_id,) = connection.execute("PRAGMA application_id").fetchone()
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    return application_id, version, _table_count(connection)


def _refusal(application_id: int, version: int, tables: int) -> Failure | None:
    if (application_id, version, tables) == (0, 0, 0):
        return None
    if application_id == APPLICATION_ID and 1 <= version <= LAYOUT_VERSION:
        return None
    if application_id == APPLICATION_ID and version > LAYOUT_VERSION:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"The store was written by newer code, at layout {version}.",
            source=_SOURCE,
        )
    return Failure(
        kind="fatal",
        effect="none",
        message="The file is not a Lamplighter store. It was left untouched.",
        source=_SOURCE,
        detail={"application_id": application_id, "user_version": version},
    )


def _create_layout(connection: sqlite3.Connection) -> bool:
    # Read again under the write lock: another process may have just made it.
    if _table_count(connection) > 0:
        return False
    for statement in _EVERY_STATEMENT:
        connection.execute(statement)
    connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    connection.execute(f"PRAGMA user_version = {LAYOUT_VERSION}")
    return True


def _step(connection: sqlite3.Connection, start: int) -> bool:
    # One migration step, from `start` to the next version. The version is
    # read again under the write lock, because another process may have
    # opened the same file at the same moment and made the step already.
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    if version != start:
        return False
    for statement in _STEPS[start - 1]:
        connection.execute(statement)
    connection.execute(f"PRAGMA user_version = {start + 1}")
    return True


# What each step adds, by the version it starts at.
_STEPS = (
    OUTBOX_LAYOUT,
    JOBS_LAYOUT,
    LOOKUPS_LAYOUT,
    UNDONE_LAYOUT,
    CHECKED_JOBS_LAYOUT,
    LINK_LAYOUT,
    RUN_LOOKUP_LAYOUT,
    BY_HAND_PLACE_LAYOUT,
    PUT_OFF_LAYOUT,
    LINKS_LAYOUT,
    CHANGES_LAYOUT,
    ARTIFACTS_LAYOUT,
    SAVED_JOBS_LAYOUT,
    DELETED_LAYOUT,
    MAIL_LAYOUT,
    DISK_FOLDERS_LAYOUT,
    SEARCH_LAYOUT,
    FILES_KEPT_HERE_LAYOUT,
    SENDS_LAYOUT,
    COMMENT_PLACE_LAYOUT,
    SENT_TAB_LAYOUT,
    LOOK_UPS_LAYOUT,
    FINDINGS_LAYOUT,
    KEPT_HERE_NAME_LAYOUT,
)
_EVERY_STATEMENT = (*LAYOUT, *(statement for step in _STEPS for statement in step))


def _table_count(connection: sqlite3.Connection) -> int:
    (count,) = connection.execute(
        "SELECT count(*) FROM sqlite_schema WHERE type = 'table'"
    ).fetchone()
    return count


def _sqlite_failure(error: sqlite3.Error) -> Failure:
    failure = failure_for(error, _SOURCE, "none")
    if failure is None:
        raise error
    return failure


def _os_failure(error: OSError) -> Failure:
    full = is_full(error)
    return Failure(
        kind="unavailable" if full else "fatal",
        effect="none",
        message="The drive is full."
        if full
        else "The store's folder or file could not be made.",
        source=_SOURCE,
        detail={"os_error": error.strerror or str(error)},
    )
