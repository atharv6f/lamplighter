"""The fake's loop: what the app sees at a glance, and a change of its settings."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    CandidateGetParams,
    CandidateListParams,
    CandidateListReturns,
    ImprovementGetParams,
    ImprovementGetReturns,
    ImprovementSetParams,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.test_fake_repos import answer


def glance(service: FakeService) -> ImprovementGetReturns:
    found = answer(service.handlers["improvement.get"], ImprovementGetParams())
    assert isinstance(found, ImprovementGetReturns)
    return found


def test_a_change_of_the_loop_s_settings_moves_the_mark_once() -> None:
    service = FakeService()
    before = glance(service)
    change = service.handlers["improvement.set"]
    asked = ImprovementSetParams(wait_on=True, month_cost=25_000_000, request_id="r1")
    answer(change, asked)
    answer(change, ImprovementSetParams(wait_on=True, request_id="r2"))
    after = glance(service)
    assert after.wait.on and after.limits.month_cost == 25_000_000
    assert after.rev != before.rev
    assert service.world.changes == [{"loop_set": True}]


def test_the_fake_loop_has_no_candidate_yet() -> None:
    service = FakeService()
    listed = answer(service.handlers["candidate.list"], CandidateListParams())
    assert isinstance(listed, CandidateListReturns)
    assert listed.candidates == () and listed.rev == glance(service).rev
    one = answer(service.handlers["candidate.get"], CandidateGetParams(candidate="c"))
    assert isinstance(one, Refusal) and one.reason == "no_such"
