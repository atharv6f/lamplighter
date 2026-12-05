"""Talks to a local MCP server over its standard input and output, a message a line."""

import asyncio
import contextlib
import logging
import os
import signal
from collections.abc import Mapping, Sequence
from typing import Any

from lamplighter.adapters.mcp_wire import (
    MAX_MESSAGE_BYTES,
    Notification,
    Reply,
    ServerRequest,
    SessionFailure,
    answer,
    encoded,
    incoming,
    notification,
    parsed,
    refusal,
)

# The last of the server's standard error kept for a failure's detail.
_ERROR_TAIL_BYTES = 8 * 1024
# The spec gives the three steps of a close and no numbers for them.
_CLOSE_STEP_SECONDS = 2.0
# How long a cancel's line, or the answer to a server's ping, may take to
# write before the server counts as stuck.
_SMALL_WRITE_SECONDS = 2.0
# How often `close` looks whether the program's group is gone.
_GROUP_POLL_SECONDS = 0.05
_ENDED = "The server's program ended."
_CLOSED = "The connection to the server was closed."
_STUCK = "The server stopped reading."

_log = logging.getLogger(__name__)


class StdioTransport:
    """One child process, and the requests waiting for its replies.

    The transport matches each reply to its request by id. A reply for an
    id nobody waits for is dropped and counted in `dropped`, as is a line
    that is not a message. Once it has failed, by the program ending, a
    pipe closing or a line too long to be a message, it is dead: every
    later request gives that failure at once, and nothing starts the
    program again.
    """

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        """Watch a started process. `start` is the way to make one."""
        self._process = process
        self._pending: dict[int, asyncio.Future[Reply | SessionFailure]] = {}
        self._write_lock = asyncio.Lock()
        self._failure: SessionFailure | None = None
        self._serves_requests = False
        self._error_tail = bytearray()
        self.dropped = 0
        self._errors = asyncio.ensure_future(self._read_errors())
        self._reader = asyncio.ensure_future(self._read())
        self._reader.add_done_callback(self._reader_stopped)

    @classmethod
    async def start(
        cls, argv: Sequence[str], env: Mapping[str, str], cwd: str
    ) -> "StdioTransport | SessionFailure":
        """Start `argv` with no shell, with exactly `env`, in `cwd`.

        Nothing of this process's own environment reaches the child, so no
        key can leak into it by accident. The child gets a process group of
        its own, so `close` can end whatever it started too.
        """
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=dict(env),
                cwd=cwd,
                start_new_session=True,
                # A line of more than this many bytes, not counting its line
                # break, is refused before it is kept whole.
                limit=MAX_MESSAGE_BYTES,
            )
        except OSError as error:
            return SessionFailure(
                "unreachable",
                "The server's program could not be started.",
                detail=error.strerror or type(error).__name__,
            )
        return cls(process)

    @property
    def ended(self) -> bool:
        """Say whether the transport is dead. It turns true when the output ends."""
        return self._failure is not None

    @property
    def failure(self) -> SessionFailure | None:
        """The failure that ended the transport, or None while it lives."""
        return self._failure

    def serve_legacy_requests(self, version: str) -> None:
        """Answer the server's own requests from now on, as a legacy server sends them.

        A modern server never sends one, and a client of the modern revision
        must not write a reply, so until this is called they are dropped.
        `version` is the one the handshake settled on, which stdio carries
        in no header and so does not use.
        """
        del version
        self._serves_requests = True

    async def request(
        self, message: dict[str, Any], revision: str | None
    ) -> Reply | SessionFailure:
        """Send a request and wait for its reply.

        `revision` is the session's, which stdio carries inside the message
        and so does not use. When the waiting task is cancelled, its deadline
        included, `notifications/cancelled` goes to the server with the
        request's id, a late reply to it is dropped, and the cancellation
        goes on up.
        """
        del revision
        if self._failure is not None:
            return self._failure
        request_id: int = message["id"]
        waiting: asyncio.Future[Reply | SessionFailure] = (
            asyncio.get_running_loop().create_future()
        )
        # Added before the write, so a reply that comes before the write
        # returns is not lost.
        self._pending[request_id] = waiting
        try:
            written = await self._write(message, None)
        except asyncio.CancelledError:
            self._pending.pop(request_id, None)
            raise
        if written is not None:
            self._pending.pop(request_id, None)
            return written
        try:
            return await waiting
        except asyncio.CancelledError:
            self._pending.pop(request_id, None)
            await asyncio.shield(self._cancel(request_id))
            raise

    async def notify(
        self, message: dict[str, Any], revision: str | None
    ) -> SessionFailure | None:
        """Send a notification, which gets no reply."""
        del revision
        if self._failure is not None:
            return self._failure
        return await self._write(message, _SMALL_WRITE_SECONDS)

    async def close(self) -> None:
        """End the program: close its input, then SIGTERM its group, then SIGKILL.

        Each step waits 2 seconds for the program and everything else in its
        group to end, so a helper left behind by a program that exits at
        once is signalled too. Any request still waiting gets
        `server_ended`. A second call finds everything ended.
        """
        self._die(SessionFailure("server_ended", _CLOSED))
        stdin = self._process.stdin
        if stdin is not None and not stdin.is_closing():
            stdin.close()
        for next_signal in (signal.SIGTERM, signal.SIGKILL):
            if await self._group_ended():
                break
            _signal_group(self._process.pid, next_signal)
        await self._process.wait()
        for task in (self._reader, self._errors):
            task.cancel()
        # Waited on, not awaited, so a reader that failed raises nothing
        # here: its failure was logged when it stopped.
        await asyncio.wait({self._reader, self._errors})

    def kill_now(self) -> None:
        """Send SIGKILL to the program's group at once, waiting for nothing.

        For a process about to leave with no clean-up: the program is in a
        session of its own, with its token in its environment, so nothing
        else would end it or a helper it started.
        """
        _signal_group(self._process.pid, signal.SIGKILL)

    async def _cancel(self, request_id: int) -> None:
        if self._failure is not None:
            return
        reason = "The caller stopped waiting."
        cancel = notification(
            "notifications/cancelled", {"requestId": request_id, "reason": reason}
        )
        await self._write(cancel, _SMALL_WRITE_SECONDS)

    async def _write(
        self, message: dict[str, Any], within_s: float | None
    ) -> SessionFailure | None:
        # `within_s` bounds the wait for the lock and the write together; a
        # request's own write is bounded by the caller's deadline instead.
        try:
            async with asyncio.timeout(within_s), self._write_lock:
                if self._failure is not None:
                    return self._failure
                taken = await self._send_line(message)
        except TimeoutError:
            # A write that waits this long, or the line before it, is held by
            # a server that stopped reading.
            self._die(SessionFailure("server_ended", _STUCK))
            return self._failure
        if taken:
            return None
        # The program closed its input, and has most likely ended. Its
        # output's end then brings its status and last words.
        await asyncio.wait({self._reader}, timeout=2 * _CLOSE_STEP_SECONDS)
        self._die(SessionFailure("server_ended", "The server's input was closed."))
        return self._failure

    async def _send_line(self, message: dict[str, Any]) -> bool:
        # Called holding the lock. False when the program's input is closed.
        stdin = self._process.stdin
        assert stdin is not None
        try:
            stdin.write(encoded(message) + b"\n")
            await stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            return False
        except asyncio.CancelledError:
            # The line may be cut in the pipe, and a server that stopped
            # reading would hold every later write, so the transport ends.
            self._die(SessionFailure("server_ended", _STUCK))
            raise
        return True

    async def _read(self) -> None:
        stdout = self._process.stdout
        assert stdout is not None
        while self._failure is None:
            try:
                line = await stdout.readuntil(b"\n")
            except asyncio.IncompleteReadError:
                await self._ended()
                return
            except asyncio.LimitOverrunError:
                too_long = SessionFailure(
                    "bad_reply", "The server wrote a line longer than a message may be."
                )
                self._die(too_long)
                return
            await self._take(line)

    async def _take(self, line: bytes) -> None:
        try:
            data = parsed(line)
        except (ValueError, RecursionError):
            # A line nested too deep for the parser is not a message either.
            self.dropped += 1
            return
        message = incoming(data)
        if isinstance(message, Reply):
            self._take_reply(message)
        elif isinstance(message, ServerRequest) and self._serves_requests:
            # Only `ping` is answered: this client declares no capability a
            # server could ask it to use.
            said = answer(message.id, {}) if message.method == "ping" else None
            await self._write(said or refusal(message.id), _SMALL_WRITE_SECONDS)
        elif not isinstance(message, Notification):
            # Progress, logging and list changes are not used, so notifications
            # are dropped without a count. Anything else is counted.
            self.dropped += 1

    def _take_reply(self, reply: Reply) -> None:
        waiting = self._pending.pop(reply.id, None) if type(reply.id) is int else None
        if waiting is None or waiting.done():
            self.dropped += 1
            return
        waiting.set_result(reply)

    async def _ended(self) -> None:
        # The standard error reader may still hold the last words.
        await asyncio.wait({self._errors}, timeout=_CLOSE_STEP_SECONDS)
        status = await self._exited()
        self._die(
            SessionFailure(
                "server_ended",
                _ENDED,
                detail=self._error_tail.decode("utf-8", errors="replace"),
                exit_status=self._process.returncode if status else None,
            )
        )

    async def _read_errors(self) -> None:
        stderr = self._process.stderr
        assert stderr is not None
        while piece := await stderr.read(4096):
            self._error_tail.extend(piece)
            del self._error_tail[:-_ERROR_TAIL_BYTES]

    def _reader_stopped(self, reader: asyncio.Future[None]) -> None:
        # A reader that raised is a bug here, and must not leave callers
        # waiting on a transport that looks alive.
        if reader.cancelled() or reader.exception() is None:
            return
        _log.error("The reader of an MCP server failed.", exc_info=reader.exception())
        self._die(SessionFailure("bad_reply", "Reading the server's output failed."))

    async def _group_ended(self) -> bool:
        try:
            async with asyncio.timeout(_CLOSE_STEP_SECONDS):
                await self._process.wait()
                while _group_alive(self._process.pid):
                    await asyncio.sleep(_GROUP_POLL_SECONDS)
        except TimeoutError:
            return False
        return True

    async def _exited(self) -> bool:
        try:
            async with asyncio.timeout(_CLOSE_STEP_SECONDS):
                await self._process.wait()
        except TimeoutError:
            return False
        return True

    def _die(self, failure: SessionFailure) -> None:
        if self._failure is not None:
            return
        self._failure = failure
        for waiting in self._pending.values():
            if not waiting.done():
                waiting.set_result(failure)
        self._pending.clear()


def _group_alive(group: int) -> bool:
    # Signal 0 is sent to no one, and fails when no process is in the group.
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # The group's id was taken by a process of another user, so nothing
        # of the program's is left in it.
        return False
    return True


def _signal_group(group: int, sent: signal.Signals) -> None:
    # A group that is already gone is what the signal was for.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group, sent)
