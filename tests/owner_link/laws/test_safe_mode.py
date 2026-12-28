"""In safe mode every read still answers, and the status says safe mode.

The acts' half of this law comes with the first acts: each act whose rule
is `refused` is refused, a message is kept, and a remembered act gets its
first result.
"""

import asyncio
from typing import Any

from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import StatusGetReturns
from tests.owner_link.greeted import greeted
from tests.owner_link.laws.test_unknown_refused import fitting_params, offered_calls
from tests.owner_link.links import LinkUnderTest


def _first_page(name: str) -> dict[str, Any]:
    # A cursor is only ever one the service gave, so a client's first read
    # of a list names none. A timeline's cursor is `before`. An image or a
    # file starts with its first piece, which made-up text is not.
    params = fitting_params(name)
    params.pop("cursor", None)
    params.pop("before", None)
    if name in ("image.add", "file.add", "skill.look_file"):
        params |= {"offset": 0, "base64": "bWFkZQ=="}
    return params


def test_every_read_answers_in_safe_mode(link_under_test: LinkUnderTest) -> None:
    link_under_test.world.safe_mode_began()

    async def scenario() -> dict[str, JsonObject | Refusal]:
        connection, hello = await greeted(link_under_test)
        reads = offered_calls(hello, "read")
        assert reads
        return {name: await connection.read(name, _first_page(name)) for name in reads}

    answers = asyncio.run(scenario())

    # A read of one thing by a made-up id finds nothing, or no open question,
    # which is its answer whatever the mode: only another refusal breaks the law.
    refused = {
        name: found
        for name, found in answers.items()
        if isinstance(found, Refusal) and found.reason not in ("no_such", "not_open")
    }
    assert refused == {}
    answered = answers["status.get"]
    assert not isinstance(answered, Refusal)
    status = owner_wire.read_result(StatusGetReturns, answered)
    assert isinstance(status, StatusGetReturns), status
    assert status.status.state == "safe_mode"
    assert status.status.safe_mode is not None
