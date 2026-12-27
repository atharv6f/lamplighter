"""The fake's connectors: what the app sees from a list, a get and each act."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ConnectorAddParams,
    ConnectorApproveParams,
    ConnectorChangeParams,
    ConnectorCheckParams,
    ConnectorCheckReturns,
    ConnectorGetParams,
    ConnectorGetReturns,
    ConnectorListParams,
    ConnectorListReturns,
    ConnectorRemoveParams,
    ConnectorSetAnswersParams,
    ConnectorSignOutParams,
    ToolAnswer,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.test_fake_repos import answer


def states(service: FakeService) -> dict[str, str]:
    listed = answer(service.handlers["connector.list"], ConnectorListParams())
    assert isinstance(listed, ConnectorListReturns)
    return {each.server: each.state for each in listed.connectors}


def tools(service: FakeService, server: str) -> ConnectorGetReturns:
    got = answer(service.handlers["connector.get"], ConnectorGetParams(server=server))
    assert isinstance(got, ConnectorGetReturns)
    return got


def test_one_server_is_ready_and_one_waits_for_its_first_approval() -> None:
    service = FakeService()
    assert states(service) == {"notes": "ready", "tasks": "not_approved"}
    shown = {
        tool.name: (tool.answer, tool.change) for tool in tools(service, "notes").tools
    }
    assert shown == {
        "notes_search": ("allow", "same"),
        "notes_delete": ("never", "new"),
    }


def test_an_approval_with_the_hash_shown_approves_and_a_stale_one_is_refused() -> None:
    service = FakeService()
    approve = service.handlers["connector.approve"]
    stale = ConnectorApproveParams(server="tasks", tools_hash="old", request_id="r1")
    refused = answer(approve, stale)
    assert isinstance(refused, Refusal) and refused.reason == "changed_since_shown"
    shown = tools(service, "tasks").connector.tools_hash
    fresh = ConnectorApproveParams(server="tasks", tools_hash=shown, request_id="r2")
    answer(approve, fresh)
    assert states(service)["tasks"] == "ready"


def test_an_answer_a_sign_out_and_a_check_each_show() -> None:
    service = FakeService()
    on = ConnectorSetAnswersParams(
        server="notes",
        answers=(ToolAnswer(tool="notes_delete", answer="ask"),),
        request_id="r1",
    )
    answer(service.handlers["connector.set_answers"], on)
    assert [tool.answer for tool in tools(service, "notes").tools] == ["allow", "ask"]
    out = ConnectorSignOutParams(server="notes", request_id="r2")
    answer(service.handlers["connector.sign_out"], out)
    checked = answer(
        service.handlers["connector.check"],
        ConnectorCheckParams(server="notes", request_id="r3"),
    )
    assert isinstance(checked, ConnectorCheckReturns)
    assert checked.connector.state == "sign_in_needed"
    assert service.world.changes == [
        {"answered": "notes"},
        {"signed_out": "notes"},
        {"checked": "notes"},
    ]


def test_a_server_the_fake_does_not_have_is_no_such_connector() -> None:
    service = FakeService()
    found = answer(
        service.handlers["connector.check"],
        ConnectorCheckParams(server="mail", request_id="r1"),
    )
    assert isinstance(found, Refusal) and found.reason == "no_such"


def test_an_offered_account_is_added_and_removed() -> None:
    service = FakeService()
    add = ConnectorAddParams(service="board", request_id="r1")
    answer(service.handlers["connector.add"], add)
    assert states(service)["board"] == "sign_in_needed"
    remove = ConnectorRemoveParams(server="board", request_id="r2")
    answer(service.handlers["connector.remove"], remove)
    assert "board" not in states(service)
    unknown = ConnectorAddParams(service="mail", request_id="r3")
    refused = answer(service.handlers["connector.add"], unknown)
    assert isinstance(refused, Refusal) and refused.reason == "no_such"


def test_a_second_account_of_an_app_has_an_id_of_its_own_and_can_be_the_main_one() -> (
    None
):
    service = FakeService()
    add = ConnectorAddParams(service="notes", request_id="r1")
    answer(service.handlers["connector.add"], add)
    change = ConnectorChangeParams(
        server="notes2", name="Home", main=True, request_id="r2"
    )
    answer(service.handlers["connector.change"], change)
    second = tools(service, "notes2").connector
    assert (second.service, second.name, second.main) == ("notes", "Home", True)
    assert not tools(service, "notes").connector.main
