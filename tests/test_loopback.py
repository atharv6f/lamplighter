"""The one-shot listener a browser sign-in answers to, on this machine's loopback."""

import asyncio
import errno
import socket
from typing import Any

import pytest

from lamplighter.adapters import loopback as loopback_module
from lamplighter.adapters.loopback import Loopback
from lamplighter.ports import Failure


async def sent(port: int, request: bytes, host: str = "127.0.0.1") -> bytes:
    reader, writer = await asyncio.open_connection(host, port)
    writer.write(request)
    await writer.drain()
    answer = await reader.read()
    writer.close()
    return answer


def get(target: str) -> bytes:
    return f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n".encode()


async def opened(host: str = "127.0.0.1", port: int = 0) -> Loopback:
    made = await Loopback.opened(host, port, "/callback", "made up")  # type: ignore[arg-type]
    assert isinstance(made, Loopback), made
    return made


def test_the_first_callback_gives_its_values_in_order_and_closes() -> None:
    async def scenario() -> tuple[list[tuple[str, str]] | None, bytes]:
        listener = await opened()
        answer = await sent(listener.port, get("/callback?state=made-up&code=c&e="))
        got = await listener.answer(1)
        with pytest.raises(OSError):
            await sent(listener.port, get("/callback?code=again"))
        await listener.close()
        return got, answer

    got, answer = asyncio.run(scenario())
    assert got == [("state", "made-up"), ("code", "c"), ("e", "")]
    assert answer.startswith(b"HTTP/1.1 200 OK\r\n")
    assert answer.endswith(
        b"\r\n\r\nYou can close this tab and go back to Lamplighter.\n"
    )


@pytest.mark.parametrize(
    "request_bytes",
    [
        get("/"),
        get("/callbacks?code=c"),
        get("http://elsewhere.invalid/callback?code=c"),
        b"POST /callback?code=c HTTP/1.1\r\n\r\n",
        b"GET /callback?code=c\r\n\r\n",
    ],
    ids=["root", "another path", "a full address", "a post", "no version"],
)
def test_any_other_request_is_not_found_and_the_wait_goes_on(
    request_bytes: bytes,
) -> None:
    async def scenario() -> tuple[bytes, list[tuple[str, str]] | None]:
        listener = await opened()
        answer = await sent(listener.port, request_bytes)
        await sent(listener.port, get("/callback?code=real"))
        got = await listener.answer(1)
        await listener.close()
        return answer, got

    answer, got = asyncio.run(scenario())
    assert answer.startswith(b"HTTP/1.1 404 Not Found\r\n")
    assert got == [("code", "real")]


def test_a_head_over_16_kib_is_not_read() -> None:
    async def scenario() -> list[tuple[str, str]] | None:
        listener = await opened()
        padding = b"X-Made-Up: " + b"a" * 17_000 + b"\r\n"
        long = b"GET /callback?code=c HTTP/1.1\r\n" + padding + b"\r\n"
        await sent(listener.port, long)
        got = await listener.answer(0.2)
        await listener.close()
        return got

    assert asyncio.run(scenario()) is None


def test_a_head_of_many_lines_over_16_kib_is_not_read() -> None:
    async def scenario() -> list[tuple[str, str]] | None:
        listener = await opened()
        padding = b"".join(
            f"X-Made-Up-{n}: ".encode() + b"a" * 1_000 + b"\r\n" for n in range(20)
        )
        long = b"GET /callback?code=c HTTP/1.1\r\n" + padding + b"\r\n"
        await sent(listener.port, long)
        got = await listener.answer(0.2)
        await listener.close()
        return got

    assert asyncio.run(scenario()) is None


def test_a_second_request_already_connected_is_not_found() -> None:
    async def scenario() -> tuple[bytes, list[tuple[str, str]] | None]:
        listener = await opened()
        first = await asyncio.open_connection("127.0.0.1", listener.port)
        second = await asyncio.open_connection("127.0.0.1", listener.port)
        answers: list[bytes] = []
        for (reader, writer), code in ((first, "one"), (second, "two")):
            writer.write(get(f"/callback?code={code}"))
            await writer.drain()
            answers.append(await reader.read())
            writer.close()
        got = await listener.answer(1)
        await listener.close()
        return answers[1], got

    answer, got = asyncio.run(scenario())
    assert answer.startswith(b"HTTP/1.1 404 Not Found\r\n")
    assert got == [("code", "one")]


def test_no_answer_in_time_is_none() -> None:
    async def scenario() -> list[tuple[str, str]] | None:
        listener = await opened()
        got = await listener.answer(0.05)
        await listener.close()
        return got

    assert asyncio.run(scenario()) is None


def test_a_connection_that_sends_nothing_does_not_hold_the_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(loopback_module, "_HEAD_SECONDS", 0.1)

    async def scenario() -> None:
        listener = await opened()
        _, writer = await asyncio.open_connection("127.0.0.1", listener.port)
        await asyncio.sleep(0.01)
        async with asyncio.timeout(2):
            await listener.close()
        writer.close()

    asyncio.run(scenario())


def test_a_fixed_port_in_use_is_unavailable() -> None:
    async def scenario() -> Loopback | Failure:
        taken = await opened()
        try:
            return await Loopback.opened(
                "127.0.0.1", taken.port, "/callback", "made up"
            )
        finally:
            await taken.close()

    got = asyncio.run(scenario())
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message.startswith("The sign-in could not listen on 127.0.0.1 port ")


def test_a_free_port_taken_on_the_second_address_is_tried_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # This machine may have no ::1, so the second address is stood in for:
    # its first start finds the port taken, and its next listens on 127.0.0.1.
    real = asyncio.start_server
    families: list[int] = []

    async def start_server(*args: Any, **kwargs: Any) -> asyncio.Server:
        families.append(kwargs["family"])
        if kwargs["family"] != socket.AF_INET6:
            return await real(*args, **kwargs)
        if families.count(socket.AF_INET6) == 1:
            raise OSError(errno.EADDRINUSE, "made-up port in use")
        return await real(args[0], "127.0.0.1", 0, limit=kwargs["limit"])

    monkeypatch.setattr(asyncio, "start_server", start_server)

    async def scenario() -> Loopback:
        listener = await opened("localhost")
        await listener.close()
        return listener

    asyncio.run(scenario())
    assert families == [socket.AF_INET, socket.AF_INET6] * 2


def _has_ipv6_loopback() -> bool:
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::1", 0))
    except OSError:
        return False
    return True


@pytest.mark.skipif(not _has_ipv6_loopback(), reason="no IPv6 loopback here")
def test_localhost_listens_on_both_loopbacks_at_one_port() -> None:
    async def scenario() -> list[tuple[str, str]] | None:
        listener = await opened("localhost")
        await sent(listener.port, get("/callback?code=six"), host="::1")
        got = await listener.answer(1)
        await listener.close()
        return got

    assert asyncio.run(scenario()) == [("code", "six")]


def _own_address() -> str | None:
    """Give an address of this machine that is not loopback, if it has one."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith("127.") else address


@pytest.mark.skipif(_own_address() is None, reason="no address but loopback here")
def test_it_cannot_be_reached_from_another_address() -> None:
    address = _own_address()
    assert address is not None

    async def scenario() -> None:
        listener = await opened()
        with pytest.raises(OSError):
            await sent(listener.port, get("/callback?code=c"), host=address)
        await listener.close()

    asyncio.run(scenario())
