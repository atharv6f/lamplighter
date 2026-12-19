"""Tests for the audit's rates by check and by reason, from sampled labels only."""

from lamplighter.core.link.audit_rates import check_rates, second_look_rates
from lamplighter.core.wilson import wilson_bounds
from lamplighter.ports import AuditBody
from lamplighter.ports import owner_records as records


def _label(
    check: str = "tests-pass",
    answer: str = "right",
    *,
    sampled: bool = True,
    second_look: tuple[str, ...] = (),
) -> AuditBody:
    return AuditBody(
        week="2026-W51",
        session_id="s-1",
        run_id="r-1",
        check_id=check,
        check_hash="c" * 64,
        strength="verifies",
        answer="wrong" if answer == "wrong" else "right",
        packet="packets/one.txt",
        packet_hash="d" * 64,
        sampled=sampled,
        second_look=second_look,
    )


def _ppm(wrong: int, labelled: int) -> tuple[int, int]:
    low, high = wilson_bounds(wrong, labelled)
    return round(low * 1_000_000), round(high * 1_000_000)


def test_one_rate_per_check_in_name_order() -> None:
    labels = [
        _label("tests-pass", "wrong"),
        _label("tests-pass"),
        _label("tests-pass"),
        _label("answer-read"),
    ]

    rates = check_rates(labels)

    low, high = _ppm(1, 3)
    assert rates == (
        records.AuditRate(
            check="answer-read",
            labelled=1,
            wrong=0,
            low_ppm=0,
            high_ppm=_ppm(0, 1)[1],
        ),
        records.AuditRate(
            check="tests-pass", labelled=3, wrong=1, low_ppm=low, high_ppm=high
        ),
    )


def test_a_label_outside_the_sample_counts_in_no_rate() -> None:
    labels = [
        _label("tests-pass"),
        _label("tests-pass", "wrong", sampled=False),
        _label("answer-read", "wrong", sampled=False, second_look=("ran_late",)),
    ]

    assert [(r.check, r.labelled, r.wrong) for r in check_rates(labels)] == [
        ("tests-pass", 1, 0)
    ]
    assert [(r.reason, r.labelled) for r in second_look_rates(labels)] == [(None, 1)]


def test_no_labels_give_no_rows() -> None:
    assert check_rates([]) == ()
    assert second_look_rates([]) == ()


def test_reasons_come_in_contract_order_then_unmarked_passes() -> None:
    labels = [
        _label(second_look=("first_after_change", "after_repair")),
        _label("tests-pass", "wrong", second_look=("first_after_change",)),
        _label(),
        _label("tests-pass", "wrong"),
    ]

    rows = second_look_rates(labels)

    assert [(r.reason, r.labelled, r.wrong) for r in rows] == [
        ("after_repair", 1, 0),
        ("first_after_change", 2, 1),
        (None, 2, 1),
    ]
    low, high = _ppm(1, 2)
    assert (rows[1].low_ppm, rows[1].high_ppm) == (low, high)
