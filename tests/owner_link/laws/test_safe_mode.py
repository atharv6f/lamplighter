"""In safe mode every read still answers, and the status says safe mode.

The acts' half of this law comes with the first acts: each act whose rule
is `refused` is refused, a message is kept, and a remembered act gets its
first result.
"""

import asyncio

from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import StatusGetReturns
from tests.owner_link.greeted import greeted
from tests.owner_link.laws.test_unknown_refused import fitting_params, offered_calls
from tests.owner_link.links import LinkUnderTest


def test_every_read_answers_in_safe_mode(link_under_test: LinkUnderTest) -> None:
    link_under_test.world.safe_mode_began()

    async def scenario() -> dict[str, JsonObject | Refusal]:
        connection, hello = await greeted(link_under_test)
        reads = offered_calls(hello, "read")
        assert reads
        return {
            name: await connection.read(name, fitting_params(name)) for name in reads
        }

    answers = asyncio.run(scenario())

    refused = {
        name: found for name, found in answers.items() if isinstance(found, Refusal)
    }
    assert refused == {}
    answered = answers["status.get"]
    assert not isinstance(answered, Refusal)
    status = owner_wire.read_result(StatusGetReturns, answered)
    assert isinstance(status, StatusGetReturns), status
    assert status.status.state == "safe_mode"
    assert status.status.safe_mode is not None
