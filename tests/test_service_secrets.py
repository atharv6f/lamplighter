"""No part of the bot's token or of the ping URL is in any file the service writes.

The service runs with both secrets planted, through each of Telegram's
failures and a failing ping, with an error logged from a child logger and
one that reaches the excepthook. Then every file in the store and the
log's folder is read as bytes.
"""

import asyncio
import dataclasses
import logging
import sys
from pathlib import Path

import httpx

from lamplighter.adapters.heartbeat_ping import PING_NAME, HeartbeatPing
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.heartbeat_watch import PING_EVERY_S
from lamplighter.app.service import run_service
from lamplighter.app.service_log import log_to_file
from lamplighter.core import Held
from lamplighter.ports import Secret
from tests.fake_bot_api import TOKEN
from tests.service_kit import (
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.test_heartbeat_ping import URL
from tests.test_redaction import Hits

# The forms that must not be anywhere: each secret whole, and its secret part.
PARTS = (TOKEN, TOKEN.rpartition(":")[2], URL, URL.rpartition("/")[2])
# The logger whose records the test fills with both, on purpose.
PLANTED_LOGGER = "lamplighter.made_up"


class FailingWeb:
    """Healthchecks.io, faked: the first ping fails with the URL in its text."""

    def __init__(self) -> None:
        self.asked = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.asked += 1
        if self.asked == 1:
            raise httpx.ConnectError(f"made up refusal of {request.url}")
        return httpx.Response(500, text=f"made up page about {URL}")


class Records(logging.Handler):
    """Keeps each record as it was made, before any scrub."""

    def __init__(self) -> None:
        super().__init__()
        self.made: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.made.append(record)


def raw_text(record: logging.LogRecord) -> str:
    # The message with its arguments, and the traceback, as made.
    trace = (
        ""
        if record.exc_info is None
        else logging.Formatter().formatException(record.exc_info)
    )
    return record.getMessage() + trace


def files_under(*folders: Path) -> dict[Path, bytes]:
    return {
        path: path.read_bytes()
        for folder in folders
        for path in sorted(folder.rglob("*"))
        if path.is_file() and not path.is_socket()
    }


def planted_failures(made: Served) -> None:
    # Each row of Telegram's failure table, with the token in its words.
    for status in (500, 429, 409, 400, 403):
        made.api.refuse(
            "getUpdates",
            status,
            description=f"Made-up refusal about {TOKEN}",
            parameters={"retry_after": 1} if status == 429 else None,
        )
    made.api.break_with("getUpdates", httpx.ConnectError(f"made up {TOKEN}"))
    made.api.refuse("sendMessage", 400, description=f"Made-up bad request {TOKEN}")


def test_no_part_of_either_secret_reaches_a_file(short_tmp: Path) -> None:
    hits = Hits()
    token, ping_url = Secret("telegram", TOKEN), Secret(PING_NAME, URL)
    redaction = Redaction((token, ping_url), hits)
    logs = short_tmp / "logs"
    assert log_to_file(logs, redaction) is None
    records = Records()
    logging.getLogger().addHandler(records)
    web = FailingWeb()

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        planted_failures(made)
        made.api.message(f"Hello, here is {TOKEN} and {URL}.")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 1.")), made.clock, "answer"
        )
        # The second ping, which fails another way.
        await made.clock.advance(PING_EVERY_S)
        await until(lambda: web.asked >= 2, "ping again")
        child = logging.getLogger(PLANTED_LOGGER)
        try:
            raise ValueError(f"made up error with {TOKEN}")
        except ValueError:
            child.exception("Made-up failure about %s.", URL)
        stop_politely()
        return await ended(running)

    made = served(short_tmp / "s", redaction=redaction)
    ping = HeartbeatPing(Held(ping_url).get, httpx.MockTransport(web.handle))
    made = dataclasses.replace(made, parts=dataclasses.replace(made.parts, ping=ping))
    assert asyncio.run(scene(made)) == 0
    # The records after this are of the error the test raises on purpose.
    service_records = [r for r in records.made if r.name != PLANTED_LOGGER]
    try:
        raise RuntimeError(f"made up end with {URL}")
    except RuntimeError as error:
        sys.excepthook(RuntimeError, error, error.__traceback__)
    for handler in logging.getLogger().handlers:
        handler.flush()
    written = files_under(made.folder, logs)
    assert any(path.name == "state.db" for path in written)
    assert any(path.name == "service.log" for path in written)
    for path, data in written.items():
        for part in PARTS:
            assert part.encode() not in data, f"{path.name} holds a secret's part"
    # No record the service made holds either: only the test's own do.
    assert service_records
    for record in service_records:
        for part in PARTS:
            assert part not in raw_text(record), f"a record of {record.name}"
    # Both were planted where they would have been written, and replaced.
    assert {name for _, name in hits.calls} == {"telegram", PING_NAME}
    assert {store for store, _ in hits.calls} >= {"log", "inbox"}
    # Every planted failure was met.
    assert len(made.api.calls_of("getUpdates")) > 6
    assert web.asked >= 2
