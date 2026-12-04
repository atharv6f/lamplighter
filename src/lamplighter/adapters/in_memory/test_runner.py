"""A test runner that runs nothing and gives each job the report a function makes."""

import asyncio
from collections.abc import Callable

from lamplighter.ports import TestJob, TestReport

type Answer = Callable[[TestJob], TestReport | None]


class InMemoryTestRunner:
    """Gives each job the report `answer` makes for it. Satisfies TestRunner.

    `answer` gives None for tests that run until they are cancelled, which
    then give `stopped`. `jobs` holds every job it was given, in order.
    """

    def __init__(self, answer: Answer) -> None:
        """Answer each job with `answer`."""
        self._answer = answer
        self.jobs: list[TestJob] = []

    async def run(self, job: TestJob) -> TestReport:
        """Note the job, then give its report, or wait for a cancel."""
        self.jobs.append(job)
        report = self._answer(job)
        if report is not None:
            return report
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return TestReport("stopped", None, "The tests were stopped.", None, 0)
        raise AssertionError("A wait on an event no one sets ended.")
