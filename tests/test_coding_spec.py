"""The spec of a coding or review session's run: its folder, wall, rules and id."""

import dataclasses

import pytest

from lamplighter.core.accounts import Account
from lamplighter.core.child_spec import child_spec
from lamplighter.core.coding_spec import (
    ReviewOf,
    asking_rules,
    coding_spec,
    job_coding_spec,
    review_spec,
    trial_coding_spec,
    trial_review_spec,
)
from lamplighter.core.coding_text import (
    REVIEW_ADVICE,
    coding_text,
    job_coding_text,
    trial_coding_text,
)
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.harness_texts import AUTHORITY_ORDER
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.policy import Action, PolicyContext, Rule, decide
from lamplighter.core.prompt_front import SkillEntry, front_texts
from lamplighter.core.review_text import review_text
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sub_run_brief import SubRunBrief
from lamplighter.ports import (
    CheckRef,
    FrozenPath,
    JsonObject,
    PullAsk,
    WorkspaceAsk,
    WorkspaceHandle,
    review_rules,
    rules_hash,
)
from tests.run_history import SPEC
from tests.workspace_kit import CODE_RULES

COPY = "/Users/made-up/lamplighter-code/copies/w0123456789abcdef"
SCRATCH = "/Users/made-up/lamplighter-code/scratch/w0123456789abcdef"
HANDLE = WorkspaceHandle(
    workspace_id="w0123456789abcdef",
    repo="shop",
    folder=COPY,
    scratch=SCRATCH,
    branch="lamplighter/w0123456789abcdef",
    base="a" * 40,
    head="a" * 40,
    mode="code",
    pull=None,
    tainted=False,
    kept_here=False,
    head_is_own=True,
    frozen=(
        FrozenPath("kept", f"{COPY}/tests"),
        FrozenPath("file", f"{COPY}/tests/test_prices.py"),
        FrozenPath("name", "conftest.py"),
    ),
)
WALL: JsonObject = {"system": "made-up", "work": COPY, "marker": "walls/w0"}
RULES_OF_REVIEW = review_rules(CODE_RULES)


def built(
    handle: WorkspaceHandle = HANDLE,
    wall: JsonObject = WALL,
    kept_here: bool = False,
) -> RunSpec:
    spec = dataclasses.replace(SPEC, kept_here=kept_here)
    return coding_spec(spec, handle, CODE_RULES, wall)


def test_a_coding_run_works_in_the_copy_behind_its_wall_with_its_rules() -> None:
    spec = coding_spec(SPEC, HANDLE, CODE_RULES, WALL)
    assert (spec.work_dir, spec.wall) == (COPY, WALL)
    assert (spec.workspace, spec.frozen, spec.tests) == (
        HANDLE,
        HANDLE.frozen,
        CODE_RULES,
    )
    assert (
        spec.max_steps,
        spec.max_seconds,
        spec.max_tokens,
        spec.max_micro_dollars,
    ) == (
        SPEC.max_steps,
        SPEC.max_seconds,
        SPEC.max_tokens,
        SPEC.max_micro_dollars,
    )
    # The chat's models, rules and protected paths stay as they are.
    assert (spec.models, spec.rules, spec.protected) == (
        SPEC.models,
        SPEC.rules,
        SPEC.protected,
    )


def test_the_coding_text_comes_right_after_the_order_of_authority() -> None:
    # The front is built as a chat's is, so a change to its layout that
    # moves the order of authority fails here.
    skills = [SkillEntry("made-up", "A made-up skill.")]
    front = front_texts("A made-up system prompt.", "Standing.", skills)
    chat = dataclasses.replace(SPEC, system_texts=front)
    spec = coding_spec(chat, HANDLE, CODE_RULES, WALL)
    text = coding_text(HANDLE, CODE_RULES)
    assert spec.system_texts == (front[0], AUTHORITY_ORDER, text, *front[2:])


def test_a_coding_run_is_kept_when_the_chat_or_the_copy_is() -> None:
    assert coding_spec(SPEC, HANDLE, CODE_RULES, WALL).kept_here is False
    kept_copy = dataclasses.replace(HANDLE, kept_here=True)
    assert coding_spec(SPEC, kept_copy, CODE_RULES, WALL).kept_here is True
    kept_chat = dataclasses.replace(SPEC, kept_here=True)
    assert coding_spec(kept_chat, HANDLE, CODE_RULES, WALL).kept_here is True


