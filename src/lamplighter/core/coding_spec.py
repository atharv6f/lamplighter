"""Builds the spec of a coding or a review session's run in its copy."""

import dataclasses
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.coding_text import (
    REVIEW_ADVICE,
    coding_text,
    job_coding_text,
    trial_coding_text,
)
from lamplighter.core.connector_grant import narrowed_sets
from lamplighter.core.policy import Rule
from lamplighter.core.review_text import PULL_REQUEST_READ, review_text
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sub_run_kinds import EXPLORE, REVIEW
from lamplighter.ports import (
    CheckRef,
    JsonObject,
    PullAsk,
    TestRules,
    WorkspaceHandle,
    check_id_of_tests,
    rules_hash,
    saved_json,
)


@dataclass(frozen=True, slots=True)
class CodingLimits:
    """A coding run's four limits, which take the place of `[run]`'s.

    Model calls, seconds of model and tool calls, tokens, and millionths
    of a dollar, as the `[code]` table gives them.
    """

    max_steps: int
    max_seconds: int
    max_tokens: int
    max_micro_dollars: int


@dataclass(frozen=True, slots=True)
class ReviewOf:
    """What a review's run is about: its pull request, GitHub name and test rules.

    `ask` names the pull request, `github` its repository as your GitHub
    connector names it, `owner/name`, and `rules` are the review's test
    rules.
    """

    ask: PullAsk
    github: str
    rules: TestRules


# The system prompt and the order of authority, as `front_texts` puts them.
_FIRST_TEXTS = 2
# The connector tools a review may use: it reads the pull request, and
# writes, comments on and submits a review of it. The copy holds the
# files, so no tool that reads a repository's files, which could read any
# repository the sign-in reaches.
REVIEW_TOOLS = (
    PULL_REQUEST_READ,
    "github__review_draft",
    "github__review_comment",
    "github__review_submit",
)
# A pending review is shown only to its author, but GitHub keeps one per
# person and pull request: your own next "Submit review" publishes it.
ASKING_RULES = (
    Rule("review_draft_asks", "ask", tool="github__review_draft"),
    Rule("review_comment_asks", "ask", tool="github__review_comment"),
)


def coding_spec(
    spec: RunSpec,
    handle: WorkspaceHandle,
    rules: TestRules,
    limits: CodingLimits,
    wall: JsonObject,
) -> RunSpec:
    """Give the spec of a chat's run in the copy a handle names. Pure.

    The run works in the copy, behind `wall`, the copy's executor's record
    of its wall, with the copy's frozen set and the repository's test
    rules. It is private when the chat's spec or the copy is, keeps
    `[code]`'s limits, and reads a text about its copy right after the
    order of authority. Its config id is worked out from the chat's and
    from all of these and that text, so a coding run found open after a
    restart is carried on only in the same copy under the same rules. Its
    portable config id stays the chat's: `[code]` is a setting of this
    Mac, as the work folder is, so it is in the full id alone. A run that
    may start sub-runs is offered a reviewer of its change as well.
    """
    text = coding_text(handle, rules)
    return _with_reviewer(_in_copy(spec, handle, rules, limits, wall, text))


def _with_reviewer(copy: RunSpec) -> RunSpec:
    if not copy.sub_runs:
        return copy
    return dataclasses.replace(copy, sub_runs=(*copy.sub_runs, REVIEW))


def job_coding_spec(
    spec: RunSpec,
    handle: WorkspaceHandle,
    rules: TestRules,
    limits: CodingLimits,
    wall: JsonObject,
) -> RunSpec:
    """Give the spec of a coding job's run in its copy. Pure.

    It is a coding run's, as `coding_spec` gives it, with the job's own
    budgets where they are lower than `[code]`'s, and it is judged by the
    repository's tests, under the rules' hash of now. `spec` is the job's,
    which keeps the job's repairs. Its text also asks for the notes the
    job's next run reads, and says when to call the reviewer.
    """
    own = CodingLimits(
        max_steps=min(spec.max_steps, limits.max_steps),
        max_seconds=min(spec.max_seconds, limits.max_seconds),
        max_tokens=limits.max_tokens,
        max_micro_dollars=min(spec.max_micro_dollars, limits.max_micro_dollars),
    )
    check = CheckRef(check_id_of_tests(rules.repo), rules_hash(rules))
    text = job_coding_text(handle, rules)
    if spec.sub_runs:
        text = f"{text}\n\n{REVIEW_ADVICE}"
    copy = _with_reviewer(_in_copy(spec, handle, rules, own, wall, text))
    return dataclasses.replace(copy, check=check)


