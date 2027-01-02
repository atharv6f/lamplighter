"""Asking a chat about Sent and changed."""

from pathlib import Path

import pytest

from lamplighter.app.own_pages.sent import MORE_LEFT
from lamplighter.app.service import ServiceStores
from lamplighter.ports import Action, EffectResult, Failure, ToolCallPart, effect_key
from tests.link.test_connectors import Bench, made_bench
from tests.own_pages.kit import Talk, look, play, save_history
from tests.run_history import AT, History

SECRET = "marzipan"
KEPT = "sess-kept"
OPEN = "sess-open"


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    made = made_bench(tmp_path)
    made.approve()
    return made


async def _added(stores: ServiceStores, chat: str, title: str, times: int = 1) -> None:
    """Save a chat that added this note to an account so many times."""
    history = History(chat).start(
        f"Add {title}.", native_id=chat, kept_here=chat == KEPT, code_revision="a" * 40
    )
    history.chose()
    for number in range(times):
        call = ToolCallPart(f"call-{number}", "notes__add_note", {"title": title})
        seq = history.step_with(call).seq
        action = Action(
            session_id=chat,
            reply_seq=seq,
            call_index=0,
            attempt=0,
            tool=call.name,
            args=call.arguments or {},
            action_class="compensable",
            target=call.name,
            effect_key=effect_key(chat, seq, 0, 0),
            action_hash="a" * 64,
            outward=True,
            seen_by_others=False,
        )
        begun = await stores.stores.ledger.begin(action, None, None)
        assert not isinstance(begun, Failure), begun
        effect = begun.effect.effect_id
        history.add(
            "tool_intent",
            {
                "call_id": call.id,
                "name": call.name,
                "action_class": "compensable",
                "outward": True,
                "rule_id": "made_up",
                "effect_id": effect,
            },
        )
        done = EffectResult(outcome="done", output={"text": "Made-up."})
        assert not isinstance(await stores.stores.ledger.finish(effect, done), Failure)
        history.result(call)
    history.answered("Added.")
    await save_history(stores, history)


def test_what_a_chat_kept_here_sent_is_neither_told_nor_counted(
    short_tmp: Path, bench: Bench
) -> None:
    async def before(stores: ServiceStores) -> None:
        await _added(stores, OPEN, "Lunch")
        await _added(stores, KEPT, SECRET)

    async def scene(you: Talk) -> None:
        chat = await you.start("What did you do in my accounts?")
        [text] = await you.results(chat)
        assert "Notes: 1 changes" in text.splitlines()
        assert f"{AT[:10]} 07:35 " in text and "in Notes about 'Lunch'" in text
        assert SECRET not in text and MORE_LEFT not in text
        [step] = await you.steps(chat)
        assert [(each.kind, each.id) for each in step.left_out or ()] == [
            ("chat", KEPT)
        ]
        assert [(each.page, each.id) for each in step.pages or ()] == [
            ("connections", "notes"),
            ("sent_and_changed", None),
        ]

    play(short_tmp, [look("sent_and_changed")], scene, bench.parts, before=before)


def test_a_list_that_is_cut_says_so(short_tmp: Path, bench: Bench) -> None:
    async def before(stores: ServiceStores) -> None:
        await _added(stores, OPEN, "Lunch", times=31)

    async def scene(you: Talk) -> None:
        chat = await you.start("What did you do in my accounts?")
        [text] = await you.results(chat)
        assert "Notes: 31 changes" in text.splitlines()
        assert text.count("'Lunch'") == 30 and text.endswith(MORE_LEFT)

    play(short_tmp, [look("sent_and_changed")], scene, bench.parts, before=before)
