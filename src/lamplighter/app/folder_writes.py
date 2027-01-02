"""The loop's writes into your own folder: the files of its own changes, and no other.

A promotion puts the candidate's changed skill or tool description into
your folder, and a revert of a config the loop put in use puts the
config gone back to there. Each file is written only when your copy is
the text being replaced, byte for byte, so a file you changed since is
never written over.
"""

import os
import stat
from collections.abc import Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.drive import flush
from lamplighter.app.config_files import changed_files, changed_surfaces, config_files
from lamplighter.app.config_record import read_draft
from lamplighter.app.own_files import SKILL_FILE, SKILLS, TOOLS
from lamplighter.ports import (
    ConfigStore,
    Failure,
    IdSource,
    JsonObject,
    MoveRow,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutLedger,
    RolloutRow,
    rollout_state,
)

# Each name is opened through the folder above it, never through a link,
# as your folder is read.
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
# The most a row id takes, with room to spare, so the mark is read whole.
_MOST_MARK_BYTES = 1_024


@dataclass(frozen=True, slots=True)
class FolderWrites:
    """What the writes did, one line each.

    `done` says each file written, removed or left as it is; `failed`
    each file that could not be written, which the next command tries
    again.
    """

    done: tuple[str, ...]
    failed: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Owed:
    # The row whose writes these are, and the configs it moved from and to.
    row_id: str
    old: str
    new: str


def writes_done_file(store_dir: str) -> Path:
    """Give the file in the store's folder that names the row whose writes are done."""
    return Path(store_dir) / "loop" / "folder_written"


async def owed_writes(
    rows: Sequence[RolloutRow],
    configs: ConfigStore,
    own_dir: Path,
    done_file: Path,
    ids: IdSource,
) -> FolderWrites | Failure:
    """Do the writes into your folder that the last row making a config active owes.

    That row is the last override, promotion or revert. After a promotion,
    or an override that names a candidate, the skills and tool
    descriptions it changed are written. After a revert of a config the
    loop put in use, every skill and tool description file that differs
    is put back to the text of the config made active, or removed where
    it has none. After your own `config use`, or a revert of a config it
    put in use, nothing is: your folder is your draft. AGENTS.md and the
    settings are never written.

    When no write failed, `done_file` is made to name the row, and a row
    it names is not looked at again, so a file you put back by hand
    afterwards is never written over. `ids` names the temporary files.
    """
    owed = _owed(rows)
    if owed is None or _marked(done_file) == owed.row_id:
        return FolderWrites((), ())
    old = await configs.get(owed.old)
    if isinstance(old, Failure):
        return old
    new = await configs.get(owed.new)
    if isinstance(new, Failure):
        return new
    old_files = _loop_files(old)
    new_files = _loop_files(new)
    done: list[str] = []
    failed: list[str] = []
    for name in changed_files(old_files, new_files):
        line = write_own_file(
            own_dir, name, old_files.get(name), new_files.get(name), ids
        )
        if isinstance(line, Failure):
            failed.append(line.message)
        elif line is not None:
            done.append(line)
    if not failed:
        marked = _mark(done_file, owed.row_id, ids)
        if marked is not None:
            failed.append(marked.message)
    return FolderWrites(tuple(done), tuple(failed))


async def write_owed(
    rollout: RolloutLedger,
    configs: ConfigStore,
    own_dir: Path,
    done_file: Path,
    ids: IdSource,
    out: TextIO,
    errors: TextIO,
) -> Failure | None:
    """Read the rows, do the writes they still owe, and print what was done.

    What was done goes to `out` and what failed to `errors`. Every
    `config` and `loop` command calls it first, so a kill between a row
    and its writes is mended by the next command. A failure is of a store.
    """
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    writes = await owed_writes(rows, configs, own_dir, done_file, ids)
    if isinstance(writes, Failure):
        return writes
    for line in writes.done:
        print(line, file=out)
    for line in writes.failed:
        print(line, file=errors)
    return None