def trial_coding_spec(
    spec: RunSpec, rules: TestRules, open_folders: Sequence[str]
) -> RunSpec:
    """Give the spec of a bench trial's run of a coding task. Pure.

    The trial's container is its copy, so the run has no workspace: no
    save, no mark, and no reviewer, which reads a saved change. It reads
    the trial's coding text right after the order of authority, and it
    carries the task's test rules, as a coding run's spec does; with no
    saved copy, its reply's footer names none. Its config id is
    worked out from the chat's and from the rules and that text; its
    portable id stays the chat's, as a coding run's does, so the run set
    planned on the config takes its trials. `open_folders` are the
    protected folders the work folder had at the trial's start.
    """
    text = trial_coding_text(rules, open_folders)
    hashed = saved_json({"coding": spec.config_id, "tests": rules, "text": text})
    return dataclasses.replace(
        spec,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        system_texts=_with_copy_text(spec.system_texts, text),
        tests=rules,
    )


def review_spec(
    spec: RunSpec,
    handle: WorkspaceHandle,
    review: ReviewOf,
    limits: CodingLimits,
    wall: JsonObject,
) -> RunSpec:
    """Give the spec of a run in a review's copy. Pure.

    It is a coding run's, as `coding_spec` gives it, under the review's
    test rules and with the review text in place of the coding text. Then:

    - its rules start with two that ask before a pending review is written
      or commented on, which a later "Submit review" of yours in the
      browser would publish with your own;
    - of your connectors it is granted only the four review tools, loaded
      from the start, and never one that reads any other repository;
    - a fork's branch is offered no sub-run, since a child would have the
      shell, which can run the fork's code;
    - your own branch is offered only the explorer, never the page reader:
      what a reader brings back is not shown with its hidden characters,
      and a review only reads and shows them;
    - it has no memory: it neither recalls your facts nor proposes any,
      since all it reads was written by someone else.
    """
    text = review_text(review.ask, review.github)
    copy = _in_copy(spec, handle, review.rules, limits, wall, text)
    return _reviewing(copy, spec, handle.head_is_own)


def trial_review_spec(
    spec: RunSpec, review: PullAsk, github: str, head_is_own: bool
) -> RunSpec:
    """Give the spec of a bench trial's run of a review task. Pure.

    The trial's container holds the head, so the run has no workspace, as
    a coding trial's has none, and it keeps the chat's work folder, limits
    and no test rules, as a coding trial keeps the chat's folder and
    limits. It reads the review text right after the order of authority,
    and has a review's rules, grant, sub-runs and shown reply. Its config
    id is worked out from the chat's, that text and whose head it is; its
    portable id stays the chat's.
    """
    text = review_text(review, github)
    hashed = saved_json(
        {"reviewing": spec.config_id, "text": text, "head_is_own": head_is_own}
    )
    reading = dataclasses.replace(
        spec,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        system_texts=_with_copy_text(spec.system_texts, text),
    )
    return _reviewing(reading, spec, head_is_own)


def _reviewing(reading: RunSpec, chat: RunSpec, head_is_own: bool) -> RunSpec:
    # What makes a run that reads a pull request a review's, taken from the
    # chat's own rules, connector sets and sub-runs.
    granted = narrowed_sets(chat.connector_sets, REVIEW_TOOLS)
    explorer = tuple(kind for kind in chat.sub_runs if kind == EXPLORE)
    return dataclasses.replace(
        reading,
        rules=(*ASKING_RULES, *chat.rules),
        connector_sets=granted,
        preloaded_sets=tuple(each.name for each in granted),
        sub_runs=explorer if head_is_own else (),
        site_names=(),
        memory=None,
        shows_reply=True,
    )


def _in_copy(
    spec: RunSpec,
    handle: WorkspaceHandle,
    rules: TestRules,
    limits: CodingLimits,
    wall: JsonObject,
    text: str,
) -> RunSpec:
    private = spec.private or handle.private
    # The taint mark is left out: a run that reads outside text marks its
    # copy, and its own config must not change for that.
    copy = dataclasses.replace(handle, tainted=False, private=private)
    hashed = saved_json(
        {
            "coding": spec.config_id,
            "workspace": copy,
            "tests": rules,
            "limits": limits,
            "wall": wall,
            # The text is built from settings too, as a review's GitHub
            # name, so a run is carried on only under the same text.
            "text": text,
        }
    )
    return dataclasses.replace(
        spec,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        private=private,
        system_texts=_with_copy_text(spec.system_texts, text),
        work_dir=handle.folder,
        wall=wall,
        workspace=handle,
        frozen=handle.frozen,
        tests=rules,
        max_steps=limits.max_steps,
        max_seconds=limits.max_seconds,
        max_tokens=limits.max_tokens,
        max_micro_dollars=limits.max_micro_dollars,
    )


def _with_copy_text(texts: tuple[str, ...], text: str) -> tuple[str, ...]:
    # The front's texts start with the system prompt and the order of
    # authority, and the text about the copy, the coding or the review
    # text, comes right after them, before your standing instructions and
    # the skills.
    return (*texts[:_FIRST_TEXTS], text, *texts[_FIRST_TEXTS:])
