"""The live chat kit's swap of system texts, with no model call."""

from pathlib import Path

from lamplighter.core import harness_texts
from lamplighter.ports import Secret
from tests.live.earlier_facts import EARLIER_ABOUT_LAMPLIGHTER
from tests.live.live_chat import LiveChat

ABOUT = harness_texts.ABOUT_LAMPLIGHTER


def _texts(tmp_path: Path, swap: dict[str, str | None]) -> tuple[str, ...]:
    chat = LiveChat(
        tmp_path, Secret("anthropic", "made-up-key"), model="frontier", swap_texts=swap
    )
    try:
        return chat.spec.system_texts
    finally:
        chat.stores.close()


def test_a_text_swapped_for_none_is_taken_out(tmp_path: Path) -> None:
    whole = _texts(tmp_path / "whole", {})
    without = _texts(tmp_path / "without", {ABOUT: None})
    assert ABOUT in whole
    assert without == tuple(text for text in whole if text != ABOUT)


def test_a_text_swapped_for_another_keeps_its_place(tmp_path: Path) -> None:
    whole = _texts(tmp_path / "whole", {})
    earlier = _texts(tmp_path / "earlier", {ABOUT: EARLIER_ABOUT_LAMPLIGHTER})
    assert earlier.index(EARLIER_ABOUT_LAMPLIGHTER) == whole.index(ABOUT)
    assert ABOUT not in earlier
    assert len(earlier) == len(whole)


def test_the_earlier_facts_differ_from_the_code_s_but_name_the_same_parts() -> None:
    def parts(text: str) -> list[str]:
        return [line.split(":")[0] for line in text.splitlines() if line[:2] == "- "]

    assert EARLIER_ABOUT_LAMPLIGHTER != ABOUT
    assert parts(EARLIER_ABOUT_LAMPLIGHTER) == parts(ABOUT)
