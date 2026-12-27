"""What a span says it was given and gave, and the names a person finds it by."""

import pytest

from lamplighter.core.run_spans import spans_of_run
from lamplighter.core.span_content import tool_content
from lamplighter.ports import (
    BlobHandle,
    Failure,
    ImagePart,
    JsonObject,
    ModelContent,
    SentLink,
    Span,
    TextContent,
    TextPart,
    ToolCallPart,
    to_plain,
)
from tests.span_kit import MadeUpLog, MadeUpRun, plain_run, tool_call
from tests.store_samples import REPORT


def of_kind(run: MadeUpRun, kind: str) -> list[Span]:
    return [made.span for made in spans_of_run(run.events) if made.span.kind == kind]


def one_step(*calls: ToolCallPart, said: str = "I will look.") -> MadeUpRun:
    """Give a run whose first step says a line and makes `calls`, each answered."""
    run = MadeUpLog().run()
    run.start("What is new?")
    run.request()
    run.reply(TextPart(said), *calls, reason="tool_calls")
    for call in calls:
        run.ran(call, f"Result of {call.id}.")
    run.request()
    run.reply(TextPart("Nothing."))
    run.ready("Nothing.")
    run.end()
    return run


def started_by(trigger: str, job_id: str | None = None) -> str:
    """Give the name of the span of a run started so."""
    run = MadeUpLog().run()
    run.add("run_started", {"trigger": trigger})
    run.add("user_message", {"text": "Do it.", "job_id": job_id})
    run.answered()
    run.end()
    (made,) = of_kind(run, "run")
    return made.name


def test_a_run_holds_the_message_it_answered_and_its_reply() -> None:
    run = one_step(tool_call("c1", "read_file", path="a.md"))

    (made,) = of_kind(run, "run")

    assert made.content == TextContent(given="What is new?", gave="Nothing.")


def test_a_run_with_two_messages_holds_both_and_one_with_no_reply_says_none() -> None:
    run = MadeUpLog().run()
    run.start("First.")
    run.add("user_message", {"text": "Second."})
    run.request()
    run.add("cancelled", {})
    run.end("cancelled")

    (made,) = of_kind(run, "run")

    assert made.content == TextContent(given="First.\n\nSecond.", gave=None)


def test_a_run_says_which_images_came_with_its_message() -> None:
    image = ImagePart(BlobHandle("9" * 64, 1_204, "image/jpeg"), 1_120, 840)
    run = MadeUpLog().run()
    run.add("run_started", {"trigger": "message"})
    run.add("user_message", {"text": "", "images": [to_plain(image)]})
    run.answered()
    run.end()

    (made,) = of_kind(run, "run")

    assert isinstance(made.content, TextContent)
    assert made.content.given == "[image, 1120 by 840 pixels]"


def test_a_tool_call_holds_its_arguments_and_its_result() -> None:
    run = one_step(
        tool_call("c1", "read_file", path="é.md", share=0.5),
        ToolCallPart("c2", "note", None, raw_arguments='{"n": ', parse_error="cut"),
    )

    read, note = of_kind(run, "tool")

    assert read.content == TextContent(
        given='{"path": "é.md", "share": 0.5}', gave="Result of c1."
    )
    assert note.content == TextContent(given='{"n": ', gave="Result of c2.")


def test_a_run_names_the_files_that_came_with_its_message() -> None:
    run = MadeUpLog().run()
    run.add("run_started", {"trigger": "message"})
    run.add("user_message", {"text": "Read it.", "files": [to_plain(REPORT)]})
    run.answered()
    run.end()

    (made,) = of_kind(run, "run")

    assert isinstance(made.content, TextContent)
    # Its second page is a scan, so the model was sent a picture of it.
    lines = ["Read it.", "[image, 1120 by 840 pixels]", "[file, tea.pdf]"]
    assert made.content.given == "\n\n".join(lines)


def test_a_run_names_what_its_message_linked() -> None:
    link = SentLink("chat", "sess-b", "The made-up trip", "Go?", outside=False, at=9)
    run = MadeUpLog().run()
    run.add("run_started", {"trigger": "message"})
    run.add("user_message", {"text": "Read it.", "links": [to_plain(link)]})
    run.answered()
    run.end()

    (made,) = of_kind(run, "run")

    assert isinstance(made.content, TextContent)
    assert made.content.given == "Read it.\n\n[chat, The made-up trip]"


def test_a_tool_call_says_which_images_its_result_held() -> None:
    image = to_plain(ImagePart(BlobHandle("9" * 64, 1_204, "image/jpeg"), 1_120, 840))
    given = {"call_id": "c1", "text": "Your lamp.", "images": [image]}
    run = MadeUpLog().run()
    result = run.add("tool_result", given)

    assert tool_content(result, None).gave == (
        "Your lamp.\n\n[image, 1120 by 840 pixels]"
    )


def test_two_calls_with_one_id_do_not_say_whose_arguments_they_had() -> None:
    run = one_step(tool_call("c1", "note", n=1), tool_call("c1", "note", n=2))

    assert [made.content for made in of_kind(run, "tool")] == [
        TextContent(given=None, gave="Result of c1.")
    ] * 2


