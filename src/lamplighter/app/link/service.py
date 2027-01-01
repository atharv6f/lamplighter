"""The owner link's service side: one for the running service, a connection per client.

A client's mistake is a refusal, and its connection goes on. A fault, which
is a store's failure or an exception in a handler, is different: the client
gets `service_fault` with no detail, the detail goes to the service's log,
and `until_failed` gives it to the service, which ends on it as it does on
a failed store anywhere else.
"""

import asyncio
import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Never

from lamplighter.app.link.act_runner import ActRunner
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.dispatcher import PROTOCOL, LinkConnection
from lamplighter.app.link.marks import marks_of
from lamplighter.app.link.model_tests import arrived_is_tested
from lamplighter.app.link.operations import operation_now
from lamplighter.app.link.signals import SignalParts
from lamplighter.app.link.watch import waiting_now
from lamplighter.app.link.wire_model_tests import ModelTesting
from lamplighter.app.model_downloads import ModelHub
from lamplighter.ports import Failure, owner_records
from lamplighter.ports.owner_link import (
    FRAME_BYTES,
    PAGE,
    TEXT_CHARS,
    OwnerLink,
    Refusal,
)
from lamplighter.ports.owner_records import (
    FailureEffect,
    LinkHelloReturns,
    LinkLimits,
    LinkRole,
    MarkedText,
    OwnerFacts,
)

FAULT_TEXT = (
    "Something failed inside the service. It is stopping, and will start again."
)
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class HelloFacts:
    """What `link.hello` says of the service and of you.

    `owner` gives your facts as they are now, which you may change while
    the service runs. `other_version` is the sentence a client of another
    version is refused with, which says what to run.
    """

    role: LinkRole
    code_revision: str
    owner: Callable[[], OwnerFacts]
    other_version: str


class LinkService:
    """The link the running service serves, which makes each client's connection."""

    def __init__(
        self,
        context: LinkContext,
        facts: HelloFacts,
        offered: Collection[str],
        runner: ActRunner | None,
    ) -> None:
        """Serve the capabilities in `offered`, and run acts through `runner`.

        The service offers the listed capabilities. A test may offer every
        built one, so a handler whose need is not built yet can be called.
        The reader has no runner, and every act on it is refused.
        """
        self.context = context
        self.facts = facts
        self.offered = tuple(offered)
        self.runner = runner
        self._failed: asyncio.Future[Failure] | None = None

    def connect(self) -> OwnerLink:
        """Give a new client's connection."""
        return LinkConnection(self)

    def hello(self) -> LinkHelloReturns:
        """Give the answer to `link.hello` once the version is settled."""
        return LinkHelloReturns(
            protocol=PROTOCOL,
            minor=owner_records.MINOR,
            role=self.facts.role,
            capabilities=self.offered,
            limits=LinkLimits(
                frame_bytes=FRAME_BYTES, page=PAGE, text_chars=TEXT_CHARS
            ),
            owner=self.facts.owner(),
            proofs=self.context.proofs().for_questions,
            code_revision=self.facts.code_revision,
        )

    async def until_failed(self) -> Failure:
        """Run the feed, the hub, long work, downloads and tests until the link fails.

        The link fails when a handler meets a failed store, when a read of
        the feed or the hub fails, or when long work's save does. An
        exception in a handler, the feed, the hub or a piece of long work
        is raised here instead, so the service ends on it as a crash. The
        feed, the hub and every piece of long work stop when this ends or
        is cancelled. It may run again after it ends, as safe mode does,
        and then gives the next fault.
        """
        context = self.context
        signal_parts = SignalParts(
            status=context.status,
            waiting=lambda: waiting_now(context),
            ahead=context.ahead,
            collections=tuple(context.marks),
            marks=lambda names: marks_of(context, names),
            running=context.operations.running,
            operation=lambda operation_id: operation_now(context, operation_id),
            writing=context.writing,
            thinking=context.thinking,
            comments=context.comments,
        )
        # A gathering that failed in a past run had cleared what it was
        # to tell, so every kind is gathered again. A listener is told only
        # what differs from what it holds, so at the first run this is a
        # gathering with nothing new.
        context.signals.gather_all()
        tasks = (
            asyncio.ensure_future(context.feed.run()),
            asyncio.ensure_future(context.signals.run(signal_parts)),
            asyncio.ensure_future(context.operations.until_failed()),
            asyncio.ensure_future(_downloading(context)),
            asyncio.ensure_future(_testing_models(context)),
        )
        failed = self._failure()
        try:
            await asyncio.wait({*tasks, failed}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            # The next run, as safe mode makes after a while, waits for a
            # fault of its own. One noted between runs ends it at once.
            self._failed = None
        if failed.done():
            return failed.result()
        return next(task for task in tasks if task.done()).result()

    def fault(self, cause: Failure | Exception, effect: FailureEffect) -> Refusal:
        """Note a fault for the service to end on, and give the client's refusal.

        The first fault is kept, so a second does not hide it.
        """
        failed = self._failure()
        if isinstance(cause, Failure):
            _log.error("The owner link met a failed store: %s", cause.message)
            if not failed.done():
                failed.set_result(cause)
        else:
            _log.error("The owner link met a fault.", exc_info=cause)
            if not failed.done():
                failed.set_exception(cause)
        return Refusal(
            kind="fatal",
            effect=effect,
            reason="service_fault",
            message=MarkedText(text=FAULT_TEXT, source="harness", unseen=(), cut=False),
        )

    def _failure(self) -> asyncio.Future[Failure]:
        if self._failed is None:
            self._failed = asyncio.get_running_loop().create_future()
        return self._failed


async def _downloading(context: LinkContext) -> Never:
    """Go on with the models being downloaded, and never end by itself."""
    hub = context.own.find(ModelHub)
    if hub is None:
        while True:
            await asyncio.Event().wait()
    signals = context.signals
    testing = context.own.find(ModelTesting)
    await hub.downloads.run(
        lambda: signals.collections_changed(("downloads",)),
        lambda name: None if testing is None else arrived_is_tested(testing, name),
        # A chat may wait for the model, and its worker looks only now and
        # then by itself.
        context.own.get(ChatParts).wake_lanes,
    )


async def _testing_models(context: LinkContext) -> Never:
    """Test the models that wait for it, and never end by itself."""
    testing = context.own.find(ModelTesting)
    if testing is None:
        while True:
            await asyncio.Event().wait()
    signals = context.signals
    await testing.tests.run(lambda: signals.collections_changed(("model_tests",)))
