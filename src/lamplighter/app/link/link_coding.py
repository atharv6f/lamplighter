"""What the capability `coding` reads its copies from on the owner link."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from lamplighter.app.code_settings import RUNNER_FILES, CodeSettings
from lamplighter.ports import TestRules, Workspace


@dataclass(frozen=True)
class Copies:
    """The copies of your repositories, and what a coding session knows of each one.

    By each repository's name: `rules` are its test rules, `default_branches`
    its default branch, and `github` its name on GitHub, for each that has
    one.
    """

    workspace: Workspace
    rules: Mapping[str, TestRules]
    default_branches: Mapping[str, str]
    github: Mapping[str, str]

    def runner_files(self, repo: str) -> tuple[str, ...]:
        """Give the files a repository's tests load on their own.

        A repository taken out of the settings since its copy was made
        has no rules now, and the names every repository starts with are
        given: a path the settings named is still worth a look.
        """
        rules = self.rules.get(repo)
        return RUNNER_FILES if rules is None else rules.runner_files


@dataclass(frozen=True)
class LinkCoding:
    """The copies as they are now, the session that holds each, and the settings.

    `copies()` gives None when the settings turn coding sessions off.
    `settings()` gives the `[code]` settings coding sessions read now, so a
    repository saved through the link shows with no restart, or None when
    coding sessions are off.
    `holders()` gives each copy an open run holds, with its session, or
    None while that is not known: in safe mode, in the reader, and while
    the service is still reading the runs a kill left open.
    """

    copies: Callable[[], Copies | None]
    holders: Callable[[], Mapping[str, str] | None]
    settings: Callable[[], CodeSettings | None]
