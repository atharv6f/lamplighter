"""Comments on artifacts are worked on side by side, each once, and none is lost."""

import asyncio
import dataclasses
from itertools import pairwise
from pathlib import Path

import pytest

from lamplighter.core import comment_texts as words
from lamplighter.core.event_types import PRIVACY_CHANGED, READ_VERSION
from lamplighter.ports import (
    LAST,
    RUN_END,
    RUN_STARTED,
    AddPart,
    ArtifactAt,
    ByRun,
    Failure,
    Inbound,
    JsonObject,
    NewCommentLine,
    NewEvent,
    TakeOutPart,
    WritePart,
    comment_session_id,
    side_log_id,
)
from tests.artifact_kit import ARTIFACT, YOU, change, ids, part_id, text
from tests.comment_kit import CHAT, Desk, Does, desk, part_shown
from tests.ladder_kit import on_this_mac
from tests.model_samples import REASONING
from tests.run_history import SPEC

ONE, TWO, THREE = ids(1, 2, 3)
PARTS = (text(1, "Bring bread."), text(2, "Bring cheese."), text(3, "Meet at noon."))


def louder(message: str) -> str:
    return part_shown(message).replace(".", "!")


def longer(message: str) -> str:
    return f"{part_shown(message)} And jam."


DOES = {
    "Louder": Does("It's louder now.", louder),
    "Add jam": Does("I added jam.", longer),
    "Which bread?": Does("Any bread will do."),
    "Add the place": Does("Which place is it?"),
    "Louder please": Does("It's louder now.", louder, "I made it louder."),
    "Split it": Does("It's two now.", lambda message: "Bring bread.\n\nAnd butter."),
    "Start over": Does("All new.", lambda message: "Bring nothing."),
}


def made(tmp_path: Path, seconds: float = 1.0) -> Desk:
    return desk(tmp_path, PARTS, DOES, seconds)


