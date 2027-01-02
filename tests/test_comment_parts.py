"""What a comment's helper is shown and may do, and which comment goes when."""

import asyncio
import dataclasses
import json
import time
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.core import comment_texts as words
from lamplighter.core.artifact_tools import artifact_run_spec
from lamplighter.core.asking import asking_run_spec
from lamplighter.core.comment_answer import PlainAnswer, could_be_all_of, plain_answer
from lamplighter.core.comment_change import CommentChange, CommentTools
from lamplighter.core.comment_end import CommentEnd
from lamplighter.core.comment_landing import Landing, land
from lamplighter.core.comment_message import CommentWork, comment_message
from lamplighter.core.comment_order import CommentReach, next_to_start
from lamplighter.core.comment_spec import comment_spec
from lamplighter.core.user_message import (
    has_outside_words,
    outside_words,
    shown_text,
    user_message_payload,
)
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactComment,
    ArtifactEdit,
    ArtifactForm,
    ArtifactType,
    CommentLine,
    Failure,
    MarkedWords,
    NewPartId,
    TakeOutPart,
    ToolResult,
    Unreadable,
)
from tests.artifact_kit import RUN, YOU, World, ids, open_world, text
from tests.comment_kit import FAULTY, UNREADABLE, PlainForm, desk
from tests.run_history import SPEC

ONE, TWO, THREE, FOUR = ids(1, 2, 3, 4)
FORM = PlainForm()


def comment(
    part_id: str | None, marked: str | None = None, *more: CommentLine
) -> ArtifactComment:
    first = CommentLine(1, "at", YOU, "waiting", "Make it shorter", None)
    return ArtifactComment(
        comment_id="c-000000000001",
        artifact_id="a-00000000000a",
        part_id=part_id,
        at_version=1,
        marked=None if marked is None else MarkedWords("", marked, ""),
        session_id=None,
        written_in_chat=True,
        lines=(first, *more),
    )


def section(world: World) -> ArtifactAt:
    """Give a heading with two paragraphs under it, and another heading."""
    world.make(
        text(1, "What to bring"),
        text(2, "Bread.", parent=ONE),
        text(3, "Cheese.", parent=ONE),
        text(4, "When"),
    )
    return world.now()


def shown_of(at: ArtifactAt, on: ArtifactComment, attempt: int = 1) -> str:
    work = CommentWork(on, at, FORM.scope(at, on.part_id), attempt)
    message = comment_message(work, FORM, False, "2026-12-01T09:00:00.000Z")
    assert message is not None
    return shown_text(user_message_payload(message))


def test_a_helper_is_shown_all_of_it_then_the_part_then_your_words(
    tmp_path: Path,
) -> None:
    at = section(open_world(tmp_path))
    assert shown_of(at, comment(TWO, marked="Bread")).split("\n\n") == [
        'The document "Picnic plan":',
        "What to bring",
        "Bread.",
        "Cheese.",
        "When",
        'The comment is on this part of it ("What to bring"):',
        "Bread.",
        'They marked these words in it: "Bread"',
        "Their comment:",
        "Make it shorter",
    ]
    assert "The comment is on all of it.\n\nTheir comment:" in shown_of(
        at, comment(None)
    )
    assert "The part was changed while you worked" in shown_of(at, comment(TWO), 2)


