"""Your answers to a job that asked for an app: use this account, or go on without it.

An app that isn't connected yet is answered by `connector.approve`, which names
the job. These two are for an account that is connected already, and for a job
that can do without.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.app_asks import JOB_CHANGED, account_given, tools_for_job
from lamplighter.app.link.connector_acts import given_lines, whose
from lamplighter.app.link.connector_shown import tools_hash
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.saved_job import saved_job
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.core import escaped
from lamplighter.core.connect_app import APP_TITLES
from lamplighter.core.link import marked
from lamplighter.ports import (
    ActChange,
    ByYou,
    Failure,
    JobPut,
    SavedJob,
    job_hash,
    job_json,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    JobGoWithoutParams,
    JobGoWithoutReturns,
    JobUseAccountParams,
    JobUseAccountReturns,
)

NOT_USABLE = "That account can't be used by this job now. Look at its page."


async def job_use_account(
    context: LinkContext, params: JobUseAccountParams, client: str
) -> Plan | Refusal | Failure:
    """Plan giving a job a connected account, and one run of the job now.

    Expected refusals: `no_such` for a job or an account that is not there,
    `bad_request` for an account the job can be given nothing of, as one held
    back. It always takes the stronger yes, and holds for the job and the
    account's tools as the challenge was made for.
    """
    connectors = context.own.get(ConnectorParts)
    files = connectors.files_of(params.server)
    if isinstance(files, Refusal):
        return files
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    names = set(tools_for_job(connectors, found.job, params.server))
    if not names:
        return refusal("bad_request", NOT_USABLE)
    shown = await connectors.tools(files, None)
    if isinstance(shown, Failure):
        return shown
    change = await account_given(context, params.job, params.server, client)
    if not isinstance(change, ActChange):
        return change
    tools = [tool for tool in shown if tool.name in names]
    # The job's id and not its name, whose words may be a model's.
    lines = [
        f"Let the job {params.job} use {whose(files.account)}, and run it now?",
        *given_lines(files.account, tools, {}),
    ]
    return Plan(
        Saved(
            change,
            JobUseAccountReturns(at_pos=0),
            clash=refusal("changed_since_shown", JOB_CHANGED),
        ),
        state=job_hash(job_json(found.job))
        + tools_hash(files, connectors.definitions(files)),
        statement=tuple(marked(line, "harness") for line in lines),
        why="adds_power",
    )


async def job_go_without(
    context: LinkContext, params: JobGoWithoutParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan having a job go on without an app, which its next runs are told.

    A job told so already is left as it is.
    """
    if params.service not in APP_TITLES:
        named = escaped(params.service)
        return refusal("no_such", f"Lamplighter offers no app named {named}.")
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    before, result = found.job, JobGoWithoutReturns(at_pos=0)
    if params.service in before.without:
        return Unchanged(result)
    after = replace(before, without=tuple(sorted((*before.without, params.service))))
    put = JobPut(after, job_hash(job_json(before)), ByYou(client))
    return Plan(
        Saved(
            ActChange(put_job=put),
            result,
            clash=refusal("changed_since_shown", JOB_CHANGED),
        ),
        state=params.job,
    )


ACTS: Mapping[str, ActRow] = {
    "job.use_account": ActRow(handler=job_use_account),
    "job.go_without": ActRow(handler=job_go_without),
}
