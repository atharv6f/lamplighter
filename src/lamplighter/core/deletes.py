"""Whether a call that asks would delete something that nothing brings back.

The question of such a call says so in its title, and its yes is one of those the
owner's setting for authentication names. It is read from the names of tools and
programs, so it misses a delete that hides behind another name. It guards nothing:
the call asks either way, and the question shows it whole.
"""

import re

from lamplighter.core.policy import NO_UNDO
from lamplighter.ports import Action

_SHELL = "shell"
_NAMES_OF_TOOLS = frozenset(
    {"delete", "remove", "erase", "purge", "destroy", "empty", "unlink"}
)
_PROGRAMS = frozenset({"rm", "rmdir", "unlink", "shred", "srm", "-delete"})
_BETWEEN_NAMES = re.compile(r"[^A-Za-z]+")
# What can stand between two words of a command line.
_BETWEEN_WORDS = re.compile(r"[\s;&|()'\"`/]+")


def deletes_for_good(action: Action, rule_id: str) -> bool:
    """Say whether the call, asked about by the rule `rule_id`, deletes for good. Pure.

    A command is one only where no copy of the folder can be kept, since a copy
    brings back what it deletes.
    """
    if action.action_class != "irreversible":
        return False
    if action.tool != _SHELL:
        return not _NAMES_OF_TOOLS.isdisjoint(_BETWEEN_NAMES.split(action.tool.lower()))
    line = action.args.get("command")
    if rule_id != NO_UNDO or not isinstance(line, str):
        return False
    return not _PROGRAMS.isdisjoint(_BETWEEN_WORDS.split(line))
