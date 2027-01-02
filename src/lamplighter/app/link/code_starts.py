"""The acts that start a coding session or a review, each asking for its copy.

Each is one transaction, as `session.start` is: the session's first row,
which carries the ask for its copy, with its mode beside it. The coding
lane makes the copy, or hands over the one there is, when the row's turn
starts, and says then what git refused. The checks here tell you at once
what can be known before: a repository the settings do not name, and a
copy that cannot be carried on. The lane checks again which run holds
the copy when the turn starts.
"""

from dataclasses import replace

from lamplighter.app.copy_info import info_of
from lamplighter.app.link.act_runner import Plan
from lamplighter.app.link.attached import attached
from lamplighter.app.link.chat_model import refused_model
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.kept_here import Reach, reach_of_new
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.linked import GOES_OUT
from lamplighter.app.link.mac_rows import MAC_CHANNEL, mac_message
from lamplighter.app.link.session_start import Beside, how_to_start, new_session_plan
from lamplighter.core import NoCoding
from lamplighter.ports import (
    MOST_TOGETHER,
    Failure,
    Inbound,
    PullAsk,
    WorkspaceAsk,
    WorkspaceInfo,
    WorkspaceRequest,
    inbound_event_id,
    is_branch_name,
    is_id,
    joined_name,
    session_id_for,
    session_workspace_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_REPO = "There is no repository named {repo}."
NO_GITHUB = (
    "The repository {repo} has no name on GitHub in your settings, so a review"
    " cannot read its pull requests."
)
HOW_MANY_REPOS = f"Pick 1 to {MOST_TOGETHER} repositories."
BASE_OF_ONE = "Several repositories start at their default branches, not at a base."
NO_PULL = "A review needs the number of the pull request it is of."
NOT_A_BRANCH = "{base!r} is not a branch name git takes."
REVIEW_TEXT = "[Review pull request #{pull} of {repo}.]"
NO_COPY = "No copy has that id."
DISCARDED = "The copy was discarded."
UNFINISHED = "A stop cut the copy's making off, so no session can carry on in it."
NOT_READ = "The copy could not be read: {message}"
FROM_ANOTHER_MODEL = (
    "Another model works in this copy, and what your main model does stays on"
    " this Mac. Start a new session on the repository instead."
)
HELD = "The open run of another session works in the copy. Try again once it ends."
HOLDERS_UNKNOWN = (
    "The service is still reading which runs hold the copies. Try again in a moment."
)


async def code_start(
    context: LinkContext, params: records.CodeStartParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a coding session on your repositories, in a new copy of them.

    A base the repository does not have is for the lane to say, as git
    says it when it makes the copy. A model the session could not start on
    is refused as `session.set_model` refuses it.
    """
    copies = context.own.get(LinkCoding).copies()
    if not 1 <= len(params.repos) <= MOST_TOGETHER:
        return refusal("bad_request", HOW_MANY_REPOS)
    if len(params.repos) > 1 and params.base is not None:
        return refusal("bad_request", BASE_OF_ONE)
    repo = joined_name(params.repos)
    if copies is None or repo not in copies.rules:
        return refusal("no_such_repo", NO_REPO.format(repo=", ".join(params.repos)))
    unusable = await refused_model(context, params.model)
    if unusable is not None:
        return unusable
    reach = await reach_of_new(context, params.model, params.send_out)
    if isinstance(reach, Failure):
        return reach
    added = await attached(
        context, params.images, params.files, params.links, params.skill, reach
    )
    if isinstance(added, Refusal | Failure):
        return added
    session_id = session_id_for(MAC_CHANNEL, params.request_id)
    request = WorkspaceRequest(
        repo=repo,
        base=params.base,
        head=None,
        mode="code",
        pull=None,
        kept_here=reach.kept,
        head_is_own=True,
        job=None,
    )
    ask = WorkspaceAsk(session_workspace_id(session_id), request)
    row = _first_row(
        context, params.request_id, reach.kept, params.text, ask, params.skill
    )
    how = how_to_start(context, params.thinking, params.answers)
    row = replace(row, how=how)
    row = replace(row, images=added.images, files=added.files, links=added.links)

    def answer(session: records.Session, kept: bool) -> records.CodeStartReturns:
        del kept
        message = inbound_event_id(MAC_CHANNEL, params.request_id)
        return records.CodeStartReturns(session=session, message=message, at_pos=0)

    mode = params.mode or context.default_mode()
    beside = Beside(model=params.model)
    return await new_session_plan(context, row, mode, beside, client, answer)


async def code_review(
    context: LinkContext, params: records.CodeReviewParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a review of one pull request, against its base branch or the one you name.

    The review starts with no words of yours: its first message names the
    pull request, as the terminal's does.
    """
    review = await _review_of(context.own.get(LinkCoding), params)
    if isinstance(review, Refusal):
        return review
    session_id = session_id_for(MAC_CHANNEL, params.request_id)
    ask = WorkspaceAsk(session_workspace_id(session_id), None, review)
    text = REVIEW_TEXT.format(pull=params.pull, repo=params.repo)
    row = _first_row(context, params.request_id, False, text, ask)

    def answer(session: records.Session, kept: bool) -> records.CodeReviewReturns:
        del kept
        return records.CodeReviewReturns(session=session, at_pos=0)

    return await new_session_plan(
        context, row, context.default_mode(), Beside(), client, answer
    )


async def code_carry_on(
    context: LinkContext, params: records.CodeCarryOnParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a new coding session in a copy from before, with your first message.

    The copy must be ready and held by no open run. One kept on this Mac needs
    your yes when your main model is elsewhere. The new session
    works in it as its last run left it.
    """
    parts = context.own.get(LinkCoding)
    copies = parts.copies()
    if copies is None or not is_id(params.workspace):
        return refusal("no_such", NO_COPY)
    info = await info_of(copies.workspace, params.workspace)
    if isinstance(info, Failure):
        return refusal("copy_problem", NOT_READ.format(message=info.message))
    reach = await reach_of_new(context, None, params.send_out)
    if isinstance(reach, Failure):
        return reach
    request = _request_of(info, reach)
    if isinstance(request, Refusal):
        return request
    holders = parts.holders()
    if holders is None:
        return refusal("not_ready", HOLDERS_UNKNOWN)
    if params.workspace in holders:
        return refusal("copy_held", HELD)
    ask = WorkspaceAsk(params.workspace, request)
    row = _first_row(context, params.request_id, reach.kept, params.text, ask)
    beside = Beside(sent_out=info is not None and info.kept_here and not reach.kept)

    def answer(session: records.Session, kept: bool) -> records.CodeCarryOnReturns:
        del kept
        message = inbound_event_id(MAC_CHANNEL, params.request_id)
        return records.CodeCarryOnReturns(session=session, message=message, at_pos=0)

    return await new_session_plan(
        context, row, context.default_mode(), beside, client, answer
    )


def _first_row(
    context: LinkContext,
    request_id: str,
    kept_here: bool,
    text: str,
    ask: WorkspaceAsk,
    skill: str | None = None,
) -> Inbound:
    # The first message of a session made from the request, as
    # `session.start`'s, with the ask for its copy.
    session_id = session_id_for(MAC_CHANNEL, request_id)
    now, how = utc_text(context.clock.now()), how_to_start(context, None, None)
    row = mac_message(request_id, session_id, kept_here, text, skill, now, how)
    return replace(row, workspace=ask)


async def _review_of(
    parts: LinkCoding, params: records.CodeReviewParams
) -> PullAsk | Refusal:
    # The pull request to review, against the base you named or else the
    # repository's default branch.
    copies = parts.copies()
    if copies is None or params.repo not in copies.rules:
        return refusal("no_such_repo", NO_REPO.format(repo=params.repo))
    if params.repo not in copies.github:
        return refusal("no_github_name", NO_GITHUB.format(repo=params.repo))
    if params.pull is None:
        return refusal("bad_request", NO_PULL)
    if params.base is not None and not is_branch_name(params.base):
        return refusal("bad_request", NOT_A_BRANCH.format(base=params.base))
    base = params.base or await _default_branch(parts, copies, params.repo)
    if isinstance(base, Refusal):
        return base
    return PullAsk(params.repo, params.pull, base)


async def _default_branch(
    parts: LinkCoding, copies: Copies, repo: str
) -> str | Refusal:
    # The settings name it for a repository of theirs. For any other it is
    # GitHub's to say.
    named = copies.default_branches.get(repo)
    if named is not None:
        return named
    host = parts.host()
    if isinstance(host, NoCoding):
        return refusal("not_ready", host.reason)
    listed = await host.repos()
    if isinstance(listed, Failure):
        return refusal("not_ready", listed.message)
    found = (each.default_branch for each in listed if each.name == repo)
    return next(found, None) or refusal("no_such_repo", NO_REPO.format(repo=repo))


def _request_of(info: WorkspaceInfo | None, reach: Reach) -> WorkspaceRequest | Refusal:
    # The request the copy was made from, which the new session asks with,
    # or why the copy cannot be carried on in that session.
    if info is None:
        return refusal("no_such", NO_COPY)
    if info.state == "discarded":
        return refusal("no_such", DISCARDED)
    if info.request is None:
        return refusal("copy_problem", UNFINISHED)
    if info.kept_here and not reach.kept and not reach.send_out:
        return refusal("goes_out", GOES_OUT)
    if reach.kept and not info.kept_here:
        return refusal("copy_problem", FROM_ANOTHER_MODEL)
    return info.request
