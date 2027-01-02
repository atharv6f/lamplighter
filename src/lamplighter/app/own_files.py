"""Reads your own folder: AGENTS.md, skills/ and tools/, never through a link.

Every name is opened through the descriptor of the folder above it, with
O_NOFOLLOW, as the tools open a path in the work folder. A link could
point at the work folder, which a tool can write, so a link anywhere is
refused and never followed.
"""

import errno
import hashlib
import os
import re
import stat
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.app.hidden_text import hidden_character, hidden_reason
from lamplighter.app.skill_header import SkillFile, read_skill_file

INSTRUCTIONS = "AGENTS.md"
SKILLS = "skills"
SKILL_FILE = "SKILL.md"
# Beside a skill kept on this Mac: its last text that models elsewhere may read.
SHARED_FILE = "SHARED.md"
REFERENCES = "references"
MOST_REFERENCES = 32
_REFERENCE_ENDINGS = (".md", ".txt")
# Far above any skill a tool result can hold whole, so a file over it is
# refused before it is read, and a file that grows while it is read too.
MOST_SKILL_FILE_BYTES = 1_048_576
TOOLS = "tools"
TOOL_FILE_ENDING = ".md"
# A tool description is read with every call of every run, which is how a
# poisoned description works, so it is kept short.
MOST_TOOL_DESCRIPTION_CHARS = 1_000
# Four bytes is the most one character takes in UTF-8.
_MOST_TOOL_FILE_BYTES = 4 * MOST_TOOL_DESCRIPTION_CHARS
# A tool's name as the model is told it.
_TOOL_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")

type FileHash = tuple[str, str]

# What a name is, looked at without following it.
_LINK, _FOLDER, _FILE, _OTHER = "link", "folder", "file", "other"
_LINK_REASON = "is a symbolic link, which is never followed"
# The characters a reference's name may hold. A name is put in the model's
# text and on the terminal as it is, so it holds no quote, tag or control.
_PLAIN_NAME = re.compile(r"[A-Za-z0-9._-]+")
_LEFT_OUT = " is left out: "


@dataclass(frozen=True, slots=True)
class ReadSkill:
    """One skill as read: its header's name and description, its body, its references.

    `references` are pairs of a file name and its text, sorted by name.
    `files` are pairs of a path relative to your own folder and the SHA-256
    of that file's bytes, for the config id. `text` is the whole of
    SKILL.md, header and body, as a stored config keeps it. `outside` says
    some of it was written after a chat had read text from outside,
    `by_others` that someone else wrote it, and `on` is False for one you
    turned off, which is kept and never offered to a model. `kept_here` says
    that only a model on this Mac may read it, and `shared` is then the last
    text of its SKILL.md that any model may, or None when there was none.
    """

    name: str
    description: str
    body: str
    references: tuple[tuple[str, str], ...]
    files: tuple[FileHash, ...]
    text: str
    outside: bool = False
    by_others: bool = False
    on: bool = True
    kept_here: bool = False
    shared: str | None = None


def open_view(skill: ReadSkill) -> ReadSkill | None:
    """Give the skill as a model elsewhere may read it, or None when none of it is.

    One kept on this Mac is then its last text from before it was. Your switch
    counts for both texts.
    """
    if not skill.kept_here:
        return skill
    if skill.shared is None:
        return None
    read = read_skill_file(skill.shared)
    if isinstance(read, str):
        # The text was read the same way when the skill was.
        raise ValueError(f"a skill's shared text does not read: {read}")
    return replace(
        skill,
        description=read.description,
        body=read.body,
        text=skill.shared,
        outside=read.outside,
        by_others=read.came_from is not None,
        kept_here=False,
        shared=None,
    )


def shared_problem(name: str, text: str) -> str | None:
    """Say why the text beside a skill kept on this Mac is no open text of it."""
    read = read_skill_file(text)
    if isinstance(read, str):
        return f"{SHARED_FILE}: {read}"
    if read.name != name or read.kept_here:
        return f"{SHARED_FILE} is not an earlier text of the skill for every model"
    return None


