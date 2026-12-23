"""Tests the models on this Mac one after another, and keeps what each test showed.

A test takes minutes and shares the Mac with your chats, so it gives way:
a question under way is dropped when a chat or a job begins, and asked again
once none has run for a while. What waits is kept in a file with the
results, so a test cut off by a restart starts again.
"""

import asyncio
import json
import logging
import os
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Never

from lamplighter.app.config import Config
from lamplighter.app.model_test_questions import QUESTIONS, Question
from lamplighter.app.model_test_sorting import answered_as, weakness
from lamplighter.core.link import marked
from lamplighter.ports import Clock, Failure, utc_text
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import (
    LocalModelTest,
    LocalTestState,
    ModelApp,
    ModelTestResult,
    TestedAnswer,
)
from lamplighter.ports.owner_wire import read_result, to_wire

_log = logging.getLogger(__name__)
# How long a test that gave way waits after the last chat or job. A model
# file's server holds one model at a time, so a question asked between two
# messages of a chat would make the second wait for its model to load again.
QUIET_SECONDS = 120.0
_LOOK_SECONDS = 1.0
_LONGEST_REPLY = 600

type ModelKey = tuple[ModelApp, str]


@dataclass(frozen=True)
class ModelTestsParts:
    """What the tests are built from. A test of this file gives its own.

    `settings_for` gives the settings a model is tested with, None for one
    that is gone or cannot be used. `ask` gives the reply to one question,
    in a chat made in the folder it is given. `busy` says whether a chat or a
    job runs now. `file` keeps what waits and the results, and `scratch` is
    the folder the chats are made in.
    """

    settings_for: Callable[[ModelApp, str], Awaitable[Config | None]]
    ask: Callable[[Config, Question, Path], Awaitable[str | Failure]]
    busy: Callable[[], bool]
    clock: Clock
    file: Path
    scratch: Path
    questions: tuple[Question, ...] = QUESTIONS


@dataclass
class _Test:
    state: LocalTestState
    result: ModelTestResult | None = None
    answers: list[TestedAnswer] = field(default_factory=list[TestedAnswer])


def _nobody() -> None:
    return None


