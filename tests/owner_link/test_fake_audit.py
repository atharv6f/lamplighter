"""The fake's audit: the week's two runs, and labels given once."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    AuditLabelParams,
    AuditLabelReturns,
    AuditSampleParams,
    AuditSampleReturns,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.test_fake_repos import answer


def _sample(service: FakeService) -> AuditSampleReturns:
    found = answer(service.handlers["audit.sample"], AuditSampleParams())
    assert isinstance(found, AuditSampleReturns)
    return found


def _label(service: FakeService, run: str, label: str, request: str) -> object:
    params = AuditLabelParams(run=run, label=label, request_id=request)
    return answer(service.handlers["audit.label"], params)


def test_the_sample_holds_two_runs_with_no_label_and_no_rate() -> None:
    service = FakeService()
    sample = _sample(service)
    assert sample.week_of == "2026-11-23"
    assert [(one.run.id, one.label) for one in sample.runs] == [
        ("made-up-run-1", None),
        ("made-up-run-2", None),
    ]
    assert sample.runs[1].first_message is None
    assert [look.reason for look in sample.runs[1].run.second_look] == ["ran_late"]
    assert (sample.rates, sample.second_look) == ((), ())


def test_a_label_shows_in_the_sample_and_its_rates() -> None:
    service = FakeService()
    found = _label(service, "made-up-run-2", "wrong", "r1")
    assert found == AuditLabelReturns(at_pos=1)
    sample = _sample(service)
    assert [one.label for one in sample.runs] == [None, "wrong"]
    assert [(rate.labelled, rate.wrong) for rate in sample.rates] == [(1, 1)]
    assert [(rate.reason, rate.wrong) for rate in sample.second_look] == [
        ("ran_late", 1)
    ]


def test_a_label_is_given_once() -> None:
    service = FakeService()
    _label(service, "made-up-run-1", "right", "r1")
    assert _label(service, "made-up-run-1", "right", "r2") == AuditLabelReturns(
        at_pos=1
    )
    other = _label(service, "made-up-run-1", "wrong", "r3")
    assert isinstance(other, Refusal) and other.reason == "already_labelled"
    assert service.world.changes == [{"audit_labelled": "made-up-run-1"}]


def test_a_run_not_in_the_sample_and_a_label_not_right_or_wrong_are_refused() -> None:
    service = FakeService()
    missing = _label(service, "made-up-run-9", "right", "r1")
    assert isinstance(missing, Refusal) and missing.reason == "no_such"
    odd = _label(service, "made-up-run-1", "maybe", "r2")
    assert isinstance(odd, Refusal) and odd.reason == "bad_request"
    assert service.world.changes == []
