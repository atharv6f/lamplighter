"""Asking a chat about Settings, and having it change one."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.app.own_pages.settings_page import SETTINGS
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.own_pages.kit import Move, Script, Talk, change, look, play
from tests.settings_text import with_local

SEEN = "Done, and the person sees it under your reply: "


def told(folder: Path, moves: Sequence[Move]) -> list[str]:
    """Give what the model was told by each of its moves, in one chat."""

    async def scene(you: Talk) -> list[str]:
        return await you.results(await you.start("Please change my settings."))

    return play(folder, moves, scene)


def test_a_look_gives_every_setting_with_what_it_is_and_may_be(short_tmp: Path) -> None:
    [text] = told(short_tmp, [look("settings")])
    lines = text.splitlines()
    assert [line.split(":")[0] for line in lines[: len(SETTINGS)]] == list(SETTINGS)
    assert (
        "run_commands: ask. Running commands. Can be allow, ask, never." in lines
        and "work_offline: off. Keeps all work on this Mac: no web, no paid model,"
        " no accounts. Can be on, off."
        in lines
    )
    assert "- frontier: paid, with no key yet" in lines
    # The setting goes by the name its page gives it.
    assert "Require authentication" in text and "Touch ID" not in text


@pytest.mark.parametrize(
    ("name", "to", "line"),
    [
        ("time_zone", "Europe/Lisbon", "Your time zone is Europe/Lisbon."),
        (
            "notify_job_news",
            "off",
            "You get no notification when a job has news.",
        ),
        ("new_chats_answers", "short", "Answers in new chats are Short."),
        ("new_chats_thinking", "deep", "Thinking in new chats is Deep."),
        ("new_chats_mode", "read only", "New chats only read."),
        (
            "work_while_plugged_in",
            "on",
            "Your Mac won't sleep while it is plugged in.",
        ),
        ("run_commands", "never", "Lamplighter may never run commands."),
        ("day_runs_limit", "40", "At most 40 answers and job runs start in a day."),
        (
            "answer_time_limit",
            "20 minutes",
            "One answer or job run stops after 20 minutes.",
        ),
        ("day_spend_limit", "$5.00", "Work may cost up to $5.00 in a day."),
    ],
)
def test_a_change_that_gives_no_more_power_is_done_at_once_and_shown(
    short_tmp: Path, name: str, to: str, line: str
) -> None:
    done, after = told(short_tmp, [change("set", name, to), look("settings")])
    assert done == SEEN + line
    assert f"\n{name}: {to}" in f"\n{after}"


def test_what_a_run_changed_names_it_by_what_is_so_now(short_tmp: Path) -> None:
    async def scene(you: Talk) -> records.RunChangesReturns:
        chat = await you.start("Raise the daily limit to $5.")
        run = (await you.steps(chat))[0].run
        return await you.read("run.changes", records.RunChangesReturns, run=run)

    found = play(short_tmp, [change("set", "day_spend_limit", "$5")], scene)
    [row] = found.changes
    assert row.own_change is not None
    assert row.own_change.line.text == "Work may cost up to $5.00 in a day."


@pytest.mark.parametrize(
    ("name", "to", "why"),
    [
        ("time_zone", "Nowhere", "That is not a time zone name"),
        ("brightness", "20", "There is no setting brightness. These are there: "),
        ("new_chats_answers", "huge", "new_chats_answers can't be huge. It can be: "),
        ("run_commands", None, "run_commands can't be"),
        ("day_spend_limit", "lots", "day_spend_limit can't be lots."),
        ("answer_time_limit", "-3", "answer_time_limit can't be -3."),
    ],
)
def test_a_value_that_can_not_be_changes_nothing_and_says_what_can(
    short_tmp: Path, name: str, to: str | None, why: str
) -> None:
    before, refused, after = told(
        short_tmp, [look("settings"), change("set", name, to), look("settings")]
    )
    assert refused.startswith(why)
    assert after == before


def test_a_setting_that_is_so_already_is_not_set_again(short_tmp: Path) -> None:
    moves = [change("set", "notify_job_news", "on")]

    async def scene(you: Talk) -> tuple[list[str], int]:
        chat = await you.start("Tell me when a job has news.")
        return await you.results(chat), len((await you.undoable(chat)).lines)

    [text], undoable = play(short_tmp, moves, scene)
    assert "already" in text
    assert undoable == 0


def test_more_power_waits_for_a_touch_and_a_press_is_not_enough(
    short_tmp: Path,
) -> None:
    moves = [change("set", "run_commands", "allow"), look("settings")]

    async def scene(you: Talk) -> tuple[records.Question, object, list[str]]:
        chat = await you.start("Stop asking me before you run commands.")
        asked = await you.question(chat)
        pressed = await you.answer(chat, "yes")
        still = await you.question(chat)
        assert still.id == asked.id
        await you.answer(chat, "yes", touched=True)
        return asked, pressed, await you.results(chat)

    asked, pressed, (done, after) = play(short_tmp, moves, scene)
    assert asked.own_change is not None
    line = "Lamplighter may run commands without asking you."
    assert asked.own_change.line.text == line
    assert asked.own_change.page == "permissions"
    assert getattr(pressed, "reason", None) == "proof_needed"
    assert line in done
    assert "\nrun_commands: allow." in after


def test_more_power_takes_a_press_once_you_want_no_touches(short_tmp: Path) -> None:
    moves = [change("set", "run_commands", "allow"), look("settings")]

    async def scene(you: Talk) -> tuple[records.Question, object, list[str]]:
        now = await you.read("settings.get", records.SettingsGetReturns)
        await you.touch("settings.set", authentication="never", rev=now.rev)
        chat = await you.start("Stop asking me before you run commands.")
        asked = await you.question(chat)
        return asked, await you.answer(chat, "yes"), await you.results(chat)

    asked, pressed, (_, after) = play(short_tmp, moves, scene)
    assert asked.own_change is not None
    assert not isinstance(pressed, Refusal)
    assert "\nrun_commands: allow." in after


def test_a_no_changes_nothing(short_tmp: Path) -> None:
    moves = [change("set", "run_commands", "allow"), look("settings")]

    async def scene(you: Talk) -> list[str]:
        chat = await you.start("Stop asking me before you run commands.")
        await you.answer(chat, "no")
        return await you.results(chat)

    assert "\nrun_commands: ask." in play(short_tmp, moves, scene)[-1]


def test_a_backup_is_set_and_taken_away(short_tmp: Path) -> None:
    moves = [
        change("set", "backup_model", "local"),
        look("settings"),
        change("set", "backup_model", "none"),
        change("set", "backup_model", "Nobody"),
    ]

    async def scene(you: Talk) -> list[str]:
        return await you.results(await you.start("Use the local one as a backup."))

    here, seen, none, nobody = play(short_tmp, moves, scene, settings=with_local())
    line = "When the main model can't finish, work goes to local, on this Mac."
    assert here == SEEN + line
    assert "\nbackup_model: local." in seen
    assert "- local: on this Mac" in seen
    assert none == SEEN + "No model takes over when the main one can't finish."
    assert nobody.startswith("backup_model can't be Nobody. It can be: frontier, local")


def test_the_main_model_and_this_chat_s_are_two_settings(short_tmp: Path) -> None:
    moves = [
        change("set", "main_model", "local"),
        change("set", "this_chat_model", "frontier"),
        look("settings"),
        change("set", "this_chat_model", "the main model"),
    ]

    async def scene(you: Talk) -> list[str]:
        return await you.results(await you.start("Use the local one from now on."))

    main, no_key, seen, same = play(short_tmp, moves, scene, settings=with_local())
    assert main == SEEN + "New chats use local, on this Mac."
    assert no_key == "There is no API key for that model. Add one first."
    assert "\nmain_model: local." in seen
    assert "this_chat_model: the main model." in seen
    assert same.startswith("It is so already, so nothing was changed: From your")


def test_changes_that_are_not_in_use_yet_are_never_put_in_use_with_it(
    short_tmp: Path,
) -> None:
    script = Script([])

    async def scene(you: Talk) -> list[str]:
        settings = you.made.folder / "made-up-version" / "settings" / "settings.toml"
        text = settings.read_text()
        settings.write_text(text.replace("max_output = 2_000", "max_output = 1_900"))
        script.moves[:] = [
            change("set", "main_model", "local"),
            change("set", "run_commands", "never"),
            look("settings"),
        ]
        return await you.results(await you.start("Local model, and no commands."))

    model, commands, seen = play(short_tmp, script, scene, settings=with_local())
    assert "other changes that are not in use yet" in model and "models" in model
    assert "other changes that are not in use yet" in commands
    assert "\nmain_model: frontier." in seen and "\nrun_commands: ask." in seen