class ModelTests:
    """The tests of the models on this Mac: what waits, what runs, what was shown."""

    def __init__(self, parts: ModelTestsParts) -> None:
        """Read what is kept of earlier tests. Nothing is asked before `run`."""
        self._parts = parts
        self._tests = _read(parts.file)
        self._tell: Callable[[], None] = _nobody
        self._more = asyncio.Event()
        self._asking: tuple[ModelKey, asyncio.Task[str | Failure]] | None = None
        self._last_busy: float | None = None

    def all(self) -> tuple[LocalModelTest, ...]:
        """Give the test of each model that has one."""
        return tuple(self._shown(key, test) for key, test in self._tests.items())

    def begin(self, app: ModelApp, name: str) -> None:
        """Let the model be tested. A test that waits or runs is left as it is."""
        known = self._tests.get((app, name))
        if known is not None and known.state in ("waiting", "testing"):
            return
        result = None if known is None else known.result
        self._tests[app, name] = _Test("waiting", result)
        self._changed()

    def begin_first(self, app: ModelApp, name: str) -> None:
        """Let the model be tested, unless it has been, or its test was stopped."""
        known = self._tests.get((app, name))
        if known is None or known.state == "failed":
            self.begin(app, name)

    def stop(self, app: ModelApp, name: str) -> bool:
        """Stop the model's test, and say if there was one to stop.

        What an earlier test showed is kept.
        """
        key = (app, name)
        test = self._tests.get(key)
        if test is None or test.state not in ("waiting", "testing"):
            return False
        self._tests[key] = _Test("stopped", test.result)
        if self._asking is not None and self._asking[0] == key:
            self._asking[1].cancel()
        self._changed()
        return True

    async def run(self, tell: Callable[[], None]) -> Never:
        """Test what waits until cancelled, and `tell` of each change."""
        self._tell = tell
        # A chat that a kill cut off has left its store here.
        shutil.rmtree(self._parts.scratch, ignore_errors=True)
        while True:
            self._more.clear()
            key = next(
                (k for k, t in self._tests.items() if t.state == "waiting"), None
            )
            if key is None:
                await self._more.wait()
                continue
            await self._tested(key)

    async def _tested(self, key: ModelKey) -> None:
        test = self._tests[key]
        config = await self._parts.settings_for(*key)
        if config is None:
            _log.warning("The model %s is not here to be tested.", key[1])
            self._end(key, test, _Test("failed", test.result))
            return
        for number, question in enumerate(self._parts.questions):
            folder = self._parts.scratch / str(number)
            reply = await self._reply(key, test, config, question, folder)
            if reply is None:
                return
            if isinstance(reply, Failure):
                _log.warning("A model's test failed: %s", reply.message)
                self._end(key, test, _Test("failed", test.result))
                return
            test.answers.append(_answer(question, reply))
            self._tell()
        result = ModelTestResult(
            tested_at=utc_text(self._parts.clock.now()),
            weakness=weakness(answer.answered_as for answer in test.answers),
            answers=tuple(test.answers),
        )
        self._end(key, test, _Test("tested", result))

    def _end(self, key: ModelKey, test: _Test, then: _Test) -> None:
        # You may have stopped the test since.
        if self._tests.get(key) is test:
            self._tests[key] = then
            self._changed()

    async def _reply(
        self,
        key: ModelKey,
        test: _Test,
        config: Config,
        question: Question,
        folder: Path,
    ) -> str | Failure | None:
        """Ask until a reply came with no chat in between, or None once stopped."""
        while True:
            await self._quiet()
            if self._tests.get(key) is not test:
                return None
            if test.state == "waiting":
                test.state = "testing"
                self._tell()
            task = asyncio.ensure_future(self._asked(config, question, folder))
            self._asking = key, task
            try:
                reply = await self._unless_busy(task)
            finally:
                self._asking = None
                await _ended(task)
            if reply is not None:
                return reply

    async def _asked(
        self, config: Config, question: Question, folder: Path
    ) -> str | Failure:
        try:
            self._parts.scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
            return await self._parts.ask(config, question, folder)
        except Exception:
            # A bug here must not end the service, and the chats with it.
            _log.exception("A model's test met a fault.")
            return Failure("fatal", "none", "The test met a fault.", "model_tests")

    async def _unless_busy(
        self, task: asyncio.Task[str | Failure]
    ) -> str | Failure | None:
        """Give the task's reply, or None when a chat began or you stopped it."""
        while not task.done():
            look = asyncio.ensure_future(self._parts.clock.sleep(_LOOK_SECONDS))
            await asyncio.wait({task, look}, return_when=asyncio.FIRST_COMPLETED)
            await _ended(look)
            if not task.done() and self._parts.busy():
                self._last_busy = self._parts.clock.monotonic()
                return None
        return None if task.cancelled() else task.result()

    async def _quiet(self) -> None:
        while True:
            now = self._parts.clock.monotonic()
            if self._parts.busy():
                self._last_busy = now
            elif self._last_busy is None or now - self._last_busy >= QUIET_SECONDS:
                return
            await self._parts.clock.sleep(_LOOK_SECONDS)

    def _shown(self, key: ModelKey, test: _Test) -> LocalModelTest:
        app, name = key
        return LocalModelTest(
            app=app,
            name=name,
            state=test.state,
            done=len(test.answers),
            of=len(self._parts.questions),
            result=test.result,
        )

    def _changed(self) -> None:
        self._more.set()
        try:
            _write(self._parts.file, self.all())
        except OSError as error:
            # The tests go on, and only a restart would forget this change.
            _log.warning("The models' tests could not be saved: %s", error.strerror)
        self._tell()


async def _ended[T](task: asyncio.Task[T]) -> None:
    """Cancel what still runs, and wait until it has cleaned up after itself."""
    task.cancel()
    await asyncio.wait({task})


def _answer(question: Question, reply: str) -> TestedAnswer:
    return TestedAnswer(
        question=question.text,
        reply=marked(reply[:_LONGEST_REPLY], "model"),
        right=question.right,
        answered_as=answered_as(question, reply),
    )


def _read(file: Path) -> dict[ModelKey, _Test]:
    try:
        rows: list[JsonValue] = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _log.warning("The models' tests at %s could not be read.", file)
        return {}
    tests: dict[ModelKey, _Test] = {}
    for row in rows:
        kept = read_result(LocalModelTest, row)
        if isinstance(kept, LocalModelTest):
            cut_off = kept.state == "testing"
            state = "waiting" if cut_off else kept.state
            tests[kept.app, kept.name] = _Test(state, kept.result)
    return tests


def _write(file: Path, tests: tuple[LocalModelTest, ...]) -> None:
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = file.with_name(file.name + ".new")
    fresh.write_text(json.dumps([to_wire(test) for test in tests]), encoding="utf-8")
    os.replace(fresh, file)
