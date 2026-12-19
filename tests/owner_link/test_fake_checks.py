"""The fake's checks: one check, worth less until a try, and verified after."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    CheckGetParams,
    CheckGetReturns,
    CheckTryParams,
    CheckTryReturns,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.fake_checks import NAME
from tests.owner_link.test_fake_repos import answer


def _get(service: FakeService, name: str = NAME) -> object:
    return answer(service.handlers["check.get"], CheckGetParams(check=name))


def test_the_check_is_worth_less_until_a_try() -> None:
    service = FakeService()
    before = _get(service)
    assert isinstance(before, CheckGetReturns)
    assert (before.check.measured, before.check.planted) == ("none", ())
    params = CheckTryParams(check=NAME, request_id="r1")
    tried = answer(service.handlers["check.try"], params)
    assert isinstance(tried, CheckTryReturns)
    assert (tried.operation.state, tried.operation.done) == ("done", 7)
    after = _get(service)
    assert isinstance(after, CheckGetReturns)
    assert (after.check.strength, after.check.measured) == ("verifies", "clean")
    assert all(case.caught for case in after.check.planted)
    assert isinstance(tried.operation.result, dict)
    assert tried.operation.result["measured"] == "clean"


def test_another_name_is_no_such() -> None:
    service = FakeService()
    found = _get(service, "not-there")
    assert isinstance(found, Refusal) and found.reason == "no_such"
    params = CheckTryParams(check="not-there", request_id="r1")
    tried = answer(service.handlers["check.try"], params)
    assert isinstance(tried, Refusal) and tried.reason == "no_such"
    assert service.world.changes == []
