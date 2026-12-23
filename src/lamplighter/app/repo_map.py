"""A map over the repositories a coding session may work on, by name.

Coding sessions find a repository's rules, folder, remote and default
branch in maps by its name. A repository on GitHub needs no entry in the
settings: its name, `owner/name`, is all there is to know. Several of
them worked in together have one entry too, by their joined name.
"""

from collections.abc import Callable, Iterator, Mapping

from lamplighter.app.code_settings import (
    CodeRepo,
    CodeSettings,
    joined_on_github,
    repo_on_github,
)
from lamplighter.ports import is_github_name, joined_name, repos_in


class RepoMap[T](Mapping[str, T]):
    """Each repository's value by its name.

    `each(repo, code)` gives a repository's value, or None to leave it out,
    such as a remote for a repository that names none. Any name on GitHub is
    found, but only the settings' repositories are listed, since which ones
    GitHub has is GitHub's to say.
    """

    def __init__(
        self, code: CodeSettings, each: Callable[[CodeRepo, CodeSettings], T | None]
    ) -> None:
        """Take the settings' repositories from `code`, each one's value by `each`."""
        self._code = code
        self._each = each
        values = {repo.name: each(repo, code) for repo in code.repos}
        self._listed = {
            name: value for name, value in values.items() if value is not None
        }

    def __getitem__(self, name: str) -> T:
        """Give the value of the repository `name`."""
        repos = repos_in(name)
        if name in self._listed or not all(map(is_github_name, repos)):
            return self._listed[name]
        # In any other order the name would be another copy's of the same ones.
        if joined_name(repos) != name:
            raise KeyError(name)
        one = repo_on_github if len(repos) == 1 else joined_on_github
        value = self._each(one(name), self._code)
        if value is None:
            raise KeyError(name)
        return value

    def __iter__(self) -> Iterator[str]:
        """Give the names of the settings' repositories with a value."""
        return iter(self._listed)

    def __len__(self) -> int:
        """Count the settings' repositories with a value."""
        return len(self._listed)