def draft_differs(settings: Path, active: JsonObject) -> str | None:
    """Say how your draft differs from the active config, or None when it does not.

    The count is of surfaces and targets, as `loop try --draft` counts.
    """
    draft = read_draft(settings)
    if isinstance(draft, str):
        return f"Your draft does not load: {draft}"
    changes = changed_surfaces(config_files(active), config_files(draft.record))
    if not changes:
        return None
    return (
        f"Your draft differs from the config in use in {len(changes)} places."
        " See lamplighter config status."
    )


def _owed(rows: Sequence[RolloutRow]) -> _Owed | None:
    made = [index for index, row in enumerate(rows) if _makes_active(row)]
    if not made:
        return None
    last = rows[made[-1]]
    if isinstance(last, OverrideRow) and last.body.candidate is None:
        return None
    if isinstance(last, MoveRow) and isinstance(last.body, RevertedMove):
        body = last.body
        if not _put_in_use_by_loop(rows[: made[-1]], body.leaves):
            return None
        return _Owed(last.row_id, body.leaves, body.to)
    replaced = rollout_state(rows[: made[-1]]).active
    brought = _brought_in(last)
    # A candidate is made from the config in use, so one was in use.
    assert replaced is not None and brought is not None
    return _Owed(last.row_id, replaced, brought)


def _makes_active(row: RolloutRow) -> bool:
    return isinstance(row, OverrideRow) or (
        isinstance(row, MoveRow) and isinstance(row.body, PromotedMove | RevertedMove)
    )


def _brought_in(row: RolloutRow) -> str | None:
    # The config an override or a promotion made active; None for a revert,
    # which only goes back to a config brought in before, and other rows.
    if isinstance(row, OverrideRow):
        return row.body.config
    if isinstance(row, MoveRow) and isinstance(row.body, PromotedMove):
        return row.body.candidate
    return None


def _put_in_use_by_loop(rows: Sequence[RolloutRow], config: str) -> bool:
    # Whether the last row that brought the config in was the loop's: a
    # promotion, or an override of a candidate, and not your `config use`.
    # A revert between them only went back to it, so it is looked past.
    found = next((r for r in reversed(rows) if _brought_in(r) == config), None)
    if isinstance(found, OverrideRow):
        return found.body.candidate is not None
    return found is not None


def _loop_files(record: JsonObject) -> dict[str, str]:
    # The skills and the tool descriptions. AGENTS.md and the settings
    # tables are yours alone, so the loop never writes them.
    return {
        name: text
        for name, text in config_files(record).items()
        if name.startswith((f"{SKILLS}/", f"{TOOLS}/"))
    }


def write_own_file(
    own_dir: Path, name: str, old: str | None, new: str | None, ids: IdSource
) -> str | Failure | None:
    """Change one file of your folder from `old` to `new`, where it still holds `old`.

    None for `old` is no file, and for `new` a file to remove. It gives a
    line that says what it did, or why it left the file as it is: a file
    that holds neither text, or a link on the way to it. A file that holds
    `new` already gives None. A drive that fails is `unavailable`, with
    the effect unknown.
    """
    try:
        if not os.path.lexists(own_dir):
            # A folder that is not there is read as holding nothing: no
            # copy to take away or to write over, only a new file to make.
            if new is None:
                return None
            if old is not None:
                return f"Your folder has no {name} now, so none was written."
            _make_own(own_dir)
        return _write_in(own_dir, name, old, new, ids)
    except OSError as error:
        return _not_written(name, error)


