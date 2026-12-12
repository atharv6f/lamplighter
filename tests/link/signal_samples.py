"""Made-up waiting messages, and a listener that keeps every signal it hears."""

from collections.abc import Collection

from lamplighter.app.link.signals import SignalListener
from lamplighter.core.link import Outside, SessionFold, waiting_message
from lamplighter.ports import Inbound, Sender, side_log_id
from lamplighter.ports import owner_records as records


def made_waiting(native_id: str) -> records.WaitingMessage:
    """Give a made-up message from the phone that waits to start a new session."""
    session_id = "w" * 64
    row = Inbound(
        channel="telegram",
        native_id=native_id,
        conversation=session_id,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Book the dentist.",
        sent_at="2026-12-01T09:00:00.000Z",
        received_at="2026-12-01T09:00:00.000Z",
    )
    fold = SessionFold(session_id, side_log_id(session_id), Outside())
    return waiting_message(row, fold, "auto")


def hearing(found: list[records.Signal]) -> SignalListener:
    """Give a listener that takes every signal into `found`."""

    def take(message: records.WatchSignalParams) -> bool:
        found.append(message.signal)
        return True

    return take


async def no_marks(names: Collection[records.CollectionName]) -> dict[str, str]:
    """Give the marks of a world where no collection has one."""
    assert not names, names
    return {}


def no_running_work() -> tuple[str, ...]:
    """Give the ids of running work in a world where none runs."""
    return ()


async def no_operation(operation_id: str) -> None:
    """Give the row of work in a world that saved none."""
    del operation_id
    return None
