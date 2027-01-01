"""Undoing what a chat changed on Lamplighter's own pages."""

from pathlib import Path

from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.own_pages.kit import Script, Talk, change, look, play

# A zone you never set: the times go by the Mac's, and a job needs one.
NOT_SET = "time_zone: Etc/UTC, which is this Mac's. None is set, and jobs need one."


def test_undo_puts_back_all_a_chat_changed_on_a_press(short_tmp: Path) -> None:
    script = Script(
        [
            look("settings"),
            change("set", "new_chats_answers", "short"),
            change("set", "day_spend_limit", "5"),
            change("set", "time_zone", "Europe/Lisbon"),
        ]
    )

    async def scene(you: Talk) -> None:
        chat = await you.start("Short answers, five dollars a day, and I'm in Lisbon.")
        plan = await you.undoable(chat)
        # Newest first. A zone you never set has no value to go back to.
        assert [each.heading for each in plan.lines] == [
            "cannot_undo",
            "will_undo",
            "will_undo",
        ]
        shown = [each.own_change for each in plan.lines]
        assert [each and each.line.text for each in shown] == [
            "Your time zone is Europe/Lisbon.",
            "Work may cost up to $5.00 in a day.",
            "Answers in new chats are Short.",
        ]
        done = await you.undo(chat)
        assert not isinstance(done, Refusal), done
        assert len(_list(done["undone"])) == 2
        script.moves[:] = [look("settings")]
        await you.say(chat, "What is set now?")
        before, *_, after = await you.results(chat)
        assert after == before.replace(NOT_SET, "time_zone: Europe/Lisbon.")

    play(short_tmp, script, scene)


def test_undo_leaves_what_you_changed_again_since(short_tmp: Path) -> None:
    script = Script([change("set", "new_chats_answers", "short")])

    async def scene(you: Talk) -> None:
        chat = await you.start("Short answers.")
        now = await you.client.read("settings.get", {})
        assert not isinstance(now, Refusal)
        await you.act("settings.set", default_answers="explain", rev=now["rev"])
        done = await you.undo(chat)
        assert not isinstance(done, Refusal), done
        assert done["undone"] == []
        [left] = _list(done["left"])
        assert "It was changed again since, so it was left as it is." in str(left)
        script.moves[:] = [look("settings")]
        await you.say(chat, "What is set now?")
        assert "\nnew_chats_answers: explain." in (await you.results(chat))[-1]

    play(short_tmp, script, scene)


def test_undo_that_gives_more_power_takes_a_touch(short_tmp: Path) -> None:
    script = Script(
        [change("set", "run_commands", "never"), change("set", "run_commands", "allow")]
    )

    async def scene(you: Talk) -> None:
        chat = await you.start("Never run commands.")
        await you.answer(chat, "no")
        plan = await you.undoable(chat)
        pressed = await you.undo(chat)
        assert isinstance(pressed, Refusal) and pressed.challenge is not None
        assert (pressed.challenge.level, pressed.challenge.why) == (
            "strong",
            "adds_power",
        )
        assert [each.text for each in pressed.challenge.statement] == [
            "Lamplighter asks you before it may run commands."
        ]
        script.moves[:] = [look("settings")]
        await you.say(chat, "Is it still never?")
        assert "\nrun_commands: never." in (await you.results(chat))[-1]
        # The chat went on, so the plan is read again.
        plan = await you.undoable(chat)
        await you.touch("undo.apply", session=chat, plan_hash=plan.plan_hash)
        script.moves[:] = [look("settings")]
        await you.say(chat, "And now?")
        assert "\nrun_commands: ask." in (await you.results(chat))[-1]

    play(short_tmp, script, scene)


def _list(found: JsonValue) -> list[JsonValue]:
    assert isinstance(found, list)
    return found
