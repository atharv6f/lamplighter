"""The wires that give the audit's handlers their parts."""

from lamplighter.app.link.audit_parts import AuditParts, LabelGiving
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.own_parts import WireSources


def wire_audit(sources: WireSources) -> AuditParts | None:
    """Give the sample's parts, in the service and the reader alike.

    None where `app/main.py` opened no book, as a test's link may not.
    """
    book = sources.built.find(BenchBook)
    if book is None:
        return None
    return AuditParts(book.ledger, sources.stores.log, sources.folder)


def wire_label_giving(sources: WireSources) -> LabelGiving | None:
    """Give a label's own parts, in the service only, as the reader takes no act."""
    service = sources.service
    if service is None:
        return None
    return LabelGiving(
        service.opened.stores.ledger, service.parts.ids, sources.code_revision
    )