def put_own_file(
    own_dir: Path, name: str, new: str | None, ids: IdSource
) -> Failure | None:
    """Make one file of your folder hold `new`, whatever it held, or take it away.

    It is only for a file that Lamplighter writes and you never do: another is
    changed with `write_own_file`, which leaves your edits alone.
    """
    *folders, file = name.split("/")
    try:
        with ExitStack() as stack:
            if not os.path.lexists(own_dir):
                if new is None:
                    return None
                _make_own(own_dir)
            chain = _walk(stack, own_dir, folders)
            if isinstance(chain, str):
                # The skill's own file is behind the same folder, and is left too.
                return None
            if new is not None:
                _replace(_made(stack, chain, folders), file, new.encode(), ids)
            elif len(chain) > len(folders) and _kind(chain[-1], file) is not None:
                os.unlink(file, dir_fd=chain[-1])
                flush(chain[-1])
    except OSError as error:
        return _not_written(name, error)
    return None


def _not_written(name: str, error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"{name} could not be written in your folder: {error.strerror}."
        " The next lamplighter command tries again.",
        source="folder",
    )


def _write_in(
    own_dir: Path, name: str, old: str | None, new: str | None, ids: IdSource
) -> str | None:
    # The record's checks let a skill hold only SKILL.md and plainly named
    # references, and its name and a tool's are plain too, so no part of
    # `name` is empty, "." or "..".
    *folders, file = name.split("/")
    with ExitStack() as stack:
        chain = _walk(stack, own_dir, folders)
        if isinstance(chain, str):
            return f"Your copy of {name} {chain}, so it was left as it is."
        found = _found(chain, len(folders), file, old, new)
        if found == _encoded(new):
            # A removal cut short before its folders went is finished.
            return _tidied(chain, folders) if new is None else None
        if isinstance(found, str):
            return f"Your copy of {name} {found}, so it was left as it is."
        if found is None and old is not None:
            return f"Your folder has no {name} now, so none was written."
        if found != _encoded(old):
            return f"Your copy of {name} differs from both, so it was left as it is."
        if new is None:
            os.unlink(file, dir_fd=chain[-1])
            flush(chain[-1])
            return _tidied(chain, folders) or f"Removed {name} from your folder."
        _replace(_made(stack, chain, folders), file, new.encode(), ids)
        return f"Wrote {name} in your folder."


