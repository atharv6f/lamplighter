"""How often the passes you labelled were wrong: by check, and by second-look reason.

Pure. Only labels of the week's sample count: the sample is what makes a
rate fair, so a label you gave a run from its own page is never counted.
Each range is the 95% Wilson interval, in parts per million.
"""

from collections.abc import Sequence

from lamplighter.core.wilson import wilson_bounds
from lamplighter.ports import AuditBody
from lamplighter.ports import owner_records as records

_MILLION = 1_000_000


def check_rates(labels: Sequence[AuditBody]) -> tuple[records.AuditRate, ...]:
    """Give one rate for each check that passed a labelled run, by the check's name."""
    sampled = [label for label in labels if label.sampled]
    rates: list[records.AuditRate] = []
    for check in sorted({label.check_id for label in sampled}):
        of_check = [label for label in sampled if label.check_id == check]
        wrong = _wrong(of_check)
        low, high = _range(wrong, len(of_check))
        rates.append(
            records.AuditRate(
                check=check,
                labelled=len(of_check),
                wrong=wrong,
                low_ppm=low,
                high_ppm=high,
            )
        )
    return tuple(rates)


def second_look_rates(
    labels: Sequence[AuditBody],
) -> tuple[records.SecondLookRate, ...]:
    """Give one rate for each reason a labelled pass carried, then passes with none.

    A pass with two reasons counts in both. The reasons come in the order
    the contract lists them, and a reason no labelled pass carried has no
    row, as it has nothing to say.
    """
    sampled = [label for label in labels if label.sampled]
    rows: list[records.SecondLookRate] = []
    for reason in records.SECOND_LOOK_REASON_VALUES:
        rows.extend(
            _rate(reason, [one for one in sampled if reason in one.second_look])
        )
    rows.extend(_rate(None, [one for one in sampled if not one.second_look]))
    return tuple(rows)


def _rate(
    reason: records.SecondLookReason | None, labels: Sequence[AuditBody]
) -> list[records.SecondLookRate]:
    # One row, or none for no labels, which have no range.
    if not labels:
        return []
    wrong = _wrong(labels)
    low, high = _range(wrong, len(labels))
    return [
        records.SecondLookRate(
            reason=reason,
            labelled=len(labels),
            wrong=wrong,
            low_ppm=low,
            high_ppm=high,
        )
    ]


def _wrong(labels: Sequence[AuditBody]) -> int:
    return sum(label.answer == "wrong" for label in labels)


def _range(wrong: int, labelled: int) -> tuple[int, int]:
    low, high = wilson_bounds(wrong, labelled)
    return round(low * _MILLION), round(high * _MILLION)
