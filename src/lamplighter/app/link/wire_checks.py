"""The wires that give the checks' handlers their parts."""

from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.checks_parts import CheckRunning, ChecksParts, CheckTrying
from lamplighter.app.link.own_parts import WireSources


def wire_checks(sources: WireSources) -> ChecksParts | None:
    """Give the parts a check is read from, in the service and the reader alike.

    None where `app/main.py` opened no book, as a test's link may not.
    """
    book = sources.built.find(BenchBook)
    if book is None:
        return None
    return ChecksParts(sources.folder / CHECKS_FOLDER, book.ledger)


def wire_check_trying(sources: WireSources) -> CheckTrying | None:
    """Give a try's parts, in the service only, as the reader starts no work."""
    service, running = sources.service, sources.built.find(CheckRunning)
    if service is None or running is None:
        return None
    return CheckTrying(
        running, service.parts.ids, sources.code_revision, service.workers
    )