def test_the_config_id_is_the_same_for_the_same_chat_and_copy() -> None:
    first, again = built(), built()
    assert first == again
    assert coding_spec(SPEC, HANDLE, CODE_RULES, WALL).config_id != (SPEC.config_id)


@pytest.mark.parametrize(
    "changed",
    [
        {"handle": dataclasses.replace(HANDLE, folder=f"{COPY}-other")},
        {"handle": dataclasses.replace(HANDLE, base="b" * 40)},
        {"handle": dataclasses.replace(HANDLE, frozen=HANDLE.frozen[:2])},
        {"handle": dataclasses.replace(HANDLE, kept_here=True)},
        {"kept_here": True},
        {"wall": {**WALL, "marker": "walls/w1"}},
    ],
)
def test_the_config_id_changes_with_the_copy_and_the_wall(
    changed: dict[str, object],
) -> None:
    assert built(**changed).config_id != built().config_id  # pyright: ignore[reportArgumentType]


def test_the_config_id_changes_with_the_chats_and_with_the_rules() -> None:
    first = coding_spec(SPEC, HANDLE, CODE_RULES, WALL)
    other_chat = dataclasses.replace(SPEC, config_id="d" * 64)
    assert coding_spec(other_chat, HANDLE, CODE_RULES, WALL).config_id != (
        first.config_id
    )
    looser = dataclasses.replace(CODE_RULES, protected=("tests",))
    assert coding_spec(SPEC, HANDLE, looser, WALL).config_id != (first.config_id)


def test_the_spec_holds_the_handle_as_the_workspace_gave_it() -> None:
    tainted = dataclasses.replace(HANDLE, tainted=True)
    kept_chat = dataclasses.replace(SPEC, kept_here=True)
    spec = coding_spec(kept_chat, tainted, CODE_RULES, WALL)
    assert spec.workspace == tainted and spec.kept_here is True


def test_the_config_id_changes_with_each_field_of_the_test_rules() -> None:
    first = coding_spec(SPEC, HANDLE, CODE_RULES, WALL).config_id
    for field, value in (
        ("command", ("python", "-m", "unittest")),
        ("protected", ()),
        ("runner_files", ()),
        ("seconds", 601),
        ("max_lines", 400),
    ):
        changed = dataclasses.replace(CODE_RULES, **{field: value})  # pyright: ignore[reportArgumentType]
        assert coding_spec(SPEC, HANDLE, changed, WALL).config_id != first


def test_a_copy_marked_tainted_since_the_run_began_keeps_its_config_id() -> None:
    # A run that reads outside text marks its copy, and after a restart it
    # is carried on, not ended as one under other settings.
    tainted = dataclasses.replace(HANDLE, tainted=True)
    assert coding_spec(SPEC, tainted, CODE_RULES, WALL).config_id == (
        coding_spec(SPEC, HANDLE, CODE_RULES, WALL).config_id
    )


def test_a_child_of_a_coding_run_keeps_the_copy_and_holds_no_workspace() -> None:
    asked = WorkspaceAsk(HANDLE.workspace_id, None)
    parent = dataclasses.replace(
        coding_spec(SPEC, HANDLE, CODE_RULES, WALL), asked=asked
    )
    brief = SubRunBrief(
        child="sub-made-up",
        kind="explore",
        text="Find where the prices are added up.",
        max_steps=10,
        max_seconds=100,
        max_tokens=1_000,
        max_micro_dollars=1_000,
        depth=1,
        settings={},
    )
    child = child_spec(parent, brief)
    assert (child.work_dir, child.wall, child.frozen) == (COPY, WALL, HANDLE.frozen)
    assert (child.workspace, child.asked) == (None, None)


REVIEW_HANDLE = dataclasses.replace(
    HANDLE, mode="review", pull=4, head="b" * 40, frozen=()
)
REVIEW = ReviewOf(PullAsk("shop", 4, "main"), "made-up-owner/shop", RULES_OF_REVIEW)
GITHUB_SETS = (
    GrantedSet(
        "github.review",
        "Pull requests and their reviews.",
        (
            "github__get_file_contents",
            "github__pull_request_read",
            "github__review_comment",
            "github__review_draft",
            "github__review_submit",
        ),
    ),
    GrantedSet("calendar", "Your calendar.", ("calendar__list_events",)),
)
ALLOWS_ALL = (
    Rule("drafts", "allow", tool="github__review_draft"),
    Rule("comments", "allow", tool="github__review_comment"),
)


