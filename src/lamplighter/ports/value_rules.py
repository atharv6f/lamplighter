"""The rules for text that names something, shared by every store's input check."""

import re
import unicodedata
from datetime import datetime

# A letter or digit first, so an id never reads as an option on a command
# line, and only characters that are safe in a file name.
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_EVENT_TYPE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_CHANNEL = re.compile(r"[a-z][a-z0-9_]{0,31}")
# Small letters, digits and -, a letter first: a job's id, which is also
# the rule of a check's name, since that name is a file's name.
_JOB_ID = re.compile(r"[a-z][a-z0-9-]{0,39}")
# Small letters and digits, with single hyphens between them, as the Agent
# Skills specification has it. It is also the name of the skill's folder.
_SKILL_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_LONGEST_SKILL_NAME = 64
# Small letters and digits, a letter first: a connected account's id, which
# also begins the names its tools have for the model.
_ACCOUNT_ID = re.compile(r"[a-z][a-z0-9]{0,15}")
_ARTIFACT_ID = re.compile(r"a-[0-9a-f]{12}")
_PART_ID = re.compile(r"p-[0-9a-f]{12}")
_COMMENT_ID = re.compile(r"c-[0-9a-f]{12}")
_ITEM_ID = re.compile(r"m-[0-9a-f]{12}")
_HASH = re.compile(r"[0-9a-f]{64}")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")

LONGEST_NATIVE_TEXT = 256
# Controls, half characters, and what ends a line or a paragraph.
_NOT_ON_A_LINE = {"Cc", "Cs", "Zl", "Zp"}
# What turns the order of the text after it. The joiners and marks that some
# scripts and emoji need are not among them.
_TURNS_TEXT = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def is_id(text: str) -> bool:
    """Say whether the text is a valid session id or run id."""
    return _ID.fullmatch(text) is not None


def is_job_id(text: str) -> bool:
    """Say whether the text is a valid job id: 1 to 40 of a-z, 0-9 and -."""
    return _JOB_ID.fullmatch(text) is not None


def is_skill_name(text: str) -> bool:
    """Say whether the text is a valid skill's name: 1 to 64 of a-z, 0-9 and -."""
    return len(text) <= _LONGEST_SKILL_NAME and _SKILL_NAME.fullmatch(text) is not None


def is_account_id(text: str) -> bool:
    """Say whether the text is a valid account's id: 1 to 16 of a-z and 0-9."""
    return _ACCOUNT_ID.fullmatch(text) is not None


def is_item_id(text: str) -> bool:
    """Say whether the text is a memory item's id: `m-` and 12 small hex digits."""
    return _ITEM_ID.fullmatch(text) is not None


def is_artifact_id(text: str) -> bool:
    """Say whether the text is an artifact's id: `a-` and 12 small hex digits."""
    return _ARTIFACT_ID.fullmatch(text) is not None


def is_part_id(text: str) -> bool:
    """Say whether the text is a part's id: `p-` and 12 small hex digits."""
    return _PART_ID.fullmatch(text) is not None


def is_comment_id(text: str) -> bool:
    """Say whether the text is a comment's id: `c-` and 12 small hex digits."""
    return _COMMENT_ID.fullmatch(text) is not None


def is_event_type(text: str) -> bool:
    """Say whether the text is a valid event type."""
    return _EVENT_TYPE.fullmatch(text) is not None


def is_channel(text: str) -> bool:
    """Say whether the text is a valid channel name."""
    return _CHANNEL.fullmatch(text) is not None


def is_native_text(text: str) -> bool:
    """Say whether the text is a valid id from a channel: 1 to 256 characters."""
    return 1 <= len(text) <= LONGEST_NATIVE_TEXT


def is_one_line(text: str) -> bool:
    """Say whether the text shows as one line of a list, in the order it is written."""
    return not any(
        char in _TURNS_TEXT or unicodedata.category(char) in _NOT_ON_A_LINE
        for char in text
    )


def is_hash(text: str) -> bool:
    """Say whether the text is a SHA-256 written as 64 lowercase hex characters."""
    return _HASH.fullmatch(text) is not None


def is_time_text(text: str) -> bool:
    """Say whether the text is a time in the one saved form, and a real date."""
    if _TIME.fullmatch(text) is None:
        return False
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def is_branch_name(name: str) -> bool:
    """Say whether git takes `name` as a branch, by `check-ref-format --branch`.

    `@` alone is refused too, though git takes it, since in a revision `@`
    means HEAD and so names no branch of its own.
    """
    if name in ("", "@", "HEAD") or name.startswith("-") or name.endswith((".", "/")):
        return False
    if any(text in name for text in ("..", "@{", "//")):
        return False
    if any(ord(c) < 0x20 or ord(c) == 0x7F or c in " ~^:?*[\\" for c in name):
        return False
    return all(
        part and not part.startswith(".") and not part.endswith(".lock")
        for part in name.split("/")
    )
