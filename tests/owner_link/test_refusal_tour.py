"""The refusal tour: its stops, and a visit that waits for a press to meet them."""

import asyncio
import json
from pathlib import Path

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports.json_value import JsonObject
from tests.owner_link.fault_switch import APP_SOCKET, CONTROL_SOCKET, FaultSwitch
from tests.owner_link.refusal_tour import CONTRACT, Stop, stops, visited

CONTRACT_TEXT: JsonObject = json.loads(CONTRACT.read_text(encoding="utf-8"))


def test_each_act_stops_at_its_own_reasons_and_one_act_at_the_shared_ones() -> None:
    made_up: JsonObject = {
        "method": {
            "status.get": {"kind": "read", "reasons": ["no_such"]},
            "folder.add": {"kind": "act", "reasons": ["name_taken"]},
            "folder.remove": {"kind": "act", "reasons": ["no_such", "not_empty"]},
        },
        "reason": {
            "not_ready": {"any_call": True},
            "confirmation_needed": {"any_call": True},
            "name_taken": {},
        },
    }
    assert stops(made_up) == [
        Stop("folder.add", "name_taken"),
        Stop("folder.remove", "no_such"),
        Stop("folder.remove", "not_empty"),
        Stop("folder.add", "not_ready"),
    ]


def test_the_tour_of_the_contract_has_every_act_reason_but_the_challenge() -> None:
    tour = stops(CONTRACT_TEXT)
    assert len(tour) == len(set(tour))
    assert "confirmation_needed" not in {stop.reason for stop in tour}
    methods = CONTRACT_TEXT["method"]
    assert isinstance(methods, dict)
    assert {stop.call for stop in tour} <= {
        name
        for name, call in methods.items()
        if isinstance(call, dict) and call["kind"] == "act"
    }


async def _pressed(folder: Path, call: str) -> JsonObject:
    reader, writer = await asyncio.open_unix_connection(folder / APP_SOCKET)
    request: JsonObject = {"jsonrpc": "2.0", "id": 1, "method": call, "params": {}}
    writer.write(line_of(request))
    answer = json.loads(await read_line(reader))
    writer.close()
    return answer


async def _service(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    while line := await read_line(reader):
        answer: JsonObject = {
            "jsonrpc": "2.0",
            "id": json.loads(line)["id"],
            "result": {},
        }
        writer.write(line_of(answer))
    writer.close()


def test_a_visit_ends_when_the_press_meets_its_refusal(short_tmp: Path) -> None:
    async def run() -> tuple[bool, JsonObject, bool, JsonObject]:
        behind = await asyncio.start_unix_server(_service, short_tmp / "behind.sock")
        switch = FaultSwitch(short_tmp / "behind.sock")
        apps = await asyncio.start_unix_server(
            switch.connection, short_tmp / APP_SOCKET
        )
        control = await asyncio.start_unix_server(
            switch.control, short_tmp / CONTROL_SOCKET
        )
        try:
            stop = Stop("folder.add", "not_ready")
            visit = asyncio.ensure_future(visited(short_tmp / CONTROL_SOCKET, stop, 10))
            while not switch.orders:
                await asyncio.sleep(0.01)
            refused = await _pressed(short_tmp, "folder.add")
            met = await visit
            # Not pressed in time: the order is taken back, so the next
            # press is not refused.
            missed = await visited(short_tmp / CONTROL_SOCKET, stop, 0.2)
            after = await _pressed(short_tmp, "folder.add")
            return met, refused, missed, after
        finally:
            for server in (behind, apps, control):
                server.close()

    met, refused, missed, after = asyncio.run(run())
    assert met is True
    assert '"reason":"not_ready"' in line_of(refused).decode()
    assert missed is False
    assert after["result"] == {}