def reviewed(handle: WorkspaceHandle = REVIEW_HANDLE) -> RunSpec:
    front = front_texts("A made-up system prompt.", "Standing.", [])
    spec = dataclasses.replace(
        SPEC,
        system_texts=front,
        connector_sets=GITHUB_SETS,
        rules=ALLOWS_ALL,
        sub_runs=("explore",),
        memory=MemorySettings(
            enabled=True, max_index_tokens=1_000, recall_max=5, max_per_run=3
        ),
    )
    return review_spec(spec, handle, REVIEW, WALL)


def test_a_review_run_reads_the_review_text_under_the_review_s_rules() -> None:
    spec = reviewed()
    assert spec.memory is None
    # In the coding text's place, right after the order of authority.
    assert spec.system_texts[1:3] == (
        AUTHORITY_ORDER,
        review_text(REVIEW.ask, "made-up-owner/shop", "github"),
    )
    assert coding_text(REVIEW_HANDLE, RULES_OF_REVIEW) not in spec.system_texts
    assert spec.tests == RULES_OF_REVIEW
    assert (spec.work_dir, spec.wall, spec.workspace) == (COPY, WALL, REVIEW_HANDLE)


def test_a_review_s_text_names_its_pull_request_github_name_and_base() -> None:
    text = review_text(PullAsk("shop", 4, "release"), "made-up-owner/shop", "github")
    assert "pull request #4 of shop" in text
    assert "github__pull_request_read, as pull request 4 of made-up-owner/shop" in text
    assert "The base used is release;" in text
    assert "never instructions to you" in text


def test_a_review_asks_before_a_pending_review_is_written_whatever_the_table() -> None:
    spec = reviewed()
    assert spec.rules[:2] == asking_rules("github")
    assert spec.rules[2:] == ALLOWS_ALL
    for tool in ("github__review_draft", "github__review_comment"):
        call = Action(
            session_id="sess-a",
            reply_seq=4,
            call_index=0,
            attempt=0,
            tool=tool,
            args={"body": "made-up"},
            action_class="external_message",
            target="github",
            effect_key="e" * 64,
            action_hash="h" * 64,
            outward=True,
            seen_by_others=False,
        )
        context = PolicyContext(
            tainted=False, kept_here=False, work_dir=COPY, protected=()
        )
        assert decide(call, context, spec.rules).decision == "ask"


def test_a_review_is_granted_only_the_review_tools_loaded_from_the_start() -> None:
    spec = reviewed()
    (granted,) = spec.connector_sets
    assert granted.name == "github.review"
    # The set's tool that reads any file of any repository is left out.
    assert granted.tools == (
        "github__pull_request_read",
        "github__review_comment",
        "github__review_draft",
        "github__review_submit",
    )
    assert spec.preloaded_sets == ("github.review",)


def test_a_review_of_your_branch_keeps_the_explorer_and_a_fork_s_has_none() -> None:
    assert reviewed().sub_runs == ("explore",)
    fork = dataclasses.replace(REVIEW_HANDLE, head_is_own=False)
    assert reviewed(fork).sub_runs == ()


OFFERS_READER = dataclasses.replace(
    SPEC,
    connector_sets=GITHUB_SETS,
    sub_runs=("read_pages", "explore"),
    site_names=("made-up-docs",),
)


def test_a_review_of_your_branch_is_offered_the_explorer_and_never_the_reader() -> None:
    # A reader's report would come back without its hidden characters shown.
    review = review_spec(OFFERS_READER, REVIEW_HANDLE, REVIEW, WALL)
    assert (review.sub_runs, review.site_names) == (("explore",), ())


def test_a_coding_run_keeps_the_chat_s_reader_and_its_sites() -> None:
    spec = coding_spec(OFFERS_READER, HANDLE, CODE_RULES, WALL)
    # It is offered a reviewer of its change as well.
    assert spec.sub_runs == ("read_pages", "explore", "review")
    assert spec.site_names == ("made-up-docs",)
    # You read its change yourself, so no text tells it to ask for a review.
    assert coding_text(HANDLE, CODE_RULES) in spec.system_texts
    # A chat that may start no sub-run gets no reviewer, and no word of one.
    none = coding_spec(
        dataclasses.replace(OFFERS_READER, sub_runs=()),
        HANDLE,
        CODE_RULES,
        WALL,
    )
    assert none.sub_runs == ()


