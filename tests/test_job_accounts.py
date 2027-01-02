"""A job uses only the accounts it was given, also where the app has another one."""

import dataclasses

import pytest

from lamplighter.core import Account, GrantedSet, narrowed_sets
from lamplighter.ports import ToolCallPart, ToolEntry
from tests.job_life_kit import ends, says
from tests.question_kit import asks
from tests.send_kit import CLUB_JOB, READ, SLACK, WAITING, Club, ClubTools

OTHER_READ = "slack2__read_channel"
OTHER_SEND = "slack2__send_message"
FAMILY = Account("slack2", "slack", "Slack", "Family")


class TwoAccounts(ClubTools):
    """The made-up chat app with two accounts."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        first = super().list_tools()
        second = [
            dataclasses.replace(
                each,
                spec=dataclasses.replace(
                    each.spec, name=each.spec.name.replace("slack__", "slack2__")
                ),
            )
            for each in first
            if each.spec.name.startswith("slack__")
        ]
        return tuple(sorted((*first, *second), key=lambda each: each.spec.name))


@pytest.mark.parametrize(
    "call",
    [
        ToolCallPart("c1", OTHER_READ, {}),
        ToolCallPart("c1", OTHER_SEND, {"to": "C1", "text": "Hello."}),
        ToolCallPart("c1", "open_slack2", {}),
        ToolCallPart("c1", "open_slack", {"account": "Family"}),
        ToolCallPart("c1", READ, {"account": "Family"}),
    ],
    ids=["read", "send", "open", "open by name", "pick"],
)
def test_the_app_s_other_account_can_be_neither_called_nor_opened(
    call: ToolCallPart,
) -> None:
    both = (
        *WAITING.connector_sets,
        GrantedSet("slack2.all", "A chat app.", (OTHER_READ, OTHER_SEND), FAMILY),
    )
    # As the service gives a job's run its tools.
    sets = narrowed_sets(both, CLUB_JOB.connector_tools)
    assert [each.account for each in sets if each.account] == [SLACK]
    named = tuple(each.name for each in sets)
    spec = dataclasses.replace(WAITING, connector_sets=sets, preloaded_sets=named)
    club = Club(spec, TwoAccounts)
    row = club.run(asks(call), ends(), says("I could not look there."))
    assert club.tools.reached == []
    results = [e.payload for e in club.events(row) if e.type == "tool_result"]
    assert results[0]["is_error"] is True
    # Nothing waits for a yes either, so no card can ask for the other account.
    assert club.waiting(row) == []
