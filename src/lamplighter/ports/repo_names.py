"""The names of repositories on GitHub, one alone or several worked in together.

A coding session may work in several repositories at once. Its copy is
then one tree with a folder for each, and wherever one repository's name
goes, such as a copy's record, theirs goes joined into one.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping

from lamplighter.ports.workspace_rules import name_key

# How many repositories one session may work in. Each is fetched in turn
# before the first word, so a long list would keep you waiting.
MOST_TOGETHER = 10
# An account's name, and a repository's, as GitHub takes them. Only an
# account that a company manages has a `_`, before the company's short name.
_ON_GITHUB = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}/[A-Za-z0-9._-]{1,100}")
# No name on GitHub and none in the settings has one.
_JOINT = "+"


def is_github_name(name: str) -> bool:
    """Say whether `name` is a repository's name on GitHub, as `owner/name`."""
    plain = _ON_GITHUB.fullmatch(name) is not None
    return plain and name.split("/")[1] not in (".", "..")


def joined_name(repos: Iterable[str]) -> str:
    """Give the one name of `repos` together, the same in whatever order they come."""
    return _JOINT.join(sorted(set(repos)))


def repos_in(name: str) -> tuple[str, ...]:
    """Give the repositories a name stands for: one, or the several joined in it."""
    return tuple(name.split(_JOINT))


def folders_of(name: str) -> Mapping[str, str]:
    """Give each repository's folder in the copy of a joined name, by its name.

    It is the repository's own name, or `owner@name` for two that would
    share a folder on a Mac's disk, which sees no difference of case.
    """
    repos = repos_in(name)
    short = {repo: repo.split("/")[-1] for repo in repos}
    shared = Counter(name_key(folder) for folder in short.values())
    return {
        repo: folder if shared[name_key(folder)] == 1 else repo.replace("/", "@")
        for repo, folder in short.items()
    }