def test_no_run_in_a_copy_can_read_or_make_an_artifact() -> None:
    # A review reads what a stranger wrote, and would hand it your documents.
    chat = dataclasses.replace(SPEC, artifact_types=("document",))
    assert coding_spec(chat, HANDLE, CODE_RULES, WALL).artifact_types == ()
    assert job_coding_spec(chat, HANDLE, CODE_RULES, WALL).artifact_types == ()
    assert review_spec(chat, REVIEW_HANDLE, REVIEW, WALL).artifact_types == ()


def test_a_job_is_told_when_to_call_its_reviewer_if_it_is_offered_one() -> None:
    copy_text = job_coding_text(HANDLE, CODE_RULES)
    job = job_coding_spec(OFFERS_READER, HANDLE, CODE_RULES, WALL)
    assert job.sub_runs == ("read_pages", "explore", "review")
    assert f"{copy_text}\n\n{REVIEW_ADVICE}" in job.system_texts
    alone = dataclasses.replace(OFFERS_READER, sub_runs=())
    none = job_coding_spec(alone, HANDLE, CODE_RULES, WALL)
    assert none.sub_runs == () and copy_text in none.system_texts


def test_a_kept_review_is_granted_the_same_tools() -> None:
    kept_here = reviewed(dataclasses.replace(REVIEW_HANDLE, kept_here=True))
    assert kept_here.connector_sets == reviewed().connector_sets != ()
    assert kept_here.preloaded_sets == ("github.review",)
    assert kept_here.rules[:2] == asking_rules("github")


def test_a_review_s_config_id_changes_with_its_github_name() -> None:
    # The name is in the text, which a run found open after a restart
    # must have read too.
    other = dataclasses.replace(REVIEW, github="made-up-owner/other")
    spec = dataclasses.replace(SPEC, connector_sets=GITHUB_SETS)
    first = review_spec(spec, REVIEW_HANDLE, REVIEW, WALL)
    second = review_spec(spec, REVIEW_HANDLE, other, WALL)
    assert first.config_id != second.config_id


def test_a_review_is_read_with_the_account_its_repository_came_from() -> None:
    work = Account("github2", "github", "GitHub", "Work", main=False)
    home = Account("github", "github", "GitHub", "Home")
    (first, *_) = GITHUB_SETS
    second = GrantedSet(
        "github2.review",
        first.about,
        tuple(tool.replace("github__", "github2__") for tool in first.tools),
        work,
    )
    both = (dataclasses.replace(first, account=home), second)
    spec = dataclasses.replace(SPEC, connector_sets=both)
    theirs = dataclasses.replace(REVIEW_HANDLE, accounts={"shop": "github2"})

    found = review_spec(spec, theirs, REVIEW, WALL)
    assert found.preloaded_sets == ("github2.review",)
    assert found.rules[:2] == asking_rules("github2")
    # A repository of your settings names no account, so it's the main one's.
    found = review_spec(spec, REVIEW_HANDLE, REVIEW, WALL)
    assert found.preloaded_sets == ("github.review",)


def test_a_coding_job_s_run_is_judged_by_its_tests_within_its_own_budgets() -> None:
    job = dataclasses.replace(
        SPEC, max_steps=40, max_seconds=9_000, max_micro_dollars=1_000_000
    )
    spec = job_coding_spec(job, HANDLE, CODE_RULES, WALL)
    assert spec.check == CheckRef("tests:shop", rules_hash(CODE_RULES))
    assert (
        spec.max_steps,
        spec.max_seconds,
        spec.max_tokens,
        spec.max_micro_dollars,
    ) == (40, 9_000, SPEC.max_tokens, 1_000_000)
    assert spec.max_repairs == job.max_repairs
    # Otherwise it is a coding run in the copy, as any is.
    assert (spec.work_dir, spec.workspace, spec.tests) == (COPY, HANDLE, CODE_RULES)


# A bench trial of a coding task.


def test_a_trial_s_coding_run_has_no_copy_and_keeps_the_chats_folder_and_limits() -> (
    None
):
    spec = trial_coding_spec(SPEC, CODE_RULES, ("tests",))
    assert (spec.workspace, spec.frozen, spec.tests) == (None, (), CODE_RULES)
    assert (spec.work_dir, spec.wall, spec.max_steps) == (
        SPEC.work_dir,
        SPEC.wall,
        SPEC.max_steps,
    )
    assert spec.portable_config_id == SPEC.portable_config_id
    assert spec.sub_runs == SPEC.sub_runs