def test_a_change_its_answer_and_done_are_saved_together(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        assert await kit.texts() == ["Bring bread!", "Bring cheese.", "Meet at noon."]
        last = (await kit.comment(comment_id)).lines[-1]
        assert (last.state, last.text, last.landed_in) == (
            "done",
            "It's louder now.",
            2,
        )
        assert isinstance(last.by, ByRun)
        assert last.by.session_id == comment_session_id(comment_id)
        versions = await kit.world.library.versions(ARTIFACT)
        assert not isinstance(versions, Failure)
        assert {v.line for v in versions} == {"", "Bring bread!"}
        assert kit.changed == 1

    asyncio.run(scenario())


def test_a_question_gets_an_answer_and_changes_nothing(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        asked = await kit.add(1, "Which bread?", ONE)
        open_ = await kit.add(2, "Add the place", THREE)
        await kit.until_answered()
        first, second = await kit.comment(asked), await kit.comment(open_)
        assert (first.lines[-1].state, first.lines[-1].landed_in) == ("done", None)
        assert second.lines[-1].state == "asks"
        assert await kit.texts() == ["Bring bread.", "Bring cheese.", "Meet at noon."]

    asyncio.run(scenario())


def test_a_change_only_told_of_is_asked_for_once_and_then_made(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        told = await kit.add(1, "Louder please", ONE)
        await kit.until_answered()
        last = (await kit.comment(told)).lines[-1]
        assert (last.text, last.landed_in) == ("It's louder now.", 2)
        assert (await kit.texts())[0] == "Bring bread!"
        assert len(kit.model.requests) == 3
        assert words.NOTHING_CHANGED_YET in str(kit.model.requests[1].messages)

        # An answer goes back once too, and never twice. So does a question of the
        # helper's own, since it may follow "I made it louder."
        kit.model.requests.clear()
        await kit.add(2, "Which bread?", TWO)
        await kit.until_answered()
        assert len(kit.model.requests) == 2
        await kit.add(3, "Add the place", THREE)
        await kit.until_answered()
        assert len(kit.model.requests) == 4
        assert (await kit.comment(f"c-{3:012x}")).lines[-1].state == "asks"

    asyncio.run(scenario())


def test_an_answer_near_a_limit_is_not_risked(tmp_path: Path) -> None:
    # One reply takes 40,800 tokens, and making a change would take two more.
    spec = dataclasses.replace(SPEC, max_tokens=50_000)
    kit = desk(tmp_path, PARTS, DOES, spec=spec)

    async def scenario() -> None:
        asked = await kit.add(1, "Which bread?", ONE)
        await kit.until_answered()
        assert (await kit.comment(asked)).lines[-1].text == "Any bread will do."
        assert len(kit.model.requests) == 1

    asyncio.run(scenario())


def test_nothing_of_a_helper_goes_to_the_outbox_or_gets_a_footer(
    tmp_path: Path,
) -> None:
    kit = desk(tmp_path, PARTS, {"Louder": Does("I've changed it.", louder)})

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        assert await kit.loop.due() == ()
        assert (await kit.comment(comment_id)).lines[-1].text == "I've changed it."
        # Its reply was not sent back to it for claiming a change.
        assert len(kit.model.requests) == 2

    asyncio.run(scenario())


def test_comments_on_different_parts_are_worked_on_at_once(tmp_path: Path) -> None:
    kit = made(tmp_path, seconds=10)

    async def scenario() -> None:
        await kit.add(1, "Louder", ONE)
        await kit.add(2, "Louder", TWO)
        await kit.add(3, "Louder", THREE)
        began = kit.loop.clock.monotonic()
        await kit.until_answered()
        assert await kit.texts() == ["Bring bread!", "Bring cheese!", "Meet at noon!"]
        # Two replies each. One after the other would take three times as long.
        assert kit.loop.clock.monotonic() - began < 30

    asyncio.run(scenario())


def test_the_second_comment_on_a_part_sees_what_the_first_did(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        await kit.add(1, "Louder", ONE)
        await kit.add(2, "Add jam", ONE)
        await kit.until_answered()
        assert (await kit.texts())[0] == "Bring bread! And jam."

    asyncio.run(scenario())


def test_one_on_everything_waits_for_those_before_it_and_holds_those_after(
    tmp_path: Path,
) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        first = await kit.add(1, "Louder", ONE)
        everything = await kit.add(2, "Start over", None)
        after = await kit.add(3, "Louder", ONE)
        await kit.until_answered()
        landed = [
            (await kit.comment(each)).lines[-1].landed_in
            for each in (first, everything, after)
        ]
        assert landed == [2, 3, 4]
        assert await kit.texts() == ["Bring nothing!"]

    asyncio.run(scenario())


def test_what_you_type_meanwhile_stays_and_the_comment_runs_on_it(
    tmp_path: Path,
) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)

        async def asked() -> bool:
            return len(kit.model.requests) == 1

        await kit.until(asked)
        typed = WritePart(ONE, 1, {"md": "Bring rolls."}, "Bring rolls.")
        assert not isinstance(await kit.world.store.save(change(typed)), Failure)
        await kit.until_answered()
        assert (await kit.texts())[0] == "Bring rolls!"
        assert (await kit.comment(comment_id)).lines[-1].landed_in == 3
        sent = [e for e in await kit.helper(comment_id) if e.type == RUN_STARTED]
        assert len(sent) == 2

    asyncio.run(scenario())


def test_a_part_that_keeps_changing_is_given_up_after_three_tries(
    tmp_path: Path,
) -> None:
    kit = made(tmp_path)
    typed = 0

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)

        async def typing() -> bool:
            # You type each time the helper asks its model.
            nonlocal typed
            while typed < len(kit.model.requests):
                typed += 1
                at = await kit.world.library.head(ARTIFACT)
                assert at is not None and not isinstance(at, Failure)
                new = f"Bring {typed} rolls."
                edit = WritePart(ONE, at.version, {"md": new}, new)
                await kit.world.store.save(change(edit, change_id=f"typed-{typed}"))
            return await kit.waiting() == 0

        await kit.until(typing)
        last = (await kit.comment(comment_id)).lines[-1]
        assert (last.state, last.text) == ("asks", words.KEPT_CHANGING)
        assert (await kit.texts())[0] == f"Bring {typed} rolls."

    asyncio.run(scenario())


def test_a_reply_goes_to_the_same_helper_and_reaches_what_it_added(
    tmp_path: Path,
) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Split it", ONE)
        await kit.until_answered()
        assert (await kit.texts())[:2] == ["Bring bread.", "And butter."]
        reply = NewCommentLine(comment_id, 2, "waiting", "Louder")
        assert await kit.world.comments.add_line(reply, YOU, "you", False) is None
        await kit.until_answered()
        assert (await kit.texts())[:2] == ["Bring bread!", "And butter!"]
        started = [e for e in await kit.helper(comment_id) if e.type == RUN_STARTED]
        assert len(started) == 2
        assert "Their reply to you:" in str(kit.model.requests[-1].messages)

    asyncio.run(scenario())


def test_a_comment_on_a_part_that_is_gone_asks_no_model(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.world.store.save(change(TakeOutPart(ONE, 1)))
        await kit.until_answered()
        assert (await kit.comment(comment_id)).lines[-1].text == words.PART_GONE
        assert kit.model.requests == []

    asyncio.run(scenario())


def test_one_on_all_of_an_empty_document_is_not_called_a_part(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        for part in (ONE, TWO, THREE):
            await kit.world.store.save(
                change(TakeOutPart(part, 1), change_id=f"take-{part}")
            )
        comment_id = await kit.add(1, "Louder", None)
        await kit.until_answered()
        last = (await kit.comment(comment_id)).lines[-1]
        assert (last.state, last.text) == ("done", words.NOTHING_THERE)

    asyncio.run(scenario())


def test_one_on_a_kind_nothing_can_work_on_is_told_so(tmp_path: Path) -> None:
    kit = made(tmp_path)
    kit.world.connection.execute("UPDATE artifacts SET type = 'page'")
    kit.world.connection.commit()

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        last = (await kit.comment(comment_id)).lines[-1]
        assert (last.state, last.text) == ("asks", words.CANNOT_CHANGE)
        assert kit.model.requests == []

    asyncio.run(scenario())


def test_one_look_asks_once_for_all_the_comments_of_a_chat(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def asked() -> bool:
        return bool(kit.model.requests)

    async def scenario() -> None:
        for number in range(1, 6):
            await kit.add(number, "Louder", ONE)
        await kit.until(asked)
        # Once for the look. The other three are of the one that began: before
        # its message, before its turn, and for the turn itself.
        assert len(kit.kept_spec) == 4

    asyncio.run(scenario())


def test_everything_of_a_long_document_is_not_replaced(tmp_path: Path) -> None:
    long = [text(n, f"{n} " + "word " * 1_500) for n in range(1, 6)]
    kit = desk(tmp_path, long, DOES)

    async def scenario() -> None:
        whole = await kit.add(1, "Start over", None)
        await kit.until_answered()
        last = (await kit.comment(whole)).lines[-1]
        assert (last.state, last.text) == ("asks", words.TOO_LONG)
        assert kit.model.requests == []
        # One on a part is worked on, with as much around it as fits.
        await kit.add(2, "Louder", THREE)
        await kit.until_answered()
        shown = str(kit.model.requests[0].messages)
        assert "which is longer" in shown
        assert "3 word" in shown and "2 word" in shown and "5 word" not in shown

    asyncio.run(scenario())


def test_a_helper_on_a_model_here_keeps_what_it_changed_here(tmp_path: Path) -> None:
    kit = made(tmp_path)
    kit.spec = on_this_mac(SPEC, kept_here=False)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        (began,) = [e for e in await kit.helper(comment_id) if e.type == RUN_STARTED]
        assert began.payload["kept_here"] is True
        head = await kit.world.library.head(ARTIFACT)
        assert head is not None and not isinstance(head, Failure)
        assert head.kept_here

    asyncio.run(scenario())


def test_a_helper_goes_on_here_once_you_choose_a_main_model_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit = made(tmp_path)
    kit.spec = on_this_mac(SPEC, kept_here=False)
    accept = kit.loop.inbox.accept

    async def accept_then_choose(message: Inbound) -> object:
        accepted = await accept(message)
        kit.spec = SPEC
        return accepted

    monkeypatch.setattr(kit.loop.inbox, "accept", accept_then_choose)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        # Its message waits for a run that is kept, and gets one.
        await kit.until_answered()
        (began,) = [e for e in await kit.helper(comment_id) if e.type == RUN_STARTED]
        assert began.payload["kept_here"] is True

    asyncio.run(scenario())


def test_a_chat_or_artifact_kept_here_keeps_its_helpers_here(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        payload = {"session": CHAT, "to": True, "client": "mac"}
        at = "2026-11-26T07:35:12.345Z"
        turned = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], payload, at)
        assert await kit.loop.log.append(side_log_id(CHAT), (turned,), 0) == 1
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        assert set(kit.kept_spec) == {True}
        (began,) = [e for e in await kit.helper(comment_id) if e.type == RUN_STARTED]
        assert began.payload["kept_here"] is True
        head = await kit.world.library.head(ARTIFACT)
        assert head is not None and not isinstance(head, Failure)
        assert head.kept_here

        # In another chat, the artifact alone keeps its helpers here now.
        kit.kept_spec.clear()
        await kit.add(2, "Louder", TWO, chat=None)
        await kit.until_answered()
        assert set(kit.kept_spec) == {True}

    asyncio.run(scenario())


def test_no_model_in_use_is_told_under_the_comment(tmp_path: Path) -> None:
    kit = made(tmp_path)
    kit.refused = Failure("needs_user", "none", "There is no config in use.", "config")

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        last = (await kit.comment(comment_id)).lines[-1]
        assert (last.state, last.text) == ("asks", words.NO_MODEL)

    asyncio.run(scenario())


def test_two_at_once_on_this_mac_and_none_while_a_chat_has_the_model(
    tmp_path: Path,
) -> None:
    kit = made(tmp_path, seconds=10)
    kit.spec = on_this_mac(SPEC, kept_here=False)

    async def scenario() -> None:
        for number, part in enumerate((ONE, TWO, THREE), start=1):
            await kit.add(number, "Louder", part)

        most = 0

        async def chat_comes() -> bool:
            nonlocal most
            most = max(most, len(kit.model.requests) - kit.model.closed)
            if len(kit.model.requests) == 2 and not kit.way.is_taken():
                kit.way.take()
            return kit.way.is_taken() and kit.model.closed == 2

        await kit.until(chat_comes)
        assert most == 2

        async def a_while() -> bool:
            return kit.loop.clock.monotonic() > 120

        # Nothing asks the model while the chat has it.
        await kit.until(a_while)
        assert len(kit.model.requests) == 2
        kit.way.give_back()
        await kit.until_answered()
        assert await kit.texts() == ["Bring bread!", "Bring cheese!", "Meet at noon!"]

    asyncio.run(scenario())


def test_nothing_starts_while_you_have_work_paused(tmp_path: Path) -> None:
    kit = made(tmp_path)
    kit.paused = True

    async def scenario() -> None:
        await kit.add(1, "Louder", ONE)

        async def a_while() -> bool:
            return kit.loop.clock.monotonic() > 60

        await kit.until(a_while)
        assert kit.model.requests == []
        kit.paused = False
        await kit.until_answered()

    asyncio.run(scenario())


def test_an_app_changed_while_a_helper_worked_starts_it_over(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", ONE)

        async def asked() -> bool:
            return len(kit.model.requests) == 1

        await kit.until(asked)
        kit.spec = dataclasses.replace(SPEC, config_id="another")
        await kit.until_answered()
        ends = [
            e.payload["reason"]
            for e in await kit.helper(comment_id)
            if e.type == RUN_END
        ]
        assert ends == ["failed", "done"]
        assert (await kit.texts())[0] == "Bring bread!"

    asyncio.run(scenario())


def test_a_comment_let_go_stops_and_starts_again_once_it_is_taken_up(
    tmp_path: Path,
) -> None:
    kit = made(tmp_path)

    async def scenario() -> tuple[int, int]:
        comment_id = await kit.add(1, "Louder", ONE)
        other = await kit.add(2, "Louder", TWO)
        desk = kit.made()
        running = asyncio.ensure_future(desk.run())
        while comment_id not in desk.at_work():
            await asyncio.sleep(0)
        await desk.let_go(comment_id)
        held = len(await kit.helper(comment_id))
        while (await kit.comment(other)).lines[-1].state == "waiting":
            await asyncio.sleep(0)
        # The desk goes on with the rest, and leaves this one alone.
        assert len(await kit.helper(comment_id)) == held
        assert comment_id not in desk.at_work()
        desk.take_up(comment_id)
        while (await kit.comment(comment_id)).lines[-1].state == "waiting":
            await asyncio.sleep(0)
        running.cancel()
        await asyncio.wait([running])
        return held, len(await kit.helper(comment_id))

    held, after = asyncio.run(asyncio.wait_for(scenario(), 20))
    assert after > held


PLAN_TAB, FOOD_TAB = part_id(801), part_id(802)
_DOCUMENT: JsonObject = {"type": "document"}


def tabbed(tmp_path: Path) -> Desk:
    """Give a desk on two tabs: what to bring, and when to meet."""
    first, second, third = PARTS
    parts = (
        AddPart(FOOD_TAB, "tab", None, LAST, name="Food", settings=_DOCUMENT),
        dataclasses.replace(first, parent=FOOD_TAB),
        dataclasses.replace(second, parent=FOOD_TAB),
        AddPart(PLAN_TAB, "tab", None, LAST, name="Plan", settings=_DOCUMENT),
        dataclasses.replace(third, parent=PLAN_TAB),
    )
    return desk(tmp_path, parts, DOES)


async def under(kit: Desk, tab: str) -> list[str]:
    at = await kit.world.library.get(ARTIFACT)
    assert isinstance(at, ArtifactAt)
    return [str(part.body["md"]) for part in at.parts if part.parent == tab]


def test_a_comment_in_a_tab_changes_that_tab_alone(tmp_path: Path) -> None:
    kit = tabbed(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Split it", ONE)
        await kit.until_answered()
        # What it added is in the tab, and a reply reaches it there.
        food = ["Bring bread.", "And butter.", "Bring cheese."]
        assert await under(kit, FOOD_TAB) == food
        assert "Meet at noon." not in str(kit.model.requests[0].messages)
        reply = NewCommentLine(comment_id, 2, "waiting", "Louder")
        assert await kit.world.comments.add_line(reply, YOU, "you", False) is None
        await kit.until_answered()
        assert await under(kit, FOOD_TAB) == ["Bring bread!", "And butter!", food[2]]
        assert await under(kit, PLAN_TAB) == ["Meet at noon."]

    asyncio.run(scenario())


def test_a_comment_on_a_tab_is_on_all_of_it(tmp_path: Path) -> None:
    kit = tabbed(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Start over", FOOD_TAB)
        await kit.until_answered()
        asked = str(kit.model.requests[0].messages)
        assert words.ON_ALL in asked and "Bring cheese." in asked
        assert "Meet at noon." not in asked
        assert await under(kit, FOOD_TAB) == ["Bring nothing."]
        assert await under(kit, PLAN_TAB) == ["Meet at noon."]
        assert (await kit.comment(comment_id)).lines[-1].state == "done"

    asyncio.run(scenario())


def test_a_reply_still_finds_its_tab_when_the_commented_part_has_gone(
    tmp_path: Path,
) -> None:
    kit = tabbed(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Split it", THREE)
        await kit.until_answered()
        await kit.world.store.save(change(TakeOutPart(THREE, 2), change_id="take"))
        reply = NewCommentLine(comment_id, 2, "waiting", "Louder")
        assert await kit.world.comments.add_line(reply, YOU, "you", False) is None
        await kit.until_answered()
        assert await under(kit, PLAN_TAB) == ["And butter!"]
        assert (await under(kit, FOOD_TAB))[0] == "Bring bread."

    asyncio.run(scenario())


def test_a_comment_on_a_tab_that_is_gone_asks_no_model(tmp_path: Path) -> None:
    kit = tabbed(tmp_path)

    async def scenario() -> None:
        comment_id = await kit.add(1, "Louder", FOOD_TAB)
        await kit.world.store.save(change(TakeOutPart(FOOD_TAB, 1)))
        await kit.until_answered()
        assert (await kit.comment(comment_id)).lines[-1].text == words.PART_GONE
        assert kit.model.requests == []

    asyncio.run(scenario())


def test_the_work_on_a_comment_is_told_as_it_goes_and_when_it_is_over(
    tmp_path: Path,
) -> None:
    thought = dataclasses.replace(REASONING, text="It has to be louder, so an !.")
    does = {"Louder": Does("It's louder now.", louder, thinks=thought)}
    kit = desk(tmp_path, PARTS, does, 1.0)

    async def scenario() -> str:
        comment_id = await kit.add(1, "Louder", ONE)
        await kit.until_answered()
        return comment_id

    comment_id = asyncio.run(scenario())
    *going, over = kit.told
    assert over == {}
    works = [each[comment_id] for each in going]
    assert (works[0].thinking, works[0].steps) == (None, ())
    assert {work.since for work in works} == {works[0].since}
    first = [work.thinking for work in works if not work.steps][1:]
    texts = [thinking.text.text for thinking in first if thinking is not None]
    assert len(texts) == len(first) > 1
    assert texts[-1] == thought.text
    assert all(later.startswith(earlier) for earlier, later in pairwise(texts))
    assert [thinking.until is None for thinking in first if thinking] == [
        *[True] * (len(first) - 1),
        False,
    ]
    assert works[-1].steps == ("wrote_change",)


def test_a_change_that_does_not_fit_is_told_as_such(tmp_path: Path) -> None:
    does = {"Louder": Does("It's louder now.", part_shown)}
    kit = desk(tmp_path, PARTS, does, 1.0)

    async def scenario() -> None:
        await kit.add(1, "Louder", ONE)
        await kit.until_answered()

    asyncio.run(scenario())
    steps = [work.steps for each in kit.told for work in each.values()]
    # The made-up helper gives the same text back, which changes nothing.
    assert steps[-1][0] == "change_did_not_fit"
    assert "wrote_change" not in steps[-1]


def test_a_comment_that_has_to_wait_is_not_told_as_worked_on(tmp_path: Path) -> None:
    kit = made(tmp_path)

    async def scenario() -> None:
        await kit.add(1, "Louder", ONE)
        kit.paused = True
        task = asyncio.ensure_future(kit.made().run())
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    assert kit.told == []
