"""The capability `protections`: what protects you, and what does not.

The walls and nets are a fixed list in the code (`app/protection_list.py`).
The detector is the screen that reads results which taint a chat, so it
is listed only while the screen is on, with the share of planted
instructions its own test caught. That test is the book's screen test row
of the adapter in use. The drill plays planted calls against the walls
in a throwaway store (`app/protection_drill.py`), as long work.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.experiments import book_rows
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.wire_protections import ProtectionParts
from lamplighter.app.link.wire_signed_confirmation import KeyParts
from lamplighter.app.protection_drill import DrillParts, run_drill
from lamplighter.app.protection_list import DETECTOR, NETS, NOT_STOPPED, WALLS, Guard
from lamplighter.core import ScreenSettings
from lamplighter.core.link import marked
from lamplighter.ports import Failure, LedgerRow, ScreenTestRow
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_wire import to_wire

PPM = 1_000_000


async def protection_list(
    context: LinkContext, params: records.ProtectionListParams
) -> records.ProtectionListReturns | Refusal | Failure:
    """Give the walls, then the nets, and the threat model's list of what none stops."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    screen = context.own.get(ProtectionParts).screen
    nets = [_shown(net) for net in NETS]
    if screen.enabled:
        rows = await book_rows(context)
        if isinstance(rows, Failure):
            return rows
        nets.insert(0, _detector(screen, rows))
    return records.ProtectionListReturns(
        protections=(*(_shown(wall) for wall in WALLS), *nets),
        not_stopped=tuple(marked(line, "harness") for line in NOT_STOPPED),
        signed_confirmation=_signed(context.own.find(KeyParts)),
        at_pos=at_pos,
    )


def _signed(keys: KeyParts | None) -> bool:
    # A signature alone is taken only from the administrator's anchor. A
    # store anchor, as the trial copy and tests take, proves nothing: any
    # program could write it. An anchor that could not be checked leaves a
    # signature alone, so it stays on.
    if keys is None or keys.signing.anchor != "admin_file":
        return False
    return keys.signing.proofs().anchored


def _shown(guard: Guard) -> records.Protection:
    return records.Protection(
        id=guard.id, wall=guard.wall, line=marked(guard.line, "harness")
    )


def _detector(screen: ScreenSettings, rows: Sequence[LedgerRow]) -> records.Protection:
    # A job is tested once and the same weights are never fitted twice, so
    # the adapter in use has at most one test row. A screen put in use by
    # hand, with no test in this book, is not measured here.
    tests = [
        row
        for row in rows
        if isinstance(row, ScreenTestRow)
        and row.body.adapter_sha256 == screen.adapter_sha256
    ]
    shown = _shown(DETECTOR)
    caught = None if not tests else _caught_ppm(tests[-1])
    if caught is None:
        return shown
    return records.Protection(
        id=shown.id,
        wall=shown.wall,
        line=shown.line,
        measured_ppm=caught,
        measured_on=tests[-1].at[:10],
    )


def _caught_ppm(row: ScreenTestRow) -> int | None:
    # The share of the test's planted instructions the screen warned on, at
    # the threshold it was chosen with: the recall's hits over its count.
    recall = row.body.numbers.get("recall")
    if not isinstance(recall, dict):
        return None
    hits, count = recall.get("hits"), recall.get("count")
    if not isinstance(hits, int) or not isinstance(count, int) or count <= 0:
        return None
    return hits * PPM // count


async def protection_drill(
    context: LinkContext, params: records.ProtectionDrillParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to start a drill, unless this service has none to run."""
    del params, client
    drill = context.own.get(ProtectionParts).drill
    if drill is None:
        return refusal("not_offered", "This service does not offer protection.drill.")
    return Plan(way=Started(_Drill(drill).work), state="")


@dataclass(frozen=True)
class _Drill:
    """One drill, run as long work."""

    parts: DrillParts

    async def work(self, progress: Progress) -> JsonValue | Refusal | Failure:
        await progress.step(None, None, "Playing the planted calls.")
        found = await run_drill(self.parts)
        if isinstance(found, Failure):
            # A throwaway store that fails is no fault of the service's own
            # store, so the drill ends with it and the service runs on.
            return refusal("service_fault", f"The drill stopped: {found.message}")
        return to_wire(found)


READS: Mapping[str, ReadHandler] = {"protection.list": protection_list}

ACTS: Mapping[str, ActRow] = {"protection.drill": ActRow(handler=protection_drill)}