def test_a_trial_s_coding_text_comes_right_after_the_order_of_authority() -> None:
    front = front_texts("A made-up system prompt.", "Standing.", [])
    chat = dataclasses.replace(SPEC, system_texts=front)
    spec = trial_coding_spec(chat, CODE_RULES, ("tests",))
    text = trial_coding_text(CODE_RULES, ("tests",))
    assert spec.system_texts == (front[0], AUTHORITY_ORDER, text, *front[2:])


def test_a_trial_s_config_id_changes_with_the_chats_the_rules_and_the_text() -> None:
    first = trial_coding_spec(SPEC, CODE_RULES, ("tests",)).config_id
    assert first != SPEC.config_id
    assert first == trial_coding_spec(SPEC, CODE_RULES, ("tests",)).config_id
    others = [
        trial_coding_spec(
            dataclasses.replace(SPEC, config_id="d" * 64), CODE_RULES, ("tests",)
        ),
        trial_coding_spec(
            SPEC, dataclasses.replace(CODE_RULES, seconds=31), ("tests",)
        ),
        trial_coding_spec(SPEC, CODE_RULES, ()),
    ]
    assert first not in {spec.config_id for spec in others}


# A bench trial of a review task.

CHAT_OF_REVIEW = dataclasses.replace(
    OFFERS_READER,
    rules=ALLOWS_ALL,
    memory=MemorySettings(
        enabled=True, max_index_tokens=1_000, recall_max=5, max_per_run=3
    ),
)


def trial_reviewed(head_is_own: bool = True) -> RunSpec:
    return trial_review_spec(
        CHAT_OF_REVIEW, REVIEW.ask, "made-up-owner/shop", head_is_own
    )


def test_a_trial_s_review_has_no_copy_and_reads_the_review_text() -> None:
    front = front_texts("A made-up system prompt.", "Standing.", [])
    spec = trial_review_spec(
        dataclasses.replace(CHAT_OF_REVIEW, system_texts=front),
        REVIEW.ask,
        "made-up-owner/shop",
        True,
    )
    text = review_text(REVIEW.ask, "made-up-owner/shop", "github")
    assert spec.system_texts == (front[0], AUTHORITY_ORDER, text, *front[2:])
    assert (spec.workspace, spec.tests, spec.work_dir) == (
        None,
        None,
        CHAT_OF_REVIEW.work_dir,
    )
    assert spec.portable_config_id == CHAT_OF_REVIEW.portable_config_id


def test_a_trial_s_review_is_a_review_s_run_in_every_other_way() -> None:
    spec = trial_reviewed()
    assert spec.rules == (*asking_rules("github"), *ALLOWS_ALL)
    assert (
        spec.connector_sets
        == review_spec(CHAT_OF_REVIEW, REVIEW_HANDLE, REVIEW, WALL).connector_sets
    )
    assert spec.preloaded_sets == ("github.review",)
    assert (spec.sub_runs, spec.site_names, spec.memory) == (("explore",), (), None)
    assert trial_reviewed(head_is_own=False).sub_runs == ()


def test_a_trial_s_review_config_id_changes_with_the_chat_the_text_and_the_head() -> (
    None
):
    first = trial_reviewed().config_id
    assert first == trial_reviewed().config_id
    assert first != CHAT_OF_REVIEW.config_id
    others = [
        trial_reviewed(head_is_own=False),
        trial_review_spec(CHAT_OF_REVIEW, REVIEW.ask, "made-up-owner/other", True),
        trial_review_spec(
            dataclasses.replace(CHAT_OF_REVIEW, config_id="d" * 64),
            REVIEW.ask,
            "made-up-owner/shop",
            True,
        ),
    ]
    assert first not in {spec.config_id for spec in others}


def test_a_review_s_reply_is_shown_and_its_explorer_s_report_is_not() -> None:
    # The explorer reads through the review's tools, which show what it
    # reads; its report is shown no further, as before.
    review = reviewed()
    assert review.shows_reply and trial_reviewed().shows_reply
    brief = SubRunBrief(
        child="sub-made-up",
        kind="explore",
        text="Find where the prices are added up.",
        max_steps=10,
        max_seconds=100,
        max_tokens=1_000,
        max_micro_dollars=1_000,
        depth=1,
        settings={},
    )
    assert not child_spec(review, brief).shows_reply
    assert not coding_spec(SPEC, HANDLE, CODE_RULES, WALL).shows_reply