@dataclass(frozen=True, slots=True)
class OwnFolder:
    """What your own folder holds, before the size of each skill is checked.

    `instructions` is the text of AGENTS.md, or None when there is none, and
    `instructions_file` its path and hash. `refused` holds one line for each
    skill or tool description left out, naming its file and the first
    reason. `tool_descriptions` are pairs of a tool's name and the text of
    its `tools/<name>.md`, sorted by name, and `tool_files` the path and
    hash of each. Whether a tool of that name exists is not known here.
    """

    instructions: str | None
    instructions_file: FileHash | None
    skills: tuple[ReadSkill, ...]
    refused: tuple[str, ...]
    tool_descriptions: tuple[tuple[str, str], ...]
    tool_files: tuple[FileHash, ...]


def read_own_folder(
    own_dir: Path, most_instructions_tokens: int, bytes_per_token: int
) -> OwnFolder:
    """Read AGENTS.md and every skill in `own_dir`.

    A folder that does not exist holds nothing. Raises ValueError when the
    folder is a link or not a folder, and when AGENTS.md is a link, is not a
    regular file, is over `most_instructions_tokens` at one token for every
    `bytes_per_token` bytes, is not UTF-8, holds a character a reader cannot
    see, or cannot be read: then nothing
    starts. A skill or a tool description that breaks a rule is left out
    with a line in `refused`, and the rest are kept.
    """
    # Looked at before it is opened, because the error an open gives for a
    # link differs between Linux and macOS.
    kind = _kind(None, str(own_dir))
    if kind is None:
        return OwnFolder(None, None, (), (), (), ())
    if kind != _FOLDER:
        raise ValueError(f"context.own_dir {own_dir} {_kind_reason(kind)}")
    try:
        folder = os.open(own_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as error:
        raise ValueError(f"context.own_dir {own_dir} {_why(error)}") from error
    try:
        read = _instructions(folder, most_instructions_tokens, bytes_per_token)
        if isinstance(read, str):
            raise ValueError(f"{INSTRUCTIONS} in {own_dir} {read}")
        skills, refused = _skills(folder)
        tools, tools_refused = _tool_descriptions(folder)
    finally:
        os.close(folder)
    descriptions = tuple((name, text) for name, text, _ in tools)
    tool_files = tuple(
        (f"{TOOLS}/{name}{TOOL_FILE_ENDING}", sha256) for name, _, sha256 in tools
    )
    refused = (*refused, *tools_refused)
    if read is None:
        return OwnFolder(None, None, skills, refused, descriptions, tool_files)
    text, sha256 = read
    return OwnFolder(
        text, (INSTRUCTIONS, sha256), skills, refused, descriptions, tool_files
    )


def is_tool_name(text: str) -> bool:
    """Say whether the text has the form of a tool's name, as a file in tools/ is."""
    return _TOOL_NAME.fullmatch(text) is not None


def instructions_too_long(
    size_bytes: int, most_tokens: int, bytes_per_token: int
) -> str | None:
    """Say why instructions of this many bytes are too long to read, or None."""
    if size_bytes <= most_tokens * bytes_per_token:
        return None
    about = -(-size_bytes // bytes_per_token)
    return (
        f"is about {about} tokens, over context.max_instructions_tokens of"
        f" {most_tokens}"
    )


def refused_line(folder: str, reason: str) -> str:
    """Give the line that says a skill was left out, and why.

    A folder name of other characters than letters, digits, ".", "-" and
    "_" is shown as Python writes it, so no character of it reaches the
    terminal as itself.
    """
    return f"The skill in {SKILLS}/{_shown(folder)}{_LEFT_OUT}{reason}."


def left_out_skill(line: str) -> tuple[str, str] | None:
    """Give the folder and the reason of a line from `refused_line`, or None.

    The folder is as the line shows it.
    """
    head = f"The skill in {SKILLS}/"
    if not line.startswith(head) or not line.endswith("."):
        return None
    folder, said, reason = line[len(head) : -1].partition(_LEFT_OUT)
    return (folder, reason) if said else None


def tool_refused_line(file: str, reason: str) -> str:
    """Give the line that says a tool description was left out, and why."""
    return f"The tool description in {TOOLS}/{_shown(file)} is left out: {reason}."


def _shown(name: str) -> str:
    return name if _PLAIN_NAME.fullmatch(name) else ascii(name)


def _instructions(
    folder: int, most_tokens: int, bytes_per_token: int
) -> tuple[str, str] | str | None:
    most_bytes = most_tokens * bytes_per_token
    found = _look(folder, INSTRUCTIONS)
    if found is None:
        return None
    if isinstance(found, str):
        return found
    # A link or a folder is refused by the read below, with its own reason.
    too_long = instructions_too_long(found.st_size, most_tokens, bytes_per_token)
    if stat.S_ISREG(found.st_mode) and too_long is not None:
        return too_long
    data = _read_file(folder, INSTRUCTIONS, most_bytes)
    if data is None:
        return None
    if isinstance(data, str):
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "is not UTF-8"
    hidden = hidden_character(text)
    if hidden is not None:
        return hidden_reason(hidden)
    return text, hashlib.sha256(data).hexdigest()


def _skills(folder: int) -> tuple[tuple[ReadSkill, ...], tuple[str, ...]]:
    kind = _kind(folder, SKILLS)
    if kind is None:
        return (), ()
    if kind != _FOLDER:
        return (), (f"No skill is read: {SKILLS} {_kind_reason(kind)}.",)
    skills_folder = _open_folder(folder, SKILLS)
    if isinstance(skills_folder, str):
        return (), (f"No skill is read: {SKILLS} {skills_folder}.",)
    kept: list[ReadSkill] = []
    refused: list[str] = []
    try:
        for name in sorted(os.listdir(skills_folder)):
            if name.startswith("."):
                continue
            kind = _kind(skills_folder, name)
            # A name gone since the list was read is not a skill any more.
            if kind is None or kind in (_FILE, _OTHER):
                continue
            if kind != _FOLDER:
                refused.append(refused_line(name, _kind_reason(kind)))
                continue
            read = _skill(skills_folder, name)
            if isinstance(read, str):
                refused.append(refused_line(name, read))
            else:
                kept.append(read)
    finally:
        os.close(skills_folder)
    return tuple(kept), tuple(refused)


def _skill(skills_folder: int, name: str) -> ReadSkill | str:
    folder = _open_folder(skills_folder, name)
    if isinstance(folder, str):
        return folder
    try:
        return _skill_in(folder, name)
    finally:
        os.close(folder)


def _skill_in(folder: int, name: str) -> ReadSkill | str:
    data = _read_file(folder, SKILL_FILE, MOST_SKILL_FILE_BYTES)
    if data is None:
        return f"{SKILL_FILE} is missing"
    if isinstance(data, str):
        return f"{SKILL_FILE} {data}"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return f"{SKILL_FILE} is not UTF-8"
    hidden = hidden_character(text)
    if hidden is not None:
        return f"{SKILL_FILE} {hidden_reason(hidden)}"
    read = read_skill_file(text)
    if isinstance(read, str):
        return read
    if read.name != name:
        return f"the name in its header, {read.name}, is not the folder's name"
    references = _references(folder)
    if isinstance(references, str):
        return references
    skill = _read_skill(read, name, data, references)
    if isinstance(skill, str) or not read.kept_here:
        return skill
    return _with_shared(folder, skill)


def _with_shared(folder: int, skill: ReadSkill) -> ReadSkill | str:
    # The file is read only beside a skill that is kept here. Beside another it is
    # left from a write that was cut short, and means nothing.
    data = _read_file(folder, SHARED_FILE, MOST_SKILL_FILE_BYTES)
    if data is None:
        return skill
    if isinstance(data, str):
        return f"{SHARED_FILE} {data}"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return f"{SHARED_FILE} is not UTF-8"
    hidden = hidden_character(text)
    if hidden is not None:
        return f"{SHARED_FILE} {hidden_reason(hidden)}"
    problem = shared_problem(skill.name, text)
    if problem is not None:
        return problem
    path = f"{SKILLS}/{skill.name}/{SHARED_FILE}"
    file = (path, hashlib.sha256(data).hexdigest())
    return replace(skill, shared=text, files=(*skill.files, file))


def _read_skill(
    read: SkillFile,
    name: str,
    data: bytes,
    references: tuple[tuple[str, bytes], ...],
) -> ReadSkill | str:
    base = f"{SKILLS}/{name}"
    files = [(f"{base}/{SKILL_FILE}", hashlib.sha256(data).hexdigest())]
    texts: list[tuple[str, str]] = []
    for file, body in references:
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            return f"{REFERENCES}/{file} is not UTF-8"
        hidden = hidden_character(text)
        if hidden is not None:
            return f"{REFERENCES}/{file} {hidden_reason(hidden)}"
        texts.append((file, text))
        files.append((f"{base}/{REFERENCES}/{file}", hashlib.sha256(body).hexdigest()))
    return ReadSkill(
        read.name,
        read.description,
        read.body,
        tuple(texts),
        tuple(files),
        data.decode("utf-8"),
        read.outside,
        by_others=read.came_from is not None,
        on=read.on,
        kept_here=read.kept_here,
    )


def _tool_descriptions(
    folder: int,
) -> tuple[tuple[tuple[str, str, str], ...], tuple[str, ...]]:
    # Each kept file as its tool's name, its text and its hash, sorted by
    # name, and a line for each left out.
    kind = _kind(folder, TOOLS)
    if kind is None:
        return (), ()
    if kind != _FOLDER:
        return (), (f"No tool description is read: {TOOLS} {_kind_reason(kind)}.",)
    opened = _open_folder(folder, TOOLS)
    if isinstance(opened, str):
        return (), (f"No tool description is read: {TOOLS} {opened}.",)
    kept: list[tuple[str, str, str]] = []
    refused: list[str] = []
    try:
        for file in sorted(os.listdir(opened)):
            if file.startswith("."):
                continue
            read = _tool_description(opened, file)
            if isinstance(read, str):
                refused.append(tool_refused_line(file, read))
            elif read is not None:
                kept.append(read)
    finally:
        os.close(opened)
    return tuple(kept), tuple(refused)


def _tool_description(opened: int, file: str) -> tuple[str, str, str] | str | None:
    name = file.removesuffix(TOOL_FILE_ENDING)
    if name == file or not is_tool_name(name):
        return f"its name is not a tool's name and {TOOL_FILE_ENDING}"
    data = _read_file(opened, file, _MOST_TOOL_FILE_BYTES)
    if data is None:
        # Gone since the list was read.
        return None
    if isinstance(data, str):
        return f"it {data}"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "it is not UTF-8"
    hidden = hidden_character(text)
    if hidden is not None:
        return f"it {hidden_reason(hidden)}"
    if len(text) > MOST_TOOL_DESCRIPTION_CHARS:
        return (
            f"it is {len(text)} characters, over the most of"
            f" {MOST_TOOL_DESCRIPTION_CHARS}"
        )
    return name, text, hashlib.sha256(data).hexdigest()


def _references(folder: int) -> tuple[tuple[str, bytes], ...] | str:
    kind = _kind(folder, REFERENCES)
    if kind is None:
        return ()
    if kind != _FOLDER:
        return f"{REFERENCES} {_kind_reason(kind)}"
    opened = _open_folder(folder, REFERENCES)
    if isinstance(opened, str):
        return f"{REFERENCES} {opened}"
    try:
        return _reference_files(opened)
    finally:
        os.close(opened)


def _reference_files(opened: int) -> tuple[tuple[str, bytes], ...] | str:
    # The names are checked and counted before any file is read.
    names: list[str] = []
    for file in sorted(os.listdir(opened)):
        kind = _kind(opened, file)
        if not file.endswith(_REFERENCE_ENDINGS) or kind in (None, _FOLDER):
            continue
        if not _PLAIN_NAME.fullmatch(file):
            return (
                f"{REFERENCES}/{_shown(file)} has a name of other characters than"
                ' letters, digits, ".", "-" and "_"'
            )
        names.append(file)
    if len(names) > MOST_REFERENCES:
        return f"it has more than {MOST_REFERENCES} references"
    found: list[tuple[str, bytes]] = []
    for file in names:
        data = _read_file(opened, file, MOST_SKILL_FILE_BYTES)
        if isinstance(data, str):
            return f"{REFERENCES}/{file} {data}"
        if data is not None:
            found.append((file, data))
    return tuple(found)


def _look(folder: int | None, name: str) -> os.stat_result | str | None:
    # What the name is, without following it: None when it is not there,
    # or why it cannot be looked at. A name with no folder is a path.
    try:
        return os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    except OSError as error:
        return _why(error)


def _kind(folder: int | None, name: str) -> str | None:
    # One of the four kinds, None when it is not there, or why it cannot be
    # looked at.
    found = _look(folder, name)
    if found is None or isinstance(found, str):
        return found
    if stat.S_ISLNK(found.st_mode):
        return _LINK
    if stat.S_ISDIR(found.st_mode):
        return _FOLDER
    return _FILE if stat.S_ISREG(found.st_mode) else _OTHER


def _kind_reason(kind: str) -> str:
    if kind == _LINK:
        return _LINK_REASON
    if kind in (_FILE, _OTHER):
        return "is not a folder"
    return kind


def _open_folder(folder: int, name: str) -> int | str:
    try:
        return os.open(
            name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder
        )
    except OSError as error:
        return _why(error)


def _read_file(folder: int, name: str, most_bytes: int) -> bytes | str | None:
    # The bytes of a regular file, None when there is none, or why it was
    # refused. It is opened without waiting, so a pipe swapped in after the
    # look cannot hold the start, and the open file must be a regular one.
    # The read stops one byte past the limit, so a file that grows while it
    # is read is refused too.
    kind = _kind(folder, name)
    if kind is None:
        return None
    if kind not in (_FILE, _LINK, _FOLDER, _OTHER):
        return kind
    if kind == _LINK:
        return _LINK_REASON
    if kind != _FILE:
        return "is not a regular file"
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        opened = os.open(name, flags, dir_fd=folder)
    except OSError as error:
        return _why(error)
    try:
        return _read_opened(opened, most_bytes)
    except OSError as error:
        return _why(error)
    finally:
        os.close(opened)


def _read_opened(opened: int, most_bytes: int) -> bytes | str:
    found = os.fstat(opened)
    if not stat.S_ISREG(found.st_mode):
        return "is not a regular file"
    if found.st_size > most_bytes:
        return f"is {found.st_size} bytes, over the most of {most_bytes}"
    data = _read_up_to(opened, most_bytes + 1)
    if len(data) > most_bytes:
        return f"grew past the most of {most_bytes} bytes while it was read"
    return data


def _read_up_to(opened: int, most: int) -> bytes:
    chunks: list[bytes] = []
    left = most
    while left > 0:
        chunk = os.read(opened, min(left, 65_536))
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


def _why(error: OSError) -> str:
    if error.errno == errno.ELOOP:
        return _LINK_REASON
    if error.errno == errno.ENOTDIR:
        return "is not a folder"
    return f"cannot be read: {error.strerror}"
