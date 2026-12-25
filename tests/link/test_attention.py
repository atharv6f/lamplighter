"""The attention list's pure parts: joined oldest first, a mark, an entry."""

import dataclasses

from lamplighter.core.link import attention_mark, attention_of, question_entry
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_records import MarkedText
from tests.owner_link.samples import sample_record

LINE = MarkedText(text="Made-up line.", source="harness", unseen=(), cut=False)


def entry(entry_id: str, since: str) -> records.AttentionEntry:
    return records.AttentionEntry(id=entry_id, kind="question", since=since, line=LINE)


def test_each_source_s_entries_are_joined_oldest_first() -> None:
    first = [entry("question:b", "2026-12-01T09:00:02Z")]
    second = [
        entry("question:c", "2026-12-01T09:00:03Z"),
        entry("question:a", "2026-12-01T09:00:01Z"),
    ]
    joined = attention_of([first, second])
    assert [each.id for each in joined] == ["question:a", "question:b", "question:c"]


def test_entries_of_one_moment_keep_one_order_whatever_order_they_came_in() -> None:
    same = "2026-12-01T09:00:00Z"
    one, two = entry("question:b", same), entry("question:a", same)
    assert attention_of([[one, two]]) == attention_of([[two], [one]])
    assert [each.id for each in attention_of([[one, two]])] == [
        "question:a",
        "question:b",
    ]


def test_the_mark_moves_when_an_entry_comes_or_goes_and_not_otherwise() -> None:
    a = entry("question:a", "2026-12-01T09:00:01Z")
    b = entry("question:b", "2026-12-01T09:00:02Z")
    assert attention_mark([a]) == attention_mark([a])
    assert attention_mark([a]) != attention_mark([a, b])
    assert attention_mark([a, b]) != attention_mark([b])
    assert attention_mark([]) != attention_mark([a])


def test_the_mark_moves_when_something_begins_to_wait_for_an_entry() -> None:
    at = "2026-12-01T09:00:01Z"
    alone = entry("sign_in_ending:mail", at)
    chat = records.HeldUp(session="s1", since=at)
    one = dataclasses.replace(alone, holds_up=(chat,))
    two = dataclasses.replace(
        alone, holds_up=(chat, records.HeldUp(session="s2", since=at))
    )
    assert len({attention_mark([each]) for each in (alone, one, two)}) == 3


def test_a_question_s_entry_names_it_by_its_own_words_and_ids() -> None:
    question = dataclasses.replace(
        sample_record(records.Question),
        id="q1",
        session="s" * 64,
        run="run-1",
        at="2026-12-01T09:00:05Z",
        summary=dataclasses.replace(LINE, text="put asks for your yes."),
    )
    found = question_entry(question)
    assert found == records.AttentionEntry(
        id="question:q1",
        kind="question",
        since="2026-12-01T09:00:05Z",
        line=question.summary,
        due=question.expires_at,
        session="s" * 64,
        run="run-1",
        question="q1",
    )
