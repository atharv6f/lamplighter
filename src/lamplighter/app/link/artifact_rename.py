"""The act `artifact.rename`: gives an artifact another title."""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts, not_saved
from lamplighter.app.link.artifacts import unseen
from lamplighter.app.link.context import LinkContext
from lamplighter.ports import ArtifactChange, ByYou, Failure, SetTitle
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ArtifactRenameParams, ArtifactRenameReturns


async def artifact_rename(
    context: LinkContext, params: ArtifactRenameParams, client: str
) -> Plan:
    """Plan to save the title. The same one again saves nothing.

    The same request after a kill gets the store's first answer.
    """

    async def write() -> ArtifactRenameReturns | Refusal | Failure:
        refused = await unseen(context, params.artifact)
        if refused is not None:
            return refused
        # A title is on one line, and a pasted one may not be.
        title = " ".join(params.title.split())
        saved = await context.own.get(ChangeParts).artifacts.store.save(
            ArtifactChange(
                artifact_id=params.artifact,
                change_id=params.request_id,
                edits=(SetTitle(params.before, title),),
                by=ByYou(client),
                asker="you",
                outside=False,
            )
        )
        if isinstance(saved, Failure):
            return not_saved(saved)
        return ArtifactRenameReturns(at_pos=0)

    return Plan(way=Written(write), state="")


ACTS: Mapping[str, ActRow] = {"artifact.rename": ActRow(handler=artifact_rename)}
