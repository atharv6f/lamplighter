"""Asking a chat about Connections, and having it allow less."""

from pathlib import Path

import pytest

from lamplighter.ports.owner_link import Refusal
from tests.link.test_connectors import Bench, made_bench
from tests.own_pages.kit import Script, Talk, change, look, play


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    made = made_bench(tmp_path)
    made.approve()
    return made


def _answers(text: str) -> str:
    [line] = [each for each in text.splitlines() if "(notes)" in each]
    return line


def test_a_look_gives_what_may_be_done_with_each_tool(
    short_tmp: Path, bench: Bench
) -> None:
    async def scene(you: Talk) -> None:
        chat = await you.start("What may you do in my notes?")
        [text] = await you.results(chat)
        assert text.startswith("Accounts here: 1.\n")
        assert _answers(text) == (
            "Notes (notes): ready. Without asking: notes__list_notes."
            " Asks first: notes__add_note."
        )
        [step] = await you.steps(chat)
        assert step.pages is not None
        assert [(each.page, each.id) for each in step.pages] == [
            ("connections", "notes")
        ]
        # The state is in the harness's own words, and the name is not.
        [row] = step.pages
        assert row.note is not None
        assert (row.title.source, row.note.source) == ("outside", "harness")

    play(short_tmp, [look("connections")], scene, bench.parts)


def test_less_is_done_at_once_and_its_undo_takes_a_touch(
    short_tmp: Path, bench: Bench
) -> None:
    script = Script([look("connections"), change("allow_less", "notes", "never")])
    script.moves.append(look("connections"))

    async def scene(you: Talk) -> None:
        chat = await you.start("Don't use my notes.")
        before, done, after = await you.results(chat)
        assert done.endswith(": Lamplighter doesn't use Notes.")
        assert "Never: notes__list_notes, notes__add_note." in _answers(after)
        plan = await you.undoable(chat)
        pressed = await you.undo(chat)
        assert isinstance(pressed, Refusal)
        assert pressed.challenge is not None
        assert [each.text for each in pressed.challenge.statement] == [
            "Lamplighter may do in Notes what it could before."
        ]
        await you.touch("undo.apply", session=chat, plan_hash=plan.plan_hash)
        script.moves[:] = [look("connections")]
        await you.say(chat, "And now?")
        assert _answers((await you.results(chat))[-1]) == _answers(before)

    play(short_tmp, script, scene, bench.parts)


def test_more_is_never_allowed_from_a_chat(short_tmp: Path, bench: Bench) -> None:
    moves = [
        change("allow_less", "notes", "allow"),
        change("allow_less", "nobody", "ask"),
        change("allow_less", "notes__list_notes", "never"),
        change("allow_less", "notes__list_notes", "ask"),
        look("connections"),
    ]

    async def scene(you: Talk) -> None:
        chat = await you.start("Do more in my notes.")
        more, nobody, less, no_more, after = await you.results(chat)
        assert more == "Give to as ask or never."
        assert nobody.startswith("No account and no tool has the id nobody.")
        assert less.endswith(": Lamplighter doesn't use list notes in Notes.")
        assert no_more == (
            "list notes in Notes may do no more than that now, so nothing was changed."
        )
        assert _answers(after) == (
            "Notes (notes): ready. Asks first: notes__add_note."
            " Never: notes__list_notes."
        )

    play(short_tmp, moves, scene, bench.parts)
