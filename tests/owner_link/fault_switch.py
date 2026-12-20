"""A switch between the app and a served link that makes the link's faults on order.

The app links to the switch's socket as to the service's; the switch passes
every line both ways to the real socket behind it, until a test orders a
fault on its control socket. Each order is one line of JSON, used once, on
the next request of the method it names:

- `{"order": "refuse", "method": "session.start", "reason": "not_ready"}`:
  answers with a refusal of a reason the contract lists; the service never
  sees the request.
- `{"order": "cut_before", "method": ...}`: ends the app's connection as the
  request arrives; the service never sees it.
- `{"order": "cut_after", "method": ...}`: passes the request on, then ends
  the app's connection when the answer comes, so the act is done and the
  app never hears of it.
- `{"order": "hold", "method": ..., "seconds": 3}`: holds the answer, and
  every line after it, that long.
- `{"order": "send", "line": "..."}`: writes the text and a line feed to every
  app connection now: a malformed line, an unknown field, a burst.
- `{"order": "left"}`: makes no fault, and answers with the orders not yet
  used, so a test knows when the app's press met its fault.
- `{"order": "drop"}`: takes back every order not yet used.

The control socket answers each order with `{"ok": true}`, or `false` and the
problem.

    uv run python -m tests.owner_link.fault_switch /tmp/ll/store/service.sock /tmp/sw
"""

import argparse
import asyncio
import contextlib
import json
import signal
import sys
from collections.abc import Coroutine
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters.owner_rpc import error, line_of
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import FRAME_BYTES, refusal
from lamplighter.ports.owner_records import REASONS

READY = "Switching {app} to {service}, with orders at {control}."
APP_SOCKET = "service.sock"
CONTROL_SOCKET = "faults.sock"
ON_A_REQUEST = ("refuse", "cut_before", "cut_after", "hold")


@dataclass(frozen=True, slots=True)
class Order:
    """One fault to make, on the next request of `method`."""

    order: str
    method: str
    reason: str = ""
    seconds: float = 0.0


def order_of(given: JsonObject) -> Order | str:
    """Read one order on a request, or give what is wrong with it."""
    kind, method = given.get("order"), given.get("method")
    if kind not in ON_A_REQUEST or not isinstance(method, str):
        return f"An order is one of {', '.join(ON_A_REQUEST)}, with a method."
    reason = given.get("reason", "")
    if kind == "refuse" and reason not in REASONS:
        return f"The contract lists no reason {reason}."
    seconds = given.get("seconds", 0.0)
    if not isinstance(seconds, int | float) or (kind == "hold" and seconds <= 0):
        return "A hold needs a number of seconds above 0."
    return Order(str(kind), method, str(reason), float(seconds))


@dataclass
class FaultSwitch:
    """The orders waiting, and the app connections open now."""

    service: Path
    orders: list[Order] = field(default_factory=list[Order])
    apps: set[asyncio.StreamWriter] = field(default_factory=set[asyncio.StreamWriter])

    def taken(self, method: str) -> Order | None:
        """Give and drop the first order waiting for `method`, if one is."""
        for order in self.orders:
            if order.method == method:
                self.orders.remove(order)
                return order
        return None

    async def connection(
        self, app_reader: asyncio.StreamReader, app: asyncio.StreamWriter
    ) -> None:
        """Pass one app connection's lines both ways, making the faults ordered."""
        reader, writer = await asyncio.open_unix_connection(
            self.service, limit=FRAME_BYTES
        )
        self.apps.add(app)
        # The orders whose fault comes with the answer, by request id.
        after: dict[object, Order] = {}
        try:
            await _first_ended(
                self._to_service(app_reader, app, writer, after),
                self._to_app(reader, app, after),
            )
        finally:
            self.apps.discard(app)
            for end in (app, writer):
                end.close()

    async def _to_service(
        self,
        app_reader: asyncio.StreamReader,
        app: asyncio.StreamWriter,
        service: asyncio.StreamWriter,
        after: dict[object, Order],
    ) -> None:
        while line := await read_line(app_reader):
            request = _json(line)
            order = self.taken(str(request.get("method")))
            if order is not None and order.order == "cut_before":
                return
            if order is not None and order.order == "refuse":
                refused = refusal(order.reason, "Refused by the fault switch.")
                app.write(line_of(error(_request_id(request), refused)))
                continue
            if order is not None:
                after[request.get("id")] = order
            service.write(line)
            await service.drain()

    async def _to_app(
        self,
        reader: asyncio.StreamReader,
        app: asyncio.StreamWriter,
        after: dict[object, Order],
    ) -> None:
        while line := await read_line(reader):
            message = _json(line)
            # A watch's own messages have no id, so no order is on them.
            order = after.pop(message.get("id"), None) if "id" in message else None
            if order is not None and order.order == "cut_after":
                return
            if order is not None:
                await asyncio.sleep(order.seconds)
            app.write(line)
            await app.drain()

    async def control(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Take orders, one line each, and answer each."""
        try:
            while line := await read_line(reader):
                writer.write(line_of(self._took(_json(line))))
                await writer.drain()
        finally:
            writer.close()

    def _took(self, given: JsonObject) -> JsonObject:
        if given.get("order") == "left":
            left: list[JsonValue] = [
                {"order": order.order, "method": order.method} for order in self.orders
            ]
            return {"ok": True, "left": left}
        if given.get("order") == "drop":
            self.orders.clear()
            return {"ok": True}
        if given.get("order") == "send":
            text = given.get("line")
            if not isinstance(text, str):
                return {"ok": False, "problem": "A send needs a line of text."}
            for app in self.apps:
                app.write(text.encode("utf-8") + b"\n")
            return {"ok": True}
        order = order_of(given)
        if isinstance(order, str):
            return {"ok": False, "problem": order}
        self.orders.append(order)
        return {"ok": True}


async def _first_ended(*steps: Coroutine[object, object, None]) -> None:
    # Either way ending ends the connection, and the other way is stopped.
    tasks = [asyncio.ensure_future(step) for step in steps]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _json(line: bytes) -> JsonObject:
    # A line that is not a JSON object passes unread: the far end answers it.
    with contextlib.suppress(ValueError):
        found: JsonValue = json.loads(line)
        if isinstance(found, dict):
            return found
    return {}


def _request_id(request: JsonObject) -> int | str:
    found = request.get("id")
    return found if isinstance(found, int | str) else 0


async def serve(service: Path, folder: Path) -> int:
    """Switch the app's socket in `folder` to `service` until a stop signal."""
    switch = FaultSwitch(service)
    app_socket, control_socket = folder / APP_SOCKET, folder / CONTROL_SOCKET
    apps = await asyncio.start_unix_server(
        switch.connection, app_socket, limit=FRAME_BYTES
    )
    control = await asyncio.start_unix_server(switch.control, control_socket)
    for socket in (app_socket, control_socket):
        socket.chmod(0o600)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(number, stop.set)
    print(
        READY.format(app=app_socket, service=service, control=control_socket),
        flush=True,
    )
    await stop.wait()
    for server in (apps, control):
        server.close()
    return 0


def main(argv: list[str]) -> int:
    """Read the service's socket and the switch's folder, then switch until stopped."""
    parser = argparse.ArgumentParser(prog="fault_switch", description=__doc__)
    parser.add_argument("service", type=Path, help="the served link's socket")
    parser.add_argument("folder", type=Path, help="a folder with a short path")
    args = parser.parse_args(argv)
    return asyncio.run(serve(args.service, args.folder))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
