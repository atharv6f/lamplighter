"""The coding's wire: the service's copies of your repositories, or the reader's own."""

from lamplighter.app.code_copies import code_workspace
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import NoCoding


def wire_coding(sources: WireSources) -> LinkCoding:
    """Give the copies and their holders, in the service and in the reader alike.

    The service gives the copies its coding sessions work in, as they are
    now. The reader builds its own on the settings, as the copy commands
    do with no service running, and never knows who holds a copy.
    """
    service = sources.service
    if service is None:
        made = _reader_copies(sources)
        return LinkCoding(copies=lambda: made, holders=lambda: None)
    coding = service.coding
    return LinkCoding(copies=lambda: _copies_of(coding()), holders=service.holders)


def _copies_of(coding: CodingBuild | NoCoding) -> Copies | None:
    if isinstance(coding, NoCoding):
        return None
    return Copies(
        coding.workspace, coding.rules, coding.default_branches, coding.review.github
    )


def _reader_copies(sources: WireSources) -> Copies | None:
    code = sources.config.code
    if code is None:
        return None
    rules = {repo.name: rules_of_repo(repo, code) for repo in code.repos}
    return Copies(
        code_workspace(sources.config, code, sources.clock),
        rules,
        {repo.name: repo.default_branch for repo in code.repos},
        {repo.name: repo.github for repo in code.repos if repo.github},
    )
