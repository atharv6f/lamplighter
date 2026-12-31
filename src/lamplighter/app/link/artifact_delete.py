"""The act `artifact.delete`: puts an artifact away for 30 days."""

from collections.abc import Mapping

from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.artifacts import NONE_THERE
from lamplighter.app.link.context import LinkContext
from lamplighter.ports import ByYou, Failure
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import ArtifactDeleteParams, ArtifactDeleteReturns


async def artifact_delete(
    context: LinkContext, params: ArtifactDeleteParams, client: str
) -> Plan:
    """Plan the delete. The artifact's comments go with it, and come back with it."""
    store = context.own.get(KeptThings).artifacts.store

    async def write() -> ArtifactDeleteReturns | Refusal | Failure:
        # One deleted already stays as it is, as a repeat after a kill finds it.
        failed = await store.delete(params.artifact, ByYou(client), "you")
        if failed is None:
            return ArtifactDeleteReturns(at_pos=0)
        # The store says `invalid_input` for one that was never made.
        never = failed.kind == "invalid_input"
        return refusal("no_such", NONE_THERE) if never else failed

    return Plan(Written(write), state="")


ACTS: Mapping[str, ActRow] = {"artifact.delete": ActRow(handler=artifact_delete)}
