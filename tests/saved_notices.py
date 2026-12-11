"""Reads the notices a service saved, as the owner link's list gives them."""

from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app.link.notices import notice_list
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from tests.link.test_notices import context_of
from tests.service_kit import Served


async def notices_in(made: Served) -> list[records.Notice]:
    """Give the notices in the store, newest first, as the list gives them.

    They are read through a connection of the test's own.
    """
    connection = open_database(made.folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    log = SqliteEventLog(connection, {}, 200_000)
    found = await notice_list(context_of(log), records.NoticeListParams())
    connection.close()
    assert isinstance(found, records.NoticeListReturns), found
    return list(found.notices)
