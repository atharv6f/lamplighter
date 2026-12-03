"""Reads your own folder: AGENTS.md, and each skill under skills/, never through a link.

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
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.skill_header import SkillFile, read_skill_file

INSTRUCTIONS = "AGENTS.md"
SKILLS = "skills"
SKILL_FILE = "SKILL.md"
REFERENCES = "references"
MOST_REFERENCES = 32
_REFERENCE_ENDINGS = (".md", ".txt")
# Far above any skill a tool result can hold whole, so a file over it is
# refused before it is read, and a file that grows while it is read too.
MOST_SKILL_FILE_BYTES = 1_048_576

type FileHash = tuple[str, str]

# What a name is, looked at without following it.
_LINK, _FOLDER, _FILE, _OTHER = "link", "folder", "file", "other"
_LINK_REASON = "is a symbolic link, which is never followed"
# The characters a reference's name may hold. A name is put in the model's
# text and on the terminal as it is, so it holds no quote, tag or control.
_PLAIN_NAME = re.compile(r"[A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class ReadSkill:
    """One skill as read: its header's name and description, its body, its references.

    `references` are pairs of a file name and its text, sorted by name.
    `files` are pairs of a path relative to your own folder and the SHA-256
    of that file's bytes, for the config id.
    """

    name: str
    description: str
    body: str
    references: tuple[tuple[str, str], ...]
    files: tuple[FileHash, ...]


@dataclass(frozen=True, slots=True)
class OwnFolder:
    """What your own folder holds, before the size of each skill is checked.

    `instructions` is the text of AGENTS.md, or None when there is none, and
    `instructions_file` its path and hash. `refused` holds one line for each
    skill left out, naming its folder and the first reason.
    """

    instructions: str | None
    instructions_file: FileHash | None
    skills: tuple[ReadSkill, ...]
    refused: tuple[str, ...]


def read_own_folder(
    own_dir: Path, most_instructions_tokens: int, bytes_per_token: int
) -> OwnFolder:
    """Read AGENTS.md and every skill in `own_dir`.

    A folder that does not exist holds nothing. Raises ValueError when the
    folder is a link or not a folder, and when AGENTS.md is a link, is not a
    regular file, is over `most_instructions_tokens` at one token for every
    `bytes_per_token` bytes, is not UTF-8, or cannot be read: then nothing
    starts. A skill that breaks a rule is left out with a line in
    `refused`, and the rest are kept.
    """
    # Looked at before it is opened, because the error an open gives for a
    # link differs between Linux and macOS.
    kind = _kind(None, str(own_dir))
    if kind is None:
        return OwnFolder(None, None, (), ())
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
    finally:
        os.close(folder)
    if read is None:
        return OwnFolder(None, None, skills, refused)
    text, sha256 = read
    return OwnFolder(text, (INSTRUCTIONS, sha256), skills, refused)


def refused_line(folder: str, reason: str) -> str:
    """Give the line that says a skill was left out, and why.

    A folder name of other characters than letters, digits, ".", "-" and
    "_" is shown as Python writes it, so no character of it reaches the
    terminal as itself.
    """
    return f"The skill in {SKILLS}/{_shown(folder)} is left out: {reason}."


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
    size = found.st_size
    # A link or a folder is refused by the read below, with its own reason.
    if stat.S_ISREG(found.st_mode) and size > most_bytes:
        about = -(-size // bytes_per_token)
        return (
            f"is about {about} tokens, over context.max_instructions_tokens of"
            f" {most_tokens}"
        )
    data = _read_file(folder, INSTRUCTIONS, most_bytes)
    if data is None:
        return None
    if isinstance(data, str):
        return data
    try:
        return data.decode("utf-8"), hashlib.sha256(data).hexdigest()
    except UnicodeDecodeError:
        return "is not UTF-8"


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
    read = read_skill_file(text)
    if isinstance(read, str):
        return read
    if read.name != name:
        return f"the name in its header, {read.name}, is not the folder's name"
    references = _references(folder)
    if isinstance(references, str):
        return references
    return _read_skill(read, name, data, references)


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
            texts.append((file, body.decode("utf-8")))
        except UnicodeDecodeError:
            return f"{REFERENCES}/{file} is not UTF-8"
        files.append((f"{base}/{REFERENCES}/{file}", hashlib.sha256(body).hexdigest()))
    return ReadSkill(read.name, read.description, read.body, tuple(texts), tuple(files))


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
