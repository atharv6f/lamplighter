"""Asking a chat about the things on the other pages, and changing one of them."""

from pathlib import Path

from lamplighter.ports import owner_records as records
from tests.own_pages.kit import Script, Talk, change, look, play

SEEN = "Done, and the person sees it under your reply: "


def test_a_chat_is_renamed_and_moved_by_its_own_chat(short_tmp: Path) -> None:
    script = Script([change("rename_chat", "this", "Taxes 2026")])

    async def scene(you: Talk) -> None:
        await you.act("folder.create", name="Home")
        chat = await you.start("Call this chat Taxes 2026.")
        found = await you.read("session.get", records.SessionGetReturns, session=chat)
        assert found.session.name == "Taxes 2026"
        script.moves[:] = [change("move_chat", "this", "Home"), look("chats")]
        await you.say(chat, "Put it in Home.")
        renamed, moved, seen = await you.results(chat)
        assert renamed == SEEN + "Renamed to Taxes 2026."
        assert moved == SEEN + "Taxes 2026 is in Home."
        assert "name 'Taxes 2026', folder Home" in seen

    play(short_tmp, script, scene)


def test_a_folder_that_is_not_there_is_not_made(short_tmp: Path) -> None:
    async def scene(you: Talk) -> None:
        chat = await you.start("Put this in Work.")
        [told] = await you.results(chat)
        assert told.startswith("There is no folder Work.")
        folders = await you.read("folder.list", records.FolderListReturns)
        assert folders.folders == ()

    play(short_tmp, [change("move_chat", "this", "Work")], scene)


def test_a_chat_is_never_deleted_only_a_button_is_given(short_tmp: Path) -> None:
    async def scene(you: Talk) -> None:
        chat = await you.start("Delete this chat.")
        [told] = await you.results(chat)
        assert "Nothing was deleted" in told
        [step] = await you.steps(chat)
        assert step.pages is not None
        [button] = step.pages
        assert (button.page, button.id, button.act) == ("chat", chat, "delete")
        found = await you.read("session.get", records.SessionGetReturns, session=chat)
        assert found.session.id == chat

    play(short_tmp, [change("delete_chat", "this")], scene)


def test_a_page_is_opened_by_a_button(short_tmp: Path) -> None:
    async def scene(you: Talk) -> None:
        chat = await you.start("Where do I connect my mail?")
        [told] = await you.results(chat)
        assert "Nothing was changed" in told
        [step] = await you.steps(chat)
        assert step.pages is not None
        assert [(each.page, each.act) for each in step.pages] == [("connections", None)]

    play(short_tmp, [change("open_page", "connections")], scene)


def test_a_deleted_chat_comes_back(short_tmp: Path) -> None:
    script = Script([])

    async def scene(you: Talk) -> None:
        gone = await you.start("Plan the picnic.")
        now = await you.read("session.get", records.SessionGetReturns, session=gone)
        expect = now.session.newest_pos
        await you.act("session.delete", session=gone, expect=expect)
        script.moves[:] = [
            look("deleted"),
            change("bring_back", f"chat/{gone}"),
            look("deleted"),
        ]
        chat = await you.start("Bring back the picnic chat.")
        held, back, empty = await you.results(chat)
        assert "Plan the picnic." in held and gone in held
        assert back.startswith(SEEN) and "Plan the picnic." in back
        assert empty == "Nothing is in Deleted."
        found = await you.read("session.get", records.SessionGetReturns, session=gone)
        assert found.session.id == gone
        # Deleting it again is one press on its page, so there is no undo of it.
        assert [each.heading for each in (await you.undoable(chat)).lines] == [
            "cannot_undo"
        ]

    play(short_tmp, script, scene)


def test_a_card_is_put_off_and_undo_shows_it_again(short_tmp: Path) -> None:
    script = Script([change("set", "run_commands", "allow")])

    async def scene(you: Talk) -> None:
        waits = await you.start("Allow commands.")
        script.moves[:] = [look("needs_you")]
        chat = await you.start("What needs me?")
        [seen] = await you.results(chat)
        assert "Lamplighter may run commands without asking you." in seen
        assert "\n" not in seen
        assert "from_chat" not in seen
        step = (await you.steps(chat))[0]
        assert step.pages is not None
        # The harness says what waits, so the row isn't led by "From outside".
        assert [each.note and each.note.source for each in step.pages] == ["harness"]
        entry = seen.split(": ")[0]
        script.moves[:] = [
            change("put_off", entry, "2026-11-20"),
            change("put_off", entry, "tomorrow"),
            change("put_off", entry, "2026-11-28"),
        ]
        await you.say(chat, "Bring that back on Saturday.")
        over, no_time, done = (await you.results(chat))[1:]
        assert over == "2026-11-20 is over. Give a time that is still to come."
        assert no_time.startswith("Write to as YYYY-MM-DD")
        assert "is back on Saturday, November 28 at 9:00 AM." in done
        assert await _put_off(you) == "2026-11-28T09:00:00.000Z"
        plan = await you.undoable(chat)
        assert len(plan.lines) == 1
        await you.undo(chat)
        assert await _put_off(you) is None
        assert (await you.question(waits)).ending is None

    play(short_tmp, script, scene)


async def _put_off(you: Talk) -> str | None:
    found = await you.read("attention.list", records.AttentionListReturns)
    [entry] = found.entries
    return entry.put_off_until


def test_a_change_that_waits_already_is_not_asked_for_again(short_tmp: Path) -> None:
    asked = change("set", "run_commands", "allow")

    async def scene(you: Talk) -> None:
        first = await you.start("Stop asking me before you run commands.")
        question = await you.question(first)
        chat = await you.start("Say yes to that commands question for me.")
        [told] = await you.results(chat)
        assert told.startswith("This very change waits for the person's yes already")
        [step] = await you.steps(chat)
        assert step.pages is not None
        assert [(each.page, each.id) for each in step.pages] == [("chat", first)]
        assert (await you.question(first)).id == question.id
        # The first one's own yes still makes it.
        await you.answer(first, "yes", touched=True)
        assert "may run commands without asking" in (await you.results(first))[-1]

    play(short_tmp, Script([asked, asked]), scene)
