"""A map over the repositories `[code]` names now, read afresh at each use.

Coding sessions find a repository's rules, folder, remote and default
branch in maps by its name. Built once, a map would keep the
repositories the service started with. Each of these reads the `[code]`
settings as held at each look, so a repository you save or remove
through the app is taken up by the next copy, push or review, with no
restart.
"""

from collections.abc import Callable, Iterator, Mapping

from lamplighter.app.code_settings import CodeRepo, CodeSettings
from lamplighter.core import Held


class ReposNow[T](Mapping[str, T]):
    """Each repository's value by its name, from the `[code]` held at each look.

    `each(repo, code)` gives a repository's value, or None to leave it out,
    such as a remote for a repository that names none.
    """

    def __init__(
        self,
        held: Held[CodeSettings],
        each: Callable[[CodeRepo, CodeSettings], T | None],
    ) -> None:
        """Read the repositories from `held`, giving each one's value by `each`."""
        self._held = held
        self._each = each

    def __getitem__(self, name: str) -> T:
        """Give the value of the repository `name`, as the settings are now."""
        return self._now()[name]

    def __iter__(self) -> Iterator[str]:
        """Give the names of the repositories with a value, as they are now."""
        return iter(self._now())

    def __len__(self) -> int:
        """Count the repositories with a value, as they are now."""
        return len(self._now())

    def _now(self) -> Mapping[str, T]:
        code = self._held.get()
        found = {repo.name: self._each(repo, code) for repo in code.repos}
        return {name: value for name, value in found.items() if value is not None}
