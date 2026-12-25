"""A call that only a new sign-in helps saves the account it needs you to sign in to."""

import asyncio
from dataclasses import replace

import pytest

from lamplighter.core import TurnEnd, Waiting, run_turn
from lamplighter.ports import Failure, JsonObject, ToolCallPart
from tests.mail_kit import MAIL_SPEC, SIGN_IN_AGAIN, Mail, listing, mail_loop, sending
from tests.question_kit import asks, results, typed
from tests.run_history import AT, SESSION, inbound


def result_of(mail: Mail, call: ToolCallPart) -> JsonObject:
    """Run the one call, with your yes when it asks for one, and give its result."""
    loop = mail_loop(mail, asks(call))

    async def scenario() -> JsonObject:
        accepted = await loop.inbox.accept(inbound("m1", "Look at my mail."))
        assert not isinstance(accepted, Failure), accepted
        turned = await run_turn(SESSION, MAIL_SPEC, loop.deps)
        if isinstance(turned, Waiting):
            answered = await loop.inbox.accept(typed("m2", "yes", AT))
            assert not isinstance(answered, Failure), answered
            turned = await run_turn(SESSION, MAIL_SPEC, loop.deps)
        assert isinstance(turned, TurnEnd), turned
        (found,) = results(await loop.events(SESSION))
        return found

    return asyncio.run(scenario())


@pytest.mark.parametrize("call", [listing(), sending()], ids=["a read", "a change"])
def test_a_call_that_needs_a_new_sign_in_names_its_account(call: ToolCallPart) -> None:
    result = result_of(Mail(), call)
    assert result["failure_kind"] == "needs_user"
    assert result["sign_in_to"] == "mail"


def test_a_call_that_failed_for_another_reason_names_no_account() -> None:
    down = replace(SIGN_IN_AGAIN, kind="unavailable")
    result = result_of(Mail(refused=down), listing())
    assert result["failure_kind"] == "unavailable"
    assert "sign_in_to" not in result
