"""The coding's wire: the service's copies of your repositories, or the reader's own."""

from lamplighter.app.code_copies import listed_workspace
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.repo_map import RepoMap
from lamplighter.core import NoCoding
from lamplighter.ports import RepoHost

# Why the reader, which starts no session, lists no repository.
READER_LISTS_NONE = "Lamplighter isn't running, so no chat can work in a repository."


def wire_coding(sources: WireSources) -> LinkCoding:
    """Give the copies and their holders, in the service and in the reader alike.

    The service gives the copies its coding sessions work in, as they are
    now. The reader builds its own copies, as the copy commands do with no
    service running. It never knows who holds a copy, and lists no
    repository, since it starts no session in one.
    """
    service = sources.service
    if service is None:
        made = _reader_copies(sources)
        return LinkCoding(
            copies=lambda: made,
            holders=lambda: None,
            host=lambda: NoCoding(READER_LISTS_NONE),
        )
    coding = service.coding
    return LinkCoding(
        copies=lambda: _copies_of(coding()),
        holders=service.holders,
        host=lambda: _host_of(coding()),
    )


def _copies_of(coding: CodingBuild | NoCoding) -> Copies | None:
    if isinstance(coding, NoCoding):
        return None
    return Copies(
        coding.workspace, coding.rules, coding.default_branches, coding.review.github
    )


def _host_of(coding: CodingBuild | NoCoding) -> RepoHost | NoCoding:
    return coding if isinstance(coding, NoCoding) else coding.host


def _reader_copies(sources: WireSources) -> Copies | None:
    code = sources.config.code
    if code is None:
        return None
    return Copies(
        listed_workspace(sources.config, code, sources.clock),
        RepoMap(code, rules_of_repo),
        RepoMap(code, lambda repo, _: repo.default_branch),
        RepoMap(code, lambda repo, _: repo.github),
    )
