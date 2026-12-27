"""Finds the one skill among the files of a repository, a zip or a single file."""

import io
import zipfile
import zlib
from collections.abc import Iterable
from pathlib import PurePosixPath

from lamplighter.ports import Failure, SkillFolder, SourceFile

SKILL_FILE = "SKILL.md"
# Far more than a skill that can be loaded, and little enough for one answer
# to the app to hold all of it.
MOST_TEXT_BYTES = 200_000
MOST_FILES = 200
_TEXT_ENDINGS = (".md", ".txt")
_MOST_ENTRIES = 2_000
_ZIP_START = b"PK\x03\x04"
_SOURCE = "skill_folder"
# What a Mac puts beside the real files of a zip it makes.
_MAC_EXTRAS = ("__MACOSX", ".DS_Store")

NO_SKILL = "There's no SKILL.md there, so it isn't a skill."
SEVERAL = "There are {count} skills there. Add one at a time, by its own link."
TOO_LARGE = "That skill is too large to add."
BAD_ZIP = "That file couldn't be opened."


def not_a_skill(message: str) -> Failure:
    """Give the failure of a link or a file that holds no skill to add."""
    return Failure("invalid_input", "none", message, _SOURCE)


def skill_root(paths: Iterable[str], under: str = "") -> str | Failure:
    """Give the folder that holds the one SKILL.md at or below `under`.

    A skill that is the folder asked for wins over any below it, which are
    then files of its own.
    """
    roots = {
        str(PurePosixPath(path).parent)
        for path in paths
        if PurePosixPath(path).name == SKILL_FILE and is_below(path, under)
    }
    asked = str(PurePosixPath(under))
    if asked in roots:
        return asked
    if not roots:
        return not_a_skill(NO_SKILL)
    if len(roots) > 1:
        return not_a_skill(SEVERAL.format(count=len(roots)))
    return roots.pop()


def is_below(path: str, folder: str) -> bool:
    """Say whether the path lies in the folder, which is "" or "." for all."""
    return PurePosixPath(path).is_relative_to(PurePosixPath(folder))


def path_in(path: str, root: str) -> str:
    """Give the path as it reads from the folder `root`."""
    return str(PurePosixPath(path).relative_to(PurePosixPath(root)))


def may_be_text(path: str) -> bool:
    """Say whether a file of this name is one a skill can have the text of."""
    parts = PurePosixPath(path).parts
    plain = ".." not in parts and not path.startswith("/") and "\\" not in path
    return plain and path.endswith(_TEXT_ENDINGS)


def source_file(path: str, data: bytes | None) -> SourceFile:
    """Give the file with its text, or with none when it isn't UTF-8."""
    try:
        text = None if data is None else data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = None
    return SourceFile(path, text)


def skill_in_file(name: str, data: bytes) -> SkillFolder | Failure:
    """Read the skill in one file: a SKILL.md, or a zip that holds one.

    `name` is what `came_from` will say. Which of the two it is goes by its
    bytes. Nothing is written to the drive, and no more than the most a skill
    may hold is ever unpacked.
    """
    if data.startswith(_ZIP_START):
        try:
            return _skill_in_zip(name, data)
        except (
            zipfile.BadZipFile,
            zlib.error,
            # An entry with a password, a packing Python doesn't know, and an
            # entry that ends early, in this order.
            RuntimeError,
            NotImplementedError,
            EOFError,
            OSError,
            ValueError,
        ):
            return not_a_skill(BAD_ZIP)
    if len(data) > MOST_TEXT_BYTES:
        return not_a_skill(TOO_LARGE)
    file = source_file(SKILL_FILE, data)
    # A page of a site is text too. A skill's file starts with its header.
    if file.text is None or not file.text.startswith("---"):
        return not_a_skill(NO_SKILL)
    return SkillFolder(name, (file,))


def _skill_in_zip(name: str, data: bytes) -> SkillFolder | Failure:
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        entries = {
            each.filename: each
            for each in packed.infolist()
            if not each.is_dir()
            and not set(PurePosixPath(each.filename).parts) & set(_MAC_EXTRAS)
        }
        if len(entries) > _MOST_ENTRIES:
            return not_a_skill(TOO_LARGE)
        root = skill_root(entries)
        if isinstance(root, Failure):
            return root
        inside = {path: each for path, each in entries.items() if is_below(path, root)}
        if len(inside) > MOST_FILES:
            return not_a_skill(TOO_LARGE)
        files: list[SourceFile] = []
        left = MOST_TEXT_BYTES
        for path, entry in sorted(inside.items()):
            data_in = None
            if may_be_text(path):
                # The size an entry says is its maker's word, so what is
                # unpacked is counted.
                with packed.open(entry) as opened:
                    data_in = opened.read(left + 1)
                left -= len(data_in)
                if left < 0:
                    return not_a_skill(TOO_LARGE)
            files.append(source_file(path_in(path, root), data_in))
    return SkillFolder(name, tuple(files))
