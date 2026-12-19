"""A run of the week's sample as the link sends it, and the day its week starts."""

import dataclasses
from datetime import date

from lamplighter.core import AuditedRun
from lamplighter.core.link import audit_run, week_of
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS
from tests.owner_link.samples import sample_record
from tests.test_audit_sample import PASS

RUN = sample_record(records.Run)


def _audited(
    first: str | None, reply: str = "Made-up reply.", outside: bool = False
) -> AuditedRun:
    return AuditedRun(
        session_id="sess-a",
        run_id="run-1",
        ended_at="2026-11-25T10:00:00.000Z",
        end_pos=9,
        first_message=first,
        reply=reply,
        verdict=PASS,
        reply_seqs=(4,),
        first_outside=outside,
    )


def test_a_message_you_typed_is_yours_and_the_reply_the_model_s() -> None:
    shown = audit_run(RUN, _audited("A made-up question.\t"), "right")
    assert shown.run == dataclasses.replace(RUN, label="right")
    assert shown.first_message is not None
    assert (shown.first_message.text, shown.first_message.source) == (
        "A made-up question.\t",
        "you",
    )
    # The tab is a character a reader cannot see.
    assert [one.name for one in shown.first_message.unseen] == ["U+0009"]
    assert (shown.reply.text, shown.reply.source) == ("Made-up reply.", "model")
    assert shown.label == "right"


def test_a_message_from_outside_is_marked_as_outside() -> None:
    shown = audit_run(RUN, _audited("Made-up text.", outside=True), None)
    assert shown.first_message is not None
    assert shown.first_message.source == "outside"
    assert (shown.label, shown.run.label) == (None, None)


def test_a_run_no_message_started_shows_none() -> None:
    assert audit_run(RUN, _audited(None), None).first_message is None


def test_long_texts_are_cut_to_the_link_s_limit() -> None:
    long = "x" * (TEXT_CHARS + 1)
    shown = audit_run(RUN, _audited(long, reply=long), None)
    assert shown.first_message is not None
    for text in (shown.first_message, shown.reply):
        assert (len(text.text), text.cut, text.whole) == (TEXT_CHARS, True, None)
    whole = audit_run(RUN, _audited("x" * TEXT_CHARS), None).first_message
    assert whole is not None and not whole.cut


def test_a_week_is_named_by_its_monday() -> None:
    assert week_of(date(2026, 11, 23)) == "2026-11-23"
    assert week_of(date(2026, 11, 29)) == "2026-11-23"
    assert week_of(date(2026, 11, 30)) == "2026-11-30"
