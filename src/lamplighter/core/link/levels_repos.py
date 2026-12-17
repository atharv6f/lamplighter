"""The level row of `repo.save`: how much a yes a change of a repository takes.

Naming a repository lets a coding session copy it, and with a remote push
a branch after a yes, so a new repository, a new or changed remote and a
new or changed test command add standing power and ask for the stronger
confirmation. A shorter test time, or a remote taken away, only takes
power away: the request is the press, and it is done at once. The folder,
the default branch and the name on GitHub say which code is copied and
where a review looks, so a change of any of them is strong too.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel


def strong(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change that adds power, whichever way it goes: strong."""
    del difference, facts
    return "strong"


def remote_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the remote: taken away is done, any other is strong."""
    del facts
    return "none" if difference.after is None else "strong"


def test_time_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the tests' time: shorter is done, longer is strong.

    A value that is not a whole number is strong, as a field with no rule is.
    """
    del facts
    before, after = difference.before, difference.after
    if type(before) is int and type(after) is int and after < before:
        return "none"
    return "strong"


REPO_LEVELS: Mapping[str, LevelRow] = {
    "repo.save": {
        # A repository the settings did not name.
        "repo": strong,
        "path": strong,
        "default_branch": strong,
        "remote": remote_level,
        "github": strong,
        "test_command": strong,
        "test_seconds": test_time_level,
    }
}