def test_what_is_from_outside_is_shown_as_such(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    at = section(world)
    work = CommentWork(comment(TWO), at, (TWO,), 1)
    message = comment_message(work, FORM, False, "2026-12-01T09:00:00.000Z")
    assert message is not None
    assert not has_outside_words(user_message_payload(message))

    assert message.commented is not None
    outside = dataclasses.replace(
        message, commented=dataclasses.replace(message.commented, outside=True)
    )
    payload = user_message_payload(outside)
    assert has_outside_words(payload)
    assert "Cheese." in outside_words(payload)
    assert "Make it shorter" not in outside_words(payload)
    wrapped, said = shown_text(payload).split("\n\n")
    assert json.loads(wrapped)["outside_text"] == message.commented.shown
    assert said == "Make it shorter"


def reach(
    number: int, *parts: str, here: bool = False, artifact: str = "a"
) -> CommentReach:
    held = frozenset(parts) if parts else None
    return CommentReach(f"c{number}", artifact, held, here)


@pytest.mark.parametrize(
    ("waiting", "at_work", "start"),
    [
        # Different parts, and different artifacts, go side by side.
        ([reach(1, ONE), reach(2, TWO)], (), ("c1", "c2")),
        ([reach(1), reach(2, artifact="b")], (), ("c1", "c2")),
        # The second on a part waits, also while the first is at work.
        ([reach(1, ONE), reach(2, ONE)], (), ("c1",)),
        ([reach(1, ONE), reach(2, ONE)], ("c1",), ()),
        # One on everything waits for those before it and holds those after.
        ([reach(1, ONE), reach(2), reach(3, TWO)], (), ("c1",)),
        # A section and a paragraph in it are one place.
        ([reach(1, ONE, TWO), reach(2, TWO)], (), ("c1",)),
        # Five at once, two on this Mac.
        ([reach(n, f"p{n}") for n in range(7)], (), ("c0", "c1", "c2", "c3", "c4")),
        ([reach(n, f"p{n}") for n in range(6)], ("c0", "c1", "c2", "c3"), ("c4",)),
        ([reach(n, f"p{n}", here=True) for n in range(4)], (), ("c0", "c1")),
        ([reach(n, f"p{n}", here=True) for n in range(4)], ("c0",), ("c1",)),
        # A full Mac holds back only its own.
        (
            [*(reach(n, f"p{n}", here=True) for n in range(3)), reach(3, "p3")],
            (),
            ("c0", "c1", "c3"),
        ),
    ],
)
def test_which_go_now(
    waiting: list[CommentReach], at_work: tuple[str, ...], start: tuple[str, ...]
) -> None:
    assert next_to_start(waiting, frozenset(at_work)) == start


def called(at: ArtifactAt, new: str) -> ToolResult:
    tools = CommentTools(CommentChange(FORM, at, (TWO,), TWO, "m"))
    result = asyncio.run(tools.call("change", {"text": new}))
    assert isinstance(result, ToolResult), result
    return result


def test_the_tool_checks_a_text_and_changes_nothing(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    at = section(world)
    assert called(at, "Rolls.") == ToolResult("Kept.", is_error=False, effect="none")
    refused = called(at, UNREADABLE)
    assert refused.is_error and refused.refused
    why = "That can't be put in.\nA paragraph can't look like a tag."
    assert refused.text == f"{why}\n{words.HOW_IT_GOES}"
    on_all = CommentTools(CommentChange(FORM, at, FORM.scope(at, None), None, "m"))
    result = asyncio.run(on_all.call("change", {"text": UNREADABLE}))
    assert isinstance(result, ToolResult)
    assert result.text == why
    assert world.now().version == 1


def test_a_text_that_changes_nothing_is_said_to(tmp_path: Path) -> None:
    at = section(open_world(tmp_path))
    said = called(at, "Bread.")
    assert (said.text, said.is_error, said.refused) == (words.ALREADY_SO, True, True)
    # After a change it takes that one back, and so it is kept.
    tools = CommentTools(CommentChange(FORM, at, (TWO,), TWO, "m"))
    for new, answer in (("Rolls.", "Kept."), ("Bread.", words.KEPT_INSTEAD)):
        result = asyncio.run(tools.call("change", {"text": new}))
        assert result == ToolResult(answer, is_error=False, effect="none")


def test_a_shorter_section_of_a_document_is_kept_at_once(tmp_path: Path) -> None:
    at = section(open_world(tmp_path))
    whole = CommentChange(FORM, at, FORM.scope(at, ONE), ONE, "m")
    result = asyncio.run(CommentTools(whole).call("change", {"text": "Bring food."}))
    assert result == ToolResult("Kept.", is_error=False, effect="none")


def test_the_tool_tells_what_a_text_makes_wrong_and_no_id(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    world.make(text(1, f"Old, with {FAULTY}."), text(2, "Bread."))
    said = called(world.now(), f"New, with {FAULTY}.").text
    # The fault that was there before is not the helper's.
    assert said.count(FAULTY) == 1
    assert said.startswith("Kept, but this is wrong now.")
    assert "p-" not in said


def test_a_helper_has_one_tool_and_nothing_of_the_chat(tmp_path: Path) -> None:
    at = section(open_world(tmp_path))
    entries = CommentTools(CommentChange(FORM, at, (TWO,), TWO, "m")).list_tools()
    assert [entry.spec.name for entry in entries] == ["change"]
    # The chat can ask you things, and make artifacts.
    chat = artifact_run_spec(asking_run_spec(SPEC), {"document": FORM})
    spec = comment_spec(chat, FORM)
    assert (spec.asks_you, spec.artifact_types) == (False, ())
    assert spec.kind == "comment"
    assert [(rule.decision, rule.tool) for rule in spec.rules] == [("allow", "change")]
    assert spec.memory is None
    assert spec.config_id != SPEC.config_id
    assert FORM.how_to in spec.system_texts[0]
    assert not set(SPEC.system_texts) & set(spec.system_texts[:1])
    assert spec.models == SPEC.models


@dataclasses.dataclass(frozen=True)
class NoAnswer(PlainForm):
    """A form that can't work out a change now, such as a sheet's calculator."""

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> Failure:
        return Failure("unavailable", "none", "The calculator is gone.", "form")


GOOD = CommentEnd("r-1", "It's shorter now.", "Rolls.", True, False, False)
NO_WORDS = dataclasses.replace(GOOD, words="")


def landed(
    folder: Path,
    end: CommentEnd,
    attempt: int = 1,
    form: ArtifactForm = FORM,
    parts: tuple[AddPart, ...] = (text(1, "Bread."),),
) -> tuple[str | Failure, CommentLine]:
    """Land `end` for a comment on a paragraph; give what came of it."""
    kit = desk(folder, parts, {})

    async def go() -> tuple[str | Failure, CommentLine]:
        on = await kit.comment(await kit.add(1, "Make it shorter", ONE))
        at = await kit.world.library.get(on.artifact_id)
        assert isinstance(at, ArtifactAt)
        change = CommentChange(form, at, form.scope(at, ONE), ONE, "m")
        landing = Landing(on, change, end, attempt, RUN, "run")
        came = await land(landing, kit.world.store, kit.world.comments)
        # Again, as after a kill: nothing more is written.
        assert await land(landing, kit.world.store, kit.world.comments) == came
        (_, *more) = (await kit.comment(on.comment_id)).lines
        assert len(more) <= 1
        return came, (more[0] if more else on.lines[0])

    return asyncio.run(go())


@pytest.mark.parametrize(
    ("end", "attempt", "came", "state", "said"),
    [
        (GOOD, 1, "over", "done", "It's shorter now."),
        # A helper that said nothing after its change.
        (
            dataclasses.replace(GOOD, words=""),
            1,
            "over",
            "done",
            "Changed a paragraph.",
        ),
        # The same text as before changes nothing.
        (
            dataclasses.replace(NO_WORDS, new_text="Bread."),
            1,
            "over",
            "done",
            words.NOTHING_TO_CHANGE,
        ),
        (
            dataclasses.replace(GOOD, words="How short?", new_text=None),
            1,
            "over",
            "asks",
            "How short?",
        ),
        # A run that a limit ended says so, and its text is not put in.
        (
            dataclasses.replace(GOOD, words="Stopped.", went_well=False),
            1,
            "over",
            "asks",
            "Stopped.",
        ),
        # One the app's own change ended starts over, three times at most.
        (
            dataclasses.replace(GOOD, went_well=False, again=True),
            2,
            "try_again",
            "waiting",
            "Make it shorter",
        ),
        (
            dataclasses.replace(GOOD, words="Changed.", went_well=False, again=True),
            3,
            "over",
            "asks",
            "Changed.",
        ),
    ],
)
def test_what_an_end_comes_to(
    tmp_path: Path, end: CommentEnd, attempt: int, came: str, state: str, said: str
) -> None:
    result, line = landed(tmp_path, end, attempt)
    assert (result, line.state, line.text) == (came, state, said)
    assert (line.landed_in is None) == (
        said not in (GOOD.words, "Changed a paragraph.")
    )


@dataclasses.dataclass(frozen=True)
class AsBoard(PlainForm):
    """A form that writes its parts as JSON, as a board's does."""

    type: ArtifactType = "whiteboard"

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        return json.dumps({"boxes": super().written(at, scope)})


BOARD = '{"boxes": [{"id": "b1", "text": "Item returned"}]}'


@pytest.mark.parametrize(
    ("new_text", "answer", "state", "said"),
    [
        # It was asked again and still wrote the new text to you: that is the change.
        (None, f"{BOARD}\n\nShortened it.", "done", "Shortened it."),
        (None, f"```json\n{BOARD}\n```", "done", "Changed a paragraph."),
        # These are no change to make, and what was said of one isn't repeated.
        (None, f"Done.\n{BOARD}\n{BOARD}", "asks", words.NOTHING_WAS_CHANGED),
        (None, f"{BOARD}\nLike this?", "asks", words.NOTHING_WAS_CHANGED),
        (None, f'Done. {{"no": "{UNREADABLE}"}}', "asks", words.NOTHING_WAS_CHANGED),
        ("Rolls.", f"Shortened it.\n\n{BOARD}", "done", "Shortened it."),
        ("Rolls.", BOARD, "done", "Changed a paragraph."),
        # The same text as before.
        ("Bread.", f"It was short.\n{BOARD}", "done", "It was short."),
    ],
)
def test_the_text_of_a_board_never_reaches_you(
    tmp_path: Path, new_text: str | None, answer: str, state: str, said: str
) -> None:
    end = dataclasses.replace(GOOD, words=answer, new_text=new_text)
    _, line = landed(tmp_path, end, form=AsBoard())
    assert (line.state, line.text) == (state, said)
    assert (line.landed_in is not None) == (state == "done" and new_text != "Bread.")


@dataclasses.dataclass(frozen=True)
class DropsTheNext(AsBoard):
    """A form that reads a new text as one without the paragraph after it."""

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        return super().scope(at, None)

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        edits = await super().rewrite(at, scope, text, new_id)
        assert isinstance(edits, tuple)
        return (*edits, TakeOutPart(TWO, at.version))


def test_a_text_written_to_you_that_leaves_other_parts_out_is_not_put_in(
    tmp_path: Path,
) -> None:
    end = dataclasses.replace(GOOD, words=f"Added it.\n{BOARD}", new_text=None)
    both = (text(1, "Bread."), text(2, "Cheese."))
    _, line = landed(tmp_path, end, form=DropsTheNext(), parts=both)
    assert (line.state, line.text) == ("asks", words.NOTHING_WAS_CHANGED)
    assert line.landed_in is None


FENCED = 'Done.\n```json title=x\n{"way": "down"}\n```\nCareful: Rent went too.'


@pytest.mark.parametrize(
    ("kind", "answer", "left"),
    [
        # What stands around it stays: it may be a warning.
        ("sheet", FENCED, "Done.\nCareful: Rent went too."),
        ("sheet", 'I guessed two: `{"a": 1}`. Right?', "I guessed two.\n. Right?"),
        ("whiteboard", 'Two:\n[{"id": "b1"}]\nand\n{"id": "b2"}', "Two.\nand"),
        ("whiteboard", 'Made it. {"boxes": [{"id": } It fits.', "Made it.\nIt fits."),
        ("whiteboard", 'Made it. {"boxes": [', "Made it."),
        ("sheet", 'It adds ["Rent", "Food"] and [Amount].', None),
        ("sheet", "Write this:\n```\n=SUM([Amount])\n```", None),
        ("page", "Blue now. <section><h1>Hi</h1></section> Ok?", "Blue now.\nOk?"),
        ("page", 'Blue.\n<div\n class="a">\n<p>Hi', "Blue.\nHi"),
        ("slides", "Bigger.\n```css\nh1 { top: 0 }\n```", "Bigger."),
        ("slides", "The new title:\n<h1>Hi</h1>", "The new title."),
        ("slides", "<h1> holds the title, and 5 < 6 > 4.", None),
        # In a document it may be what you asked about.
        ("document", FENCED, None),
    ],
)
def test_what_is_left_of_an_answer(
    kind: ArtifactType, answer: str, left: str | None
) -> None:
    assert plain_answer(answer, kind, "<p>Rolls</p>").words == (
        answer if left is None else left
    )


@dataclasses.dataclass(frozen=True)
class LongPart(AsBoard):
    """A form whose parts are much longer than the board above."""

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        return super().written(at, scope) + " " * 200


def test_a_piece_quoted_from_a_long_part_is_not_taken_for_all_of_it(
    tmp_path: Path,
) -> None:
    end = dataclasses.replace(GOOD, words=f"It says {BOARD} there.", new_text=None)
    _, line = landed(tmp_path, end, form=LongPart())
    assert (line.text, line.landed_in) == (words.NOTHING_WAS_CHANGED, None)


PAGE = f"<!DOCTYPE html>\n<main><h1>Walks</h1><form>{'<p>One</p>' * 60}</form></main>"


@pytest.mark.parametrize(
    "answer",
    [
        "The page uses `<h1>`, `<form>`, `<section>` and `<p>`.",
        f"It has `<div>` and `<p>`. {'It says a lot. ' * 40} See `</div>`.",
        "The title is <h1>Walks</h1>, and it is big.",
        "These:\n```html\n<h1>Walks</h1>\n<p>One</p>\n```\nThat is all.",
        # The part just as it is.
        f"It reads:\n{PAGE}",
    ],
)
def test_html_that_an_answer_quotes_stays(answer: str) -> None:
    assert plain_answer(answer, "page", PAGE) == PlainAnswer(answer, ())


def test_a_page_written_anew_is_not_a_quote() -> None:
    anew = PAGE.replace("Walks", "Long walks")
    found = plain_answer(f"I used `<h1>` for it.\n{anew}\nDone.", "page", PAGE)
    assert found == PlainAnswer("I used `<h1>` for it.\nDone.", (anew,))
    assert could_be_all_of(anew, PAGE)
    # A long list of what is on a page must never take the page's place.
    assert not could_be_all_of("<h1>Walks</h1>" * 60, PAGE)
    assert not could_be_all_of(PAGE[:100], PAGE)


def test_the_text_taken_out_is_given_without_its_fence() -> None:
    assert plain_answer(FENCED, "sheet", "{}").texts == ('{"way": "down"}',)
    page = "Blue.\n```html\n<p>Hi</p>\n```"
    assert plain_answer(page, "page", "<p>").texts == ("<p>Hi</p>",)
    assert plain_answer("Red. <p>Hi</p>", "page", "<p>").texts == ("<p>Hi</p>",)


@pytest.mark.parametrize("kind", ["whiteboard", "page"])
@pytest.mark.parametrize(
    "piece",
    [
        "\n",
        " ",
        "[",
        '{"',
        "[ ",
        "<",
        "<b>",
        "<b\n",
        "`",
        "``` ",
        '["a"] ',
        '{"a":1} ',
        "<b></b> ",
    ],
)
def test_a_long_run_of_anything_is_read_quickly(kind: ArtifactType, piece: str) -> None:
    began = time.process_time()
    plain_answer(f"Done.{piece * 12_000}x", kind, "<p>Rolls</p>" * 99)
    assert time.process_time() - began < 1


def test_a_change_that_cannot_be_put_in_says_so(tmp_path: Path) -> None:
    result, line = landed(tmp_path, GOOD, form=NoAnswer())
    assert (result, line.state, line.text) == ("over", "asks", words.NOT_TAKEN)


def test_the_words_a_helper_reads_are_the_approved_ones() -> None:
    assert words.comment_system("document") == (
        "You work on a document together with one person. They left a comment on it,"
        " mostly on one part. Other comments may be worked on at the same time by"
        " others, so stay with yours. If they want a change, call change with the"
        " whole new text of that part, then say in one short line what you did. If"
        " they only ask something, answer it in one or two sentences and change"
        " nothing. When it isn't clear what they want, make a good guess: they can"
        " undo a change with one press. Only when you need a fact that you don't"
        " have, ask for it and change nothing. You can't look anything up. If a"
        " comment needs that, say so and change nothing."
    )
    assert words.NOTHING_CHANGED_YET == (
        "Nothing is changed yet. If they want a change, call change now, with the"
        " whole new text in the call and not in your reply. If they only asked"
        " something, if you need a fact from them, or if it can't be done, change"
        " nothing."
    )
    assert words.ALREADY_SO == (
        "Nothing is changed: that is how it reads already. An empty text takes the"
        " part out."
    )
    assert words.HOW_IT_GOES == (
        "Only if they asked for this part to go, send an empty text."
    )
    assert words.kept_with_remarks("Kept.", ["The arrow says nothing."]) == (
        "Kept. This is open now:\nThe arrow says nothing.\nIf your own change forgot"
        " it, call change again. If it needs something they didn't say, leave it and"
        " tell them."
    )
    assert words.KEPT_INSTEAD == (
        "Kept, in place of the text you sent before. Only this one is put in, so it"
        " has to hold all that you change."
    )
    assert words.PART_OUT == "Kept. That part is taken out."
    assert words.others_lost('- row "Alma"', 2) == (
        "Nothing is changed yet. With your text these would be gone, or have other"
        ' words:\n- row "Alma"\nAnd 2 more.\n'
        "The text has to hold everything that stays, as it was, and not only what is"
        " new. Call change again with all of it. Only if they asked for this, send"
        " the same text again."
    )
    assert words.changed_a("item") == "Changed an item."
    assert words.changed_a(None) == "Changed it."
