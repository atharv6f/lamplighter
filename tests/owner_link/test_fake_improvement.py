"""The fake's loop: what the app sees at a glance, and a change of its settings."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    CandidateGetParams,
    CandidateListParams,
    CandidateListReturns,
    CandidatePromoteParams,
    CandidateTryParams,
    CandidateWithdrawParams,
    ImprovementGetParams,
    ImprovementGetReturns,
    ImprovementGoBackParams,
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


def test_the_fake_loop_has_nothing_to_try_promote_withdraw_or_go_back_to() -> None:
    service = FakeService()
    asks = {
        "candidate.promote": CandidatePromoteParams(
            candidate="c", candidate_rev="r", not_measured=False, request_id="r1"
        ),
        "candidate.withdraw": CandidateWithdrawParams(candidate="c", request_id="r2"),
        "candidate.try": CandidateTryParams(
            candidate="c", candidate_rev="r", request_id="r4"
        ),
        "improvement.go_back": ImprovementGoBackParams(to="c", request_id="r3"),
    }
    reasons = {}
    for call, params in asks.items():
        found = answer(service.handlers[call], params)
        assert isinstance(found, Refusal)
        reasons[call] = found.reason
    assert reasons == {
        "candidate.promote": "no_such",
        "candidate.withdraw": "no_such",
        "candidate.try": "no_such",
        "improvement.go_back": "changed_since_shown",
    }
    assert service.world.changes == []
