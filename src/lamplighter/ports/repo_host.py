"""The port that lists the repositories your GitHub account lets the agent reach."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class HostedRepo:
    """One repository: its name as `owner/name`, its default branch, who sees it.

    `pushed` is when it was changed last, as an ISO 8601 time in UTC, and
    empty for one never pushed to.
    """

    name: str
    default_branch: str
    private: bool
    pushed: str = ""


class RepoHost(Protocol):
    """Lists your repositories, and changes nothing.

    Callers can rely on this:

    - `repos` gives each repository the sign-in reaches, once, the one
      changed last first. It asks again at each call, so a repository you
      let the sign-in reach since shows. A list longer than the adapter reads
      is cut at its end, never in the middle.
    - An account that is not signed in is `needs_user`, and one whose
      sign-in the host turned down is `denied`. A host that cannot be
      reached, or whose answer cannot be read, is `unavailable`, and one
      that asks for a slower pace is `throttled`. Each effect is `none`.
    """

    async def repos(self) -> tuple[HostedRepo, ...] | Failure:
        """Give the repositories the sign-in reaches."""
        ...