def test_a_model_call_holds_its_whole_reply() -> None:
    call = tool_call("c1", "read_file", path="a.md")
    first, second = of_kind(one_step(call), "model")

    assert isinstance(first.content, ModelContent)
    assert first.content.reply is not None
    assert first.content.reply.parts == (TextPart("I will look."), call)
    assert isinstance(second.content, ModelContent)
    assert second.content.reply is not None
    assert second.content.reply.parts == (TextPart("Nothing."),)


def test_a_call_with_no_reply_or_one_of_another_shape_holds_none() -> None:
    run = MadeUpLog().run()
    run.start()
    asked = run.request()
    run.add("model_response", {"message": "not one"}, cause=asked.event_id)
    run.request()
    run.end("failed", "made_up")

    contents = [made.content for made in of_kind(run, "model")]

    assert len(contents) == 2
    for content in contents:
        assert isinstance(content, ModelContent)
        assert content.reply is None


def test_a_step_holds_what_the_model_wrote_and_the_calls_it_made() -> None:
    call = tool_call("c1", "read_file", path="a.md")
    first, second = of_kind(one_step(call), "step")

    assert first.content == TextContent(
        given=None, gave='I will look.\n\nread_file {"path": "a.md"}'
    )
    assert second.content == TextContent(given=None, gave="Nothing.")


def test_a_check_holds_its_evidence() -> None:
    run = MadeUpLog().run()
    run.start()
    run.request()
    run.checked(run.reply(TextPart("Done.")))
    run.end()

    (made,) = of_kind(run, "check")

    assert made.content == TextContent(given=None, gave="Made up.")


@pytest.mark.parametrize(
    ("trigger", "name"),
    [
        ("message", "chat message"),
        ("repair", "repair"),
        ("sub_run", "sub-run"),
        ("shadow", "rehearsal"),
        ("not one we know", "run"),
    ],
)
def test_a_run_is_named_by_what_started_it(trigger: str, name: str) -> None:
    assert started_by(trigger, "morning-brief") == name


def test_a_job_s_run_is_named_by_its_job_when_the_id_is_one() -> None:
    assert started_by("job", "morning-brief") == "job morning-brief"
    assert started_by("job", "Not an id\n") == "job"
    assert started_by("job") == "job"


def test_a_step_names_each_tool_it_called_once_and_none_the_model_made_up() -> None:
    run = MadeUpLog().run()
    run.start()
    read, made_up = tool_call("c1", "read_file"), tool_call("c2", "rm -rf")
    again, note = tool_call("c3", "read_file"), tool_call("c4", "note")
    run.request()
    run.reply(read, made_up, again, note, reason="tool_calls")
    run.ran(read)
    run.result(made_up, harness="unknown_tool")
    run.ran(again)
    run.ran(note)
    run.request()
    run.reply(TextPart("Done."))
    run.end()

    assert [made.name for made in of_kind(run, "step")] == [
        "step 1: read_file, note",
        "step 2",
    ]


def test_a_summary_call_is_named_as_one() -> None:
    run = MadeUpLog().run()
    run.start()
    run.summary(1)
    run.end()

    (made,) = of_kind(run, "model")

    assert made.name == "summary by made-up-1"


def glance(run: MadeUpRun, kind: str) -> list[JsonObject]:
    return [made.at_a_glance for made in of_kind(run, kind)]


def test_a_run_shows_its_cost_its_tokens_and_its_use_of_the_cache() -> None:
    assert glance(plain_run(), "run") == [
        {
            "cost": "$0.002468",
            "tokens sent": 300,
            "read from the cache": 80,
            "written to the cache": 20,
            "cache hit rate": "26.7%",
            "tokens written by the model": 40,
            "model calls": 2,
            "tool calls": 1,
            "ended": "done",
        }
    ]


def test_a_model_call_shows_its_own() -> None:
    run = MadeUpLog().run()
    run.start()
    run.request()
    run.reply(TextPart("Done."), first_text_ms=45)
    run.end()

    assert glance(run, "model") == [
        {
            "cost": "$0.001234",
            "tokens sent": 150,
            "read from the cache": 40,
            "written to the cache": 10,
            "cache hit rate": "26.7%",
            "tokens written by the model": 20,
            "ms to first text": 45,
        }
    ]


def test_a_fact_that_is_not_known_is_never_shown_as_zero() -> None:
    down = Failure(kind="timeout", effect="none", message="Slow.", source="t")
    run = MadeUpLog().run()
    run.start()
    run.request()
    run.reply(usage=None, cost=None, error=down)
    run.end("failed", "timeout")

    assert glance(run, "model") == [{"cost": "no price"}]
    assert glance(run, "run") == [
        {
            "cost": "no price",
            "model calls with no price": 1,
            "model calls": 1,
            "tool calls": 0,
            "ended": "failed",
            "ended because": "timeout",
        }
    ]
