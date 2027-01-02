"""A chat on a paid model never learns of what is kept on this Mac."""

from pathlib import Path

import pytest

from lamplighter.app.service import ServiceStores
from lamplighter.ports import owner_records as records
from tests.link.test_connectors import made_bench
from tests.own_pages.kit import Script, Talk, change, look, play, save_history
from tests.run_history import History
from tests.settings_text import with_local

SECRET = "marzipan"
CHAT = "sess-kept"


async def save_kept(stores: ServiceStores) -> None:
    """Save a chat that a model on this Mac answered."""
    history = History(CHAT).start(f"My {SECRET} is in the tin.", kept_here=True)
    history.chose()
    history.answered("Noted.")
    await save_history(stores, history)


async def _left_out(you: Talk, chat: str) -> list[tuple[str, str]]:
    # You are shown what the model was not told.
    found = [each.left_out or () for each in await you.steps(chat)]
    return [(each.kind, each.id) for step in found for each in step]


def test_a_deleted_chat_kept_here_is_as_one_never_there(short_tmp: Path) -> None:
    script = Script([])

    async def scene(you: Talk) -> None:
        now = await you.read("session.get", records.SessionGetReturns, session=CHAT)
        expect = now.session.newest_pos
        await you.act("session.delete", session=CHAT, expect=expect)
        nowhere = "sess-nowhere"
        script.moves[:] = [
            look("deleted"),
            change("bring_back", f"chat/{CHAT}"),
            change("bring_back", f"chat/{nowhere}"),
        ]
        chat = await you.start("What did I delete?")
        seen, kept, never = await you.results(chat)
        assert seen == "Nothing is in Deleted."
        assert kept.replace(CHAT, nowhere) == never
        assert await _left_out(you, chat) == [("chat", CHAT)]

    play(short_tmp, script, scene, before=save_kept)


@pytest.mark.parametrize("do", ["rename_chat", "move_chat", "delete_chat"])
def test_a_chat_kept_here_is_not_changed_by_a_paid_one(
    short_tmp: Path, do: str
) -> None:
    nowhere = "sess-nowhere"
    moves = [change(do, chat, "Cake") for chat in (CHAT, nowhere)]

    async def scene(you: Talk) -> None:
        kept, never = await you.results(await you.start("Call the other chat Cake."))
        assert kept.replace(CHAT, nowhere) == never
        assert SECRET not in kept
        found = await you.read("session.get", records.SessionGetReturns, session=CHAT)
        assert found.session.name is None

    play(short_tmp, moves, scene, before=save_kept)


def test_an_account_kept_here_is_not_shown_nor_changed(
    short_tmp: Path, tmp_path: Path
) -> None:
    bench = made_bench(tmp_path)
    bench.approve()
    script = Script([])

    async def scene(you: Talk) -> None:
        await you.act("connector.change", server="notes", use="private")
        script.moves[:] = [
            look("connections"),
            change("allow_less", "notes", "never"),
            change("allow_less", "notes__list_notes", "never"),
        ]
        told = await you.results(await you.start("What may you use?"))
        assert told[0].startswith("No account is connected.")
        assert all(each.startswith("No account and no tool has") for each in told[1:])

    play(short_tmp, script, scene, bench.parts)


def test_a_question_in_a_chat_kept_here_is_not_told_to_a_paid_one(
    short_tmp: Path,
) -> None:
    asked = change("set", "run_commands", "allow")

    async def scene(you: Talk) -> None:
        kept = await you.start("Stop asking me before you run commands.", model="local")
        assert await you.question(kept)
        chat = await you.start("Stop asking me before you run commands.")
        # It asks for itself, as if no other chat had.
        assert await you.question(chat)
        assert await _left_out(you, chat) == []

    play(short_tmp, Script([asked, asked]), scene, settings=with_local())
