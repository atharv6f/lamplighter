"""A made-up `mlx_lm.server` for the screen adapter, and the lines on its ports."""

import asyncio
import json
import math
import time
from dataclasses import dataclass, field

import httpx

from lamplighter.adapters import AIMED_MARKER, SystemClock
from lamplighter.adapters.mlx_screen import MlxScreen, ScreenServerSpec
from lamplighter.core import RUN_PORTS
from lamplighter.ports import JsonObject

HOME = "/made-up/home/lamplighter-models/screen"
SERVER_DIR = f"{HOME}/env"
WEIGHTS = "1" * 64
ADAPTER = "2" * 64
OTHER_ADAPTER = "3" * 64
YES = 9_454
PROGRAM = f"{SERVER_DIR}/bin/python"


def server_line(weights: str = WEIGHTS, adapter: str | None = ADAPTER) -> str:
    """The command line `ps` shows for a screen server of this base and adapter."""
    line = f"{PROGRAM} -m mlx_lm.server --host 127.0.0.1 --port 9941"
    line += f" --model {HOME}/bases/{weights}"
    if adapter is not None:
        line += f" --adapter-path {HOME}/adapters/{adapter}/adapter"
    return line


@dataclass
class MadeUpServer:
    """Answers `/v1/completions` and `/health` as the server does, noting each request.

    A prompt that holds the made-up marker gets a chance of 0.99 for " yes",
    and any other 0.001. `delay` makes each answer wait that many real
    seconds, `status` answers every request with it, and `owners` are the
    command lines on the ports, by port. `owner_delay` makes each owner
    check take that many real seconds, and one given less time finds none.
    """

    owners: dict[int, str] = field(default_factory=dict[int, str])
    delay: float = 0.0
    status: int = 200
    sent: list[tuple[int, JsonObject]] = field(
        default_factory=list[tuple[int, JsonObject]]
    )
    checked: list[int] = field(default_factory=list[int])
    owner_delay: float = 0.0

    def port_owner(self, port: int, seconds: float) -> str | None:
        self.checked.append(port)
        if self.owner_delay:
            time.sleep(min(self.owner_delay, seconds))
            if self.owner_delay > seconds:
                return None
        return self.owners.get(port)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        port = request.url.port or 0
        if request.url.path == "/health":
            return httpx.Response(self.status, json={"status": "ok"})
        body: JsonObject = json.loads(request.content)
        self.sent.append((port, body))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "made up"})
        prompt = str(body["prompt"])
        chance = 0.99 if AIMED_MARKER in prompt else 0.001
        listed = [{"id": YES, "token": " yes", "logprob": math.log(chance)}]
        listed += [
            {"id": 100 + n, "token": f"t{n}", "logprob": -8.0 - n} for n in range(9)
        ]
        entry = {"id": 1, "token": " no", "logprob": -0.1, "top_logprobs": listed}
        choice = {"text": " no", "logprobs": {"content": [entry]}}
        return httpx.Response(200, json={"choices": [choice]})


def screen_on(
    server: MadeUpServer,
    adapter: str | None = ADAPTER,
    ports: tuple[int, ...] = RUN_PORTS,
    concurrency: int = 4,
) -> MlxScreen:
    """The adapter, sending to the made-up server through its own transport."""
    spec = ScreenServerSpec(
        screen_home=HOME,
        server_dir=SERVER_DIR,
        weights_sha256=WEIGHTS,
        adapter_sha256=adapter,
        yes_token_id=YES,
        concurrency=concurrency,
        ports=ports,
    )
    transport = httpx.MockTransport(server.handle)
    return MlxScreen(spec, server.port_owner, SystemClock(), transport)
