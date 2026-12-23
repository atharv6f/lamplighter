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
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.images import images_named
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.mac_rows import MAC_CHANNEL, mac_message
from lamplighter.app.link.session_start import Beside, new_session_plan
from lamplighter.ports import (
    Failure,
    Inbound,
    PullAsk,
    WorkspaceAsk,
    WorkspaceInfo,
    WorkspaceRequest,
    inbound_event_id,
    is_branch_name,
    is_id,
    session_id_for,
    session_workspace_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_REPO = "No repository named {repo} is in your settings."
NO_GITHUB = (
    "The repository {repo} has no name on GitHub in your settings, so a review"
    " cannot read its pull requests."
)
NO_PULL = "A review needs the number of the pull request it is of."
NOT_A_BRANCH = "{base!r} is not a branch name git takes."
REVIEW_TEXT = "[Review pull request #{pull} of {repo}.]"
NO_COPY = "No copy has that id."
DISCARDED = "The copy was discarded."
UNFINISHED = "A stop cut the copy's making off, so no session can carry on in it."
NOT_READ = "The copy could not be read: {message}"
PRIVATE = "The copy is private, so only a private session may work in it."
NOT_PRIVATE = (
    "The copy is not private. A private session would mark it private for good,"
    " and every session that works in it with it."
)
HELD = "The open run of another session works in the copy. Try again once it ends."
HOLDERS_UNKNOWN = (
    "The service is still reading which runs hold the copies. Try again in a moment."
)


async def code_start(
    context: LinkContext, params: records.CodeStartParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a coding session on a repository, in a new copy, with your first message.

    A base the repository does not have is for the lane to say, as git
    says it when it makes the copy.
    """
    copies = context.own.get(LinkCoding).copies()
    if copies is None or params.repo not in copies.rules:
        return refusal("no_such_repo", NO_REPO.format(repo=params.repo))
    images = await images_named(context, params.images)
    if isinstance(images, Refusal | Failure):
        return images
    session_id = session_id_for(MAC_CHANNEL, params.request_id)
    request = WorkspaceRequest(
        repo=params.repo,
        base=params.base,
        head=None,
        mode="code",
        pull=None,
        private=params.private,
        head_is_own=True,
        job=None,
    )
    ask = WorkspaceAsk(session_workspace_id(session_id), request)
    row = _first_row(context, params.request_id, params.private, params.text, ask)
    row = replace(row, images=images)

    def answer(session: records.Session, kept: bool) -> records.CodeStartReturns:
        del kept
        message = inbound_event_id(MAC_CHANNEL, params.request_id)
        return records.CodeStartReturns(session=session, message=message, at_pos=0)

    mode = params.mode or context.default_mode()
    return await new_session_plan(context, row, mode, Beside(), client, answer)


async def code_review(
    context: LinkContext, params: records.CodeReviewParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a review of one pull request, against its base branch or the one you name.

    The review starts with no words of yours: its first message names the
    pull request, as the terminal's does.
    """
    review = _review_of(context.own.get(LinkCoding).copies(), params)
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

    The copy must be ready, held by no open run, and private just when the
    session is. The new session works in it as its last run left it.
    """
    parts = context.own.get(LinkCoding)
    copies = parts.copies()
    if copies is None or not is_id(params.workspace):
        return refusal("no_such", NO_COPY)
    info = await info_of(copies.workspace, params.workspace)
    if isinstance(info, Failure):
        return refusal("copy_problem", NOT_READ.format(message=info.message))
    request = _request_of(info, params.private)
    if isinstance(request, Refusal):
        return request
    holders = parts.holders()
    if holders is None:
        return refusal("not_ready", HOLDERS_UNKNOWN)
    if params.workspace in holders:
        return refusal("copy_held", HELD)
    ask = WorkspaceAsk(params.workspace, request)
    row = _first_row(context, params.request_id, params.private, params.text, ask)

    def answer(session: records.Session, kept: bool) -> records.CodeCarryOnReturns:
        del kept
        message = inbound_event_id(MAC_CHANNEL, params.request_id)
        return records.CodeCarryOnReturns(session=session, message=message, at_pos=0)

    return await new_session_plan(
        context, row, context.default_mode(), Beside(), client, answer
    )


def _first_row(
    context: LinkContext, request_id: str, private: bool, text: str, ask: WorkspaceAsk
) -> Inbound:
    # The first message of a session made from the request, as
    # `session.start`'s, with the ask for its copy.
    session_id = session_id_for(MAC_CHANNEL, request_id)
    now = utc_text(context.clock.now())
    row = mac_message(request_id, session_id, private, text, None, now)
    return replace(row, workspace=ask)


def _review_of(
    copies: Copies | None, params: records.CodeReviewParams
) -> PullAsk | Refusal:
    # The pull request to review, against the base you named or else the
    # repository's default branch.
    if copies is None or params.repo not in copies.default_branches:
        return refusal("no_such_repo", NO_REPO.format(repo=params.repo))
    if params.repo not in copies.github:
        return refusal("no_github_name", NO_GITHUB.format(repo=params.repo))
    if params.pull is None:
        return refusal("bad_request", NO_PULL)
    if params.base is not None and not is_branch_name(params.base):
        return refusal("bad_request", NOT_A_BRANCH.format(base=params.base))
    base = params.base or copies.default_branches[params.repo]
    return PullAsk(params.repo, params.pull, base)


def _request_of(
    info: WorkspaceInfo | None, private: bool
) -> WorkspaceRequest | Refusal:
    # The request the copy was made from, which the new session asks with,
    # or why the copy cannot be carried on in that session.
    if info is None:
        return refusal("no_such", NO_COPY)
    if info.state == "discarded":
        return refusal("no_such", DISCARDED)
    if info.request is None:
        return refusal("copy_problem", UNFINISHED)
    if info.private and not private:
        return refusal("private_stays", PRIVATE)
    if private and not info.private:
        return refusal("private_stays", NOT_PRIVATE)
    return info.request