def _make_own(own_dir: Path) -> None:
    # Your folder is read as holding nothing when it is not there, so the
    # first file the loop writes makes it, private to you, as the folders
    # below it are made. The folder above it is opened as your folder's
    # path is read, following links.
    above = os.open(own_dir.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.mkdir(own_dir.name, 0o700, dir_fd=above)
        flush(above)
    finally:
        os.close(above)


def _walk(stack: ExitStack, own_dir: Path, folders: Sequence[str]) -> list[int] | str:
    # The open folders from yours down, stopping at the first that is not
    # there, or why one in the way is not a plain folder. Your folder
    # itself being a link raises, as a read of it does.
    chain = [_opened(stack, os.open(own_dir, _FOLDER_FLAGS))]
    for folder in folders:
        kind = _kind(chain[-1], folder)
        if kind is None:
            break
        if kind != stat.S_IFDIR:
            return f"is in {folder}, which {_not_plain(kind, 'folder')}"
        chain.append(_opened(stack, os.open(folder, _FOLDER_FLAGS, dir_fd=chain[-1])))
    return chain


def _found(
    chain: Sequence[int], depth: int, file: str, old: str | None, new: str | None
) -> bytes | str | None:
    # Your copy's bytes, None when there is none, or why it is not a plain
    # file. One byte more is read than either text holds, so a copy that
    # starts with one of them and goes on is seen to differ.
    if len(chain) <= depth:
        return None
    kind = _kind(chain[-1], file)
    if kind is None:
        return None
    if kind != stat.S_IFREG:
        return _not_plain(kind, "regular file")
    left = max(len(_encoded(old) or b""), len(_encoded(new) or b"")) + 1
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    opened = os.open(file, flags, dir_fd=chain[-1])
    try:
        return _read_up_to(opened, left)
    finally:
        os.close(opened)


def _tidied(chain: Sequence[int], folders: Sequence[str]) -> str | None:
    # A skill's folder left empty goes, or the next read of your folder
    # would find a skill with no SKILL.md. `skills` and `tools` stay. A
    # folder that still holds a file is left, since the loop never takes
    # away a file of yours, and a skill's folder left without its SKILL.md
    # is said.
    for depth in range(len(folders) - 1, 0, -1):
        if len(chain) <= depth + 1:
            continue
        held = os.listdir(chain[depth + 1])
        if held and depth == 1 and SKILL_FILE not in held:
            return (
                f"Your folder still has {'/'.join(folders[:2])}, holding"
                f" {', '.join(sorted(held))}, so it was left."
            )
        if held:
            return None
        os.rmdir(folders[depth], dir_fd=chain[depth])
        flush(chain[depth])
    return None


def _made(stack: ExitStack, chain: list[int], folders: Sequence[str]) -> int:
    # Makes each folder that is not there, private to you, and gives the
    # last one open.
    for folder in folders[len(chain) - 1 :]:
        os.mkdir(folder, 0o700, dir_fd=chain[-1])
        flush(chain[-1])
        chain.append(_opened(stack, os.open(folder, _FOLDER_FLAGS, dir_fd=chain[-1])))
    return chain[-1]


def _replace(folder: int, file: str, data: bytes, ids: IdSource) -> None:
    # A new file, flushed, then renamed over the old, so a kill leaves the
    # old text or the new and never part of one. Its name starts with a
    # dot and ends `.tmp`, so no read of your folder takes it.
    temporary = f".{file}.{ids.new_id()}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    opened = os.open(temporary, flags, 0o600, dir_fd=folder)
    try:
        try:
            _write_all(opened, data)
        finally:
            os.close(opened)
        os.rename(temporary, file, src_dir_fd=folder, dst_dir_fd=folder)
    except OSError:
        # The temporary file is taken away, and the error goes on.
        os.unlink(temporary, dir_fd=folder)
        raise
    flush(folder)


def _write_all(opened: int, data: bytes) -> None:
    # The mode is set again, as the open's mode is cut by the umask.
    os.fchmod(opened, 0o600)
    view = memoryview(data)
    while view:
        view = view[os.write(opened, view) :]
    flush(opened)


def _marked(done_file: Path) -> str | None:
    # The row id the mark names, or None when there is no mark.
    try:
        opened = os.open(done_file, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    try:
        return _read_up_to(opened, _MOST_MARK_BYTES).decode("utf-8", "replace")
    finally:
        os.close(opened)


def _mark(done_file: Path, row_id: str, ids: IdSource) -> Failure | None:
    # Written last, so a kill before it leaves the writes to be done
    # again, which finds them done.
    try:
        folder = os.open(done_file.parent, _FOLDER_FLAGS)
        try:
            _replace(folder, done_file.name, row_id.encode("utf-8"), ids)
        finally:
            os.close(folder)
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="unknown",
            message="The mark that your folder's writes are done could not be"
            f" written: {error.strerror}. The next lamplighter command looks again.",
            source="folder",
        )
    return None


def _read_up_to(opened: int, most: int) -> bytes:
    chunks: list[bytes] = []
    left = most
    while left > 0:
        chunk = os.read(opened, left)
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


def _kind(folder: int, name: str) -> int | None:
    # The kind of file a name is, looked at without following it, or None
    # when there is none.
    try:
        found = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return stat.S_IFMT(found.st_mode)


def _not_plain(kind: int, wanted: str) -> str:
    # Why a name of another kind than the one wanted is left.
    if kind == stat.S_IFLNK:
        return "is a symbolic link, which is never followed"
    return f"is not a {wanted}"


def _opened(stack: ExitStack, descriptor: int) -> int:
    stack.callback(os.close, descriptor)
    return descriptor


def _encoded(text: str | None) -> bytes | None:
    return None if text is None else text.encode("utf-8")
