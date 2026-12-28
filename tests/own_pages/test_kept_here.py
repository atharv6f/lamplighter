"""A chat on a paid model never learns of what is kept on this Mac."""

from pathlib import Path

from lamplighter.app.service import ServiceStores
from lamplighter.ports import USER_MESSAGE, Failure, NewEvent
from lamplighter.ports import owner_records as records
from tests.link.test_connectors import made_bench
from tests.own_pages.kit import Script, Talk, change, look, play
from tests.run_history import History

SECRET = "marzipan"
CHAT = "sess-kept"


async def save_kept(stores: ServiceStores) -> None:
    """Save a chat that a model on this Mac answered."""
    history = History(CHAT).start(f"My {SECRET} is in the tin.", private=True)
    history.chose()
    history.answered("Noted.")
    events = tuple(
        NewEvent(
            each.type,
            each.v,
            each.payload,
            each.at,
            each.run_id,
            each.step,
            event_id=each.event_id if each.type == USER_MESSAGE else None,
        )
        for each in history.events
    )
    saved = await stores.stores.log.append(CHAT, events, 0)
    assert not isinstance(saved, Failure), saved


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


def test_a_chat_kept_here_is_not_changed_by_a_paid_one(short_tmp: Path) -> None:
    nowhere = "sess-nowhere"
    moves = [
        change(do, chat, "Cake")
        for do in ("rename_chat", "move_chat", "delete_chat")
        for chat in (CHAT, nowhere)
    ]

    async def scene(you: Talk) -> None:
        told = await you.results(await you.start("Call the other chat Cake."))
        for kept, never in zip(told[::2], told[1::2], strict=True):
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
