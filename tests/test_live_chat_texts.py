"""The live chat kit's swap of the facts about Lamplighter, with no model call."""

from pathlib import Path

from lamplighter.core import harness_texts
from lamplighter.ports import Secret
from tests.live.earlier_facts import EARLIER_ABOUT_LAMPLIGHTER
from tests.live.live_chat import LiveChat

ABOUT = harness_texts.ABOUT_LAMPLIGHTER


def _texts(tmp_path: Path, facts: tuple[str, ...] | None) -> tuple[str, ...]:
    chat = LiveChat(
        tmp_path, Secret("anthropic", "made-up-key"), model="frontier", facts=facts
    )
    try:
        return chat.spec.system_texts
    finally:
        chat.stores.close()


def test_no_facts_take_the_facts_out(tmp_path: Path) -> None:
    whole = _texts(tmp_path / "whole", None)
    without = _texts(tmp_path / "without", ())
    assert ABOUT in whole
    assert without == tuple(text for text in whole if text != ABOUT)


def test_other_facts_take_the_place_of_the_facts(tmp_path: Path) -> None:
    whole = _texts(tmp_path / "whole", None)
    earlier = _texts(tmp_path / "earlier", (EARLIER_ABOUT_LAMPLIGHTER,))
    assert earlier.index(EARLIER_ABOUT_LAMPLIGHTER) == whole.index(ABOUT)
    assert ABOUT not in earlier
    assert len(earlier) == len(whole)


def test_the_earlier_facts_differ_from_the_code_s_but_name_the_same_parts() -> None:
    def parts(text: str) -> list[str]:
        return [line.split(":")[0] for line in text.splitlines() if line[:2] == "- "]

    assert EARLIER_ABOUT_LAMPLIGHTER != ABOUT
    assert parts(EARLIER_ABOUT_LAMPLIGHTER) == parts(ABOUT)
