"""The tests of the models on this Mac: their order, how they give way, what is kept."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.app.config import Config, load_config
from lamplighter.app.model_test_questions import QUESTIONS, Question
from lamplighter.app.model_tests import QUIET_SECONDS, ModelTests, ModelTestsParts
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import LocalModelTest, ModelApp
from tests.config_kit import settings_file
from tests.fake_clock import FakeClock

ASKED = QUESTIONS[:2]
RIGHT = {question.text: question.right for question in ASKED}


class TurnClock(FakeClock):
    """A fake clock whose sleep also lets every other task take a turn."""

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(0)


class Desk:
    """The tests, a made-up model, and whether a chat runs."""

    def __init__(self, tmp_path: Path) -> None:
        self.config = load_config(settings_file(tmp_path))
        self.clock = TurnClock()
        self.file = tmp_path / "store" / "model_tests.json"
        self.scratch = tmp_path / "store" / "model-test"
        self.asked: list[str] = []
        self.gone: set[str] = set()
        self.chatting = False
        self.told = 0
        # What the model does with a question, which a test may change.
        self.answer: Callable[[Question], Awaitable[str | Failure]] = self._right
        self.tests = self.opened()

    def opened(self) -> ModelTests:
        """Open the tests anew, as a restart does."""
        return ModelTests(self.parts())

    def parts(self) -> ModelTestsParts:
        return ModelTestsParts(
            settings_for=self._settings,
            ask=self._ask,
            busy=lambda: self.chatting,
            clock=self.clock,
            file=self.file,
            scratch=self.scratch,
            questions=ASKED,
        )

    async def _settings(self, app: ModelApp, name: str) -> Config | None:
        del app
        return None if name in self.gone else self.config

    async def _ask(
        self, config: Config, question: Question, folder: Path
    ) -> str | Failure:
        assert config is self.config and folder.parent.is_dir()
        self.asked.append(question.text)
        return await self.answer(question)

    async def _right(self, question: Question) -> str:
        return RIGHT[question.text]

    def tell(self) -> None:
        self.told += 1

    def run(self, until: Callable[[], bool]) -> None:
        """Run the tests until something holds, then end them as a stop does."""

        async def running() -> None:
            task = asyncio.ensure_future(self.tests.run(self.tell))
            async with asyncio.timeout(5):
                while not until():
                    assert not task.done(), task
                    await asyncio.sleep(0)
            task.cancel()
            await asyncio.wait({task})

        asyncio.run(running())

    def one(self, name: str = "small") -> LocalModelTest:
        [found] = [test for test in self.tests.all() if test.name == name]
        return found


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


def test_a_model_is_asked_each_question_and_its_result_is_kept(desk: Desk) -> None:
    desk.tests.begin("ollama", "small")
    assert (desk.one().state, desk.one().done, desk.one().of) == ("waiting", 0, 2)
    desk.run(lambda: desk.one().state == "tested")
    assert desk.asked == [question.text for question in ASKED]
    result = desk.one().result
    assert result is not None
    assert [answer.answered_as for answer in result.answers] == ["found", "found"]
    assert result.answers[0].reply.source == "model"
    # Two of two is still too few, since a whole test asks twenty.
    assert result.weakness == "finds_few"
    # Its start, each of its two answers and its end were told.
    assert desk.told == 4
    assert desk.opened().all() == desk.tests.all()


def test_a_long_reply_is_kept_cut(desk: Desk) -> None:
    async def long(question: Question) -> str:
        return RIGHT[question.text] + " so" * 1_000

    desk.answer = long
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")
    result = desk.one().result
    assert result is not None and len(result.answers[0].reply.text) == 600


def test_models_are_tested_one_after_another(desk: Desk) -> None:
    desk.tests.begin("ollama", "small")
    desk.tests.begin("lm_studio", "other")
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one("other").done == 1)
    assert desk.one().state == "tested" and desk.one("other").state == "testing"
    assert len(desk.asked) >= 3
    # One that runs already goes on, and does not start over.
    desk.tests.begin("lm_studio", "other")
    assert desk.one("other").done == 1


def test_a_test_starts_while_the_tests_already_run(desk: Desk) -> None:
    def later() -> bool:
        if desk.tests.all():
            return desk.one().state == "tested"
        desk.tests.begin("ollama", "small")
        return False

    desk.run(later)


def test_a_question_is_dropped_for_a_chat_and_asked_again_later(desk: Desk) -> None:
    dropped: list[float] = []

    async def cut(question: Question) -> str:
        if not dropped:
            desk.chatting = True
            try:
                await asyncio.Event().wait()
            finally:
                dropped.append(desk.clock.monotonic())
                desk.chatting = False
        again.append(desk.clock.monotonic())
        return RIGHT[question.text]

    again: list[float] = []
    desk.answer = cut
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")
    assert len(desk.asked) == 3 and desk.asked[0] == desk.asked[1]
    assert desk.one().result is not None
    # The chat was over at once, and the wait after it is counted from its end.
    assert again[0] - dropped[0] >= QUIET_SECONDS - 1


def test_no_question_is_asked_while_a_chat_runs(desk: Desk) -> None:
    desk.chatting = True
    desk.tests.begin("ollama", "small")
    start = desk.clock.monotonic()
    desk.run(lambda: desk.clock.monotonic() - start > QUIET_SECONDS * 3)
    assert desk.asked == [] and desk.one().state == "waiting"


def test_a_stopped_test_ends_at_once_and_is_not_started_by_itself(desk: Desk) -> None:
    ended: list[bool] = []

    async def slow(question: Question) -> str:
        del question
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(True)
        return ""

    desk.answer = slow
    desk.tests.begin("ollama", "small")

    def stopped() -> bool:
        if desk.asked and desk.one().state != "stopped":
            assert desk.tests.stop("ollama", "small")
        return bool(ended)

    desk.run(stopped)
    assert not desk.tests.stop("ollama", "small")
    desk.tests.begin_first("ollama", "small")
    assert desk.one().state == "stopped" and len(desk.asked) == 1
    assert not desk.tests.stop("ollama", "none")
    desk.tests.begin("ollama", "small")
    assert desk.one().state == "waiting"


def test_a_new_test_keeps_the_last_result_until_it_ends(desk: Desk) -> None:
    desk.tests.begin_first("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")
    first = desk.one().result
    desk.tests.begin("ollama", "small")
    assert desk.one().result == first and first is not None
    desk.tests.stop("ollama", "small")
    assert desk.one().result == first

    async def down(question: Question) -> Failure:
        del question
        return Failure("unavailable", "none", "made up: down", "test")

    desk.answer = down
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "failed")
    assert desk.one().result == first


def test_a_test_stopped_as_it_fails_stays_stopped(desk: Desk) -> None:
    async def down(question: Question) -> Failure:
        del question
        # Stopped after the model gave up, and before the test saw it.
        asyncio.get_running_loop().call_soon(desk.tests.stop, "ollama", "small")
        return Failure("unavailable", "none", "made up: down", "test")

    desk.answer = down
    desk.tests.begin("ollama", "small")
    looks: list[str] = []

    def seen_for_long() -> bool:
        if desk.asked:
            looks.append(desk.one().state)
        return len(looks) > 50

    desk.run(seen_for_long)
    assert set(looks[10:]) == {"stopped"}


def test_a_model_that_does_not_answer_ends_its_test(desk: Desk) -> None:
    async def down(question: Question) -> Failure:
        del question
        return Failure("unavailable", "none", "made up: down", "test")

    desk.answer = down
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "failed")
    assert len(desk.asked) == 1 and desk.one().result is None


def test_a_fault_ends_the_test_and_not_the_service(desk: Desk) -> None:
    async def broken(question: Question) -> str:
        raise ValueError(question.text)

    desk.answer = broken
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "failed")


def test_a_chat_that_cannot_be_made_ends_the_test_and_not_the_service(
    desk: Desk,
) -> None:
    # A file stands where the folder of the chats goes.
    desk.scratch.parent.mkdir()
    desk.scratch.write_text("made up")
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "failed")
    assert desk.asked == []


def test_a_test_is_under_way_from_its_first_question(desk: Desk) -> None:
    seen: list[str] = []

    async def looks(question: Question) -> str:
        seen.append(desk.one().state)
        return RIGHT[question.text]

    desk.answer = looks
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")
    assert seen == ["testing", "testing"]


def test_a_model_that_is_gone_keeps_its_last_result(desk: Desk) -> None:
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")
    first = desk.one().result
    desk.asked.clear()
    # As when its app is not open yet after a restart.
    desk.gone.add("small")
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "failed")
    assert desk.asked == [] and desk.one().result == first
    # Choosing it again tries again, now that it is back.
    desk.gone.clear()
    desk.tests.begin_first("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")


def test_a_test_cut_off_by_a_restart_starts_again(desk: Desk) -> None:
    desk.tests.begin("ollama", "small")
    desk.tests.begin("ollama", "next")
    desk.run(lambda: desk.one().done == 1)
    # What a chat left behind when the process was killed.
    (desk.scratch / "0").mkdir(parents=True, exist_ok=True)
    desk.asked.clear()
    desk.tests = desk.opened()
    assert [test.state for test in desk.tests.all()] == ["waiting", "waiting"]
    assert desk.one().done == 0
    seen: list[bool] = []

    async def looks(question: Question) -> str:
        seen.append((desk.scratch / "0").exists())
        return RIGHT[question.text]

    desk.answer = looks
    desk.run(lambda: desk.one().state == "tested")
    assert desk.asked[:2] == [question.text for question in ASKED]
    assert seen[0] is False


def test_a_test_that_was_running_when_saved_waits_after_a_restart(desk: Desk) -> None:
    desk.tests.begin("ollama", "small")
    # Beginning another saves the file while the first is running.
    desk.run(lambda: desk.one().done == 1)
    desk.tests.begin("ollama", "next")
    assert desk.one().state == "testing"
    assert [test.state for test in desk.opened().all()] == ["waiting", "waiting"]


@pytest.mark.parametrize("text", ["not json", "[{}]", '[{"app": 1}]', "[]"])
def test_a_file_that_does_not_read_gives_no_tests(desk: Desk, text: str) -> None:
    desk.file.parent.mkdir(exist_ok=True)
    desk.file.write_text(text)
    assert desk.opened().all() == ()


def test_a_file_that_cannot_be_written_stops_no_test(desk: Desk) -> None:
    desk.file.parent.mkdir()
    desk.file.mkdir()
    desk.tests.begin("ollama", "small")
    desk.run(lambda: desk.one().state == "tested")


def test_the_whole_set_has_twenty_questions(desk: Desk) -> None:
    whole = dataclasses.replace(desk.parts(), questions=QUESTIONS)
    desk.tests = ModelTests(whole)
    desk.tests.begin("ollama", "small")
    assert desk.one().of == 20
    assert len({question.text for question in QUESTIONS}) == 20
