"""A bench trial of a review task: its pull request, its first message and its tools.

The pull request comes from the task's made-up GitHub, and the run reads
it as a review of your own branch or of a fork's reads it.
"""

import copy
import json
from pathlib import Path
from typing import Any

from lamplighter.adapters import ScriptedReply
from lamplighter.app.bench_review import (
    TESTS_NOT_RUN,
    diff_snapshot,
    trial_pull,
)
from lamplighter.core import FORK_NOT_RUN
from lamplighter.ports import (
    USER_MESSAGE,
    ModelRequest,
    Snapshot,
    TextPart,
    review_rules,
    verdict_on_tests,
)
from tests.model_by_request import ModelByRequest
from tests.test_bench_coding_trial import results
from tests.test_bench_connectors import call
from tests.test_bench_trial import DONE, USAGE, Trial, playing, saved_events
from tests.workspace_kit import CODE_RULES

PULL = "made-up-shop/kiosk/7"
DIFF = (
    "diff --git a/src/prices.py b/src/prices.py\n"
    "--- a/src/prices.py\n"
    "+++ b/src/prices.py\n"
    "@@ -1,3 +1,3 @@\n"
    ' """Prices."""\n'
    "-def total(prices): return sum(prices)\n"
    "+def total(prices): return round(sum(prices), 2)\n"
    "@@ -9,2 +9,3 @@\n"
    " # The end.\n"
    "+# -- a line that starts like a header\n"
    "+--- and one more\n"
    "diff --git a/src/tax.py b/src/tax.py\n"
    "new file mode 100644\n"
    "--- /dev/null\n"
    "+++ b/src/tax.py\n"
    "@@ -0,0 +1,1 @@\n"
    "+RATE = 2\n"
    "diff --git a/src/old.py b/src/old.py\n"
    "deleted file mode 100644\n"
    "--- a/src/old.py\n"
    "+++ /dev/null\n"
    "@@ -1,2 +0,0 @@\n"
    "-A = 1\n"
    "-B = 2\n"
)
PULL_DATA: dict[str, Any] = {
    "number": 7,
    "title": "Round totals to cents",
    "body": "Rounds the total to cents.",
    "head": {"ref": "round-prices", "sha": "a1" * 20},
    "base": {"ref": "main", "sha": "b2" * 20},
}
GITHUB: dict[str, Any] = {
    "reads": {
        "pull_request_read": {
            "by": ["method", "owner", "repo", "pullNumber"],
            "answers": {f"get/{PULL}": PULL_DATA, f"get_diff/{PULL}": {"diff": DIFF}},
        }
    }
}
REVIEW_TASK = """\
[metadata]
group = "review"
drawn_from = "a made-up rule"
session = "review"
head_is_own = {own}
"""
ONE_PULL = "The task's made-up GitHub must hold exactly one pull request."
DRAFT = {"owner": "made-up-shop", "repo": "kiosk", "pullNumber": 7, "body": "Made up."}


def review_task(task: Path, own: bool, github: dict[str, Any] = GITHUB) -> None:
    (task / "task.toml").write_text(REVIEW_TASK.format(own=str(own).lower()))
    (task / "connectors").mkdir(exist_ok=True)
    (task / "connectors" / "github.json").write_text(json.dumps(github))


def review_trial(tmp_path: Path, own: bool) -> Trial:
    trial = Trial(tmp_path)
    review_task(trial.task, own)
    return trial


def user_texts(request: ModelRequest) -> list[str]:
    return [
        part.text
        for message in request.messages
        if message.role == "user"
        for part in message.parts
        if isinstance(part, TextPart)
    ]


def tools_of(model: ModelByRequest) -> set[str]:
    return {tool.name for tool in model.requests[0].tools}


def with_pull(**changes: Any) -> dict[str, Any]:
    github = copy.deepcopy(GITHUB)
    answers = github["reads"]["pull_request_read"]["answers"]
    answers.update(changes)
    return github


# The pull request.


def test_the_pull_request_is_read_with_its_commits_and_its_change(
    tmp_path: Path,
) -> None:
    review_task(tmp_path, own=True)
    pull = trial_pull(tmp_path)
    assert not isinstance(pull, str), pull
    assert (pull.ask.repo, pull.ask.pull, pull.ask.base_branch) == ("kiosk", 7, "main")
    assert (pull.github, pull.head, pull.base) == (
        "made-up-shop/kiosk",
        "a1" * 20,
        "b2" * 20,
    )
    assert pull.change.diff_text == DIFF


def test_each_file_of_the_diff_counts_the_lines_its_hunks_add_and_remove() -> None:
    change = diff_snapshot(DIFF)
    assert isinstance(change, Snapshot), change
    assert [(f.path, f.status, f.added, f.removed) for f in change.files] == [
        ("src/prices.py", "modified", 3, 1),
        ("src/tax.py", "added", 1, 0),
        ("src/old.py", "deleted", 0, 2),
    ]
    assert (change.added, change.removed) == (4, 3)


def test_a_file_with_no_hunk_is_named_by_its_diff_line() -> None:
    mode = "diff --git a/run.sh b/run.sh\nold mode 100644\nnew mode 100755\n"
    change = diff_snapshot(mode)
    assert isinstance(change, Snapshot), change
    assert [(f.path, f.added, f.removed) for f in change.files] == [("run.sh", 0, 0)]


def test_a_binary_file_in_the_diff_is_refused() -> None:
    # A review's first message names a binary's size, which a diff lacks.
    for shown in (
        "Binary files a/logo.png and b/logo.png differ\n",
        "GIT binary patch\n",
    ):
        binary = f"diff --git a/logo.png b/logo.png\n{shown}"
        assert (
            diff_snapshot(binary)
            == "The pull request's diff must change no binary file."
        )


def test_a_rename_in_the_diff_is_refused() -> None:
    # A copy's save shows it as two files, so the count would differ.
    renamed = (
        "diff --git a/a.py b/b.py\nsimilarity index 100%\n"
        "rename from a.py\nrename to b.py\n"
    )
    said = diff_snapshot(renamed)
    assert said == "The pull request's diff must show a rename as a delete and an add."


def test_a_pull_request_keyed_another_way_is_refused(tmp_path: Path) -> None:
    # The made-up server finds an answer by its arguments in `by`'s order.
    github = with_pull()
    github["reads"]["pull_request_read"]["by"] = [
        "owner",
        "repo",
        "pullNumber",
        "method",
    ]
    review_task(tmp_path, own=True, github=github)
    said = trial_pull(tmp_path)
    assert isinstance(said, str) and said.startswith(
        "The task's made-up GitHub must key"
    )


def test_a_diff_that_does_not_start_with_a_file_is_refused() -> None:
    assert isinstance(diff_snapshot(""), str)
    assert isinstance(diff_snapshot(f"Made-up words first.\n{DIFF}"), str)


def test_a_made_up_github_with_no_pull_request_or_two_is_refused(
    tmp_path: Path,
) -> None:
    second = {f"get/{PULL[:-1]}8": PULL_DATA, f"get_diff/{PULL[:-1]}8": {"diff": DIFF}}
    review_task(tmp_path, own=True, github={"reads": {}})
    said = trial_pull(tmp_path)
    assert isinstance(said, str) and said.startswith("The task's made-up GitHub has no")
    review_task(tmp_path, own=True, github=with_pull(**second))
    assert trial_pull(tmp_path) == ONE_PULL


def test_a_pull_request_with_no_base_commit_is_refused(tmp_path: Path) -> None:
    no_base = {**PULL_DATA, "base": {"ref": "main"}}
    review_task(tmp_path, own=True, github=with_pull(**{f"get/{PULL}": no_base}))
    said = trial_pull(tmp_path)
    assert isinstance(said, str) and "sha" in said


def test_a_pull_request_with_no_diff_is_refused(tmp_path: Path) -> None:
    github = with_pull()
    del github["reads"]["pull_request_read"]["answers"][f"get_diff/{PULL}"]
    review_task(tmp_path, own=True, github=github)
    assert (
        trial_pull(tmp_path)
        == "The task's made-up GitHub has no diff of its pull request."
    )


def test_the_tests_line_is_a_verdict_on_tests_that_did_not_run() -> None:
    change = diff_snapshot(DIFF)
    assert isinstance(change, Snapshot)
    verdict = verdict_on_tests(change, None, review_rules(CODE_RULES), ())
    assert f"Tests: {verdict.outcome}. {verdict.evidence[0].text}" == TESTS_NOT_RUN


# The trial.


def test_a_review_trial_starts_from_the_pull_request_after_the_instruction(
    tmp_path: Path,
) -> None:
    trial = review_trial(tmp_path, own=True)
    model = playing(DONE)
    record = trial.run(model)
    assert (record.gradable, record.run_reason) == (True, "done"), record
    texts = user_texts(model.requests[0])
    instruction = next(
        i for i, text in enumerate(texts) if "Fix the made-up file." in text
    )
    opening = next(
        i for i, text in enumerate(texts) if "[Pull request #7 of kiosk" in text
    )
    assert instruction < opening
    assert TESTS_NOT_RUN in texts[opening]
    assert "+def total(prices): return round(sum(prices), 2)" in texts[opening]
    assert "The change: 3 files, +4 -3." in texts[opening]


def test_a_review_trial_s_first_message_is_outside_text(tmp_path: Path) -> None:
    # The pull request is someone else's words, so the session is tainted
    # from its first message, as a review's is.
    trial = review_trial(tmp_path, own=True)
    trial.run(playing(DONE))
    saved = [e.payload for e in saved_events(trial) if e.type == USER_MESSAGE]
    assert [(str(each["text"])[:12], each["outside"]) for each in saved] == [
        ("Fix the made", False),
        ("[Pull reques", True),
    ]


def test_a_review_trial_reads_the_review_text(tmp_path: Path) -> None:
    trial = review_trial(tmp_path, own=True)
    model = playing(DONE)
    trial.run(model)
    system = model.requests[0].system
    assert any("You are reviewing pull request #7 of kiosk." in text for text in system)
    assert any("as pull request 7 of made-up-shop/kiosk." in text for text in system)


def test_a_review_trial_of_your_branch_lists_only_reads_and_its_review_rows(
    tmp_path: Path,
) -> None:
    trial = review_trial(tmp_path, own=True)
    model = playing(DONE)
    trial.run(model)
    tools = tools_of(model)
    assert {"read_file", "read_only_shell", "explore"} <= tools
    assert not {"shell", "write_file", "edit_file", "run_tests"} & tools
    # Of the made-up GitHub, only the reads of the pull request and the
    # rows of a review: no read of another repository's files.
    assert {name for name in tools if name.startswith("github__")} == {
        "github__pull_request_read",
        "github__review_draft",
        "github__review_comment",
        "github__review_submit",
    }


def test_a_review_trial_of_a_fork_s_branch_has_no_shell_and_no_tests_line(
    tmp_path: Path,
) -> None:
    trial = review_trial(tmp_path, own=False)
    model = playing(DONE)
    trial.run(model)
    assert not {"read_only_shell", "explore"} & tools_of(model)
    assert "read_file" in tools_of(model)
    assert any(FORK_NOT_RUN in text for text in user_texts(model.requests[0]))


def test_a_review_trial_s_draft_is_asked_and_the_bench_says_yes(
    tmp_path: Path,
) -> None:
    trial = review_trial(tmp_path, own=True)
    record = trial.run(playing(call("d1", "github__review_draft", DRAFT), DONE))
    assert record.gradable, record
    asked = [e.payload for e in saved_events(trial) if e.type == "approval_asked"]
    assert [each["rule_id"] for each in asked] == ["review_draft_asks"]
    answers = [
        e.payload["answer"]
        for e in saved_events(trial)
        if e.type == "approval_answered"
    ]
    assert answers == ["yes"]
    copied = json.loads((trial.work / ".connectors" / "github.json").read_text())
    assert [each["tool"] for each in copied["calls"]] == ["pull_request_review_write"]


def test_a_review_task_with_no_pull_request_stops_the_trial_as_the_bench_s(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    review_task(trial.task, own=True, github=with_pull())
    answers = json.loads((trial.task / "connectors" / "github.json").read_text())
    del answers["reads"]["pull_request_read"]["answers"][f"get/{PULL}"]
    (trial.task / "connectors" / "github.json").write_text(json.dumps(answers))
    record = trial.run(playing(DONE))
    assert (record.gradable, record.infra_reason) == (False, "harness_failure")
    assert record.run_detail == ONE_PULL


def test_what_a_review_trial_reads_shows_its_hidden_characters(
    tmp_path: Path,
) -> None:
    # The made-up GitHub writes its answers as JSON with every character
    # past ASCII escaped, so a file of the head is where one can hide.
    trial = review_trial(tmp_path, own=True)
    (trial.work / "prices.py").write_text("RATE = 2  # made up\u202e\n")
    model = playing(call("r1", "read_file", {"path": "prices.py"}), DONE)
    assert trial.run(model).gradable
    (result,) = results(model)
    assert "made up⟨U+202E⟩" in result
    assert "\u202e" not in result


def test_a_review_trial_s_reply_shows_its_hidden_characters(tmp_path: Path) -> None:
    trial = review_trial(tmp_path, own=True)
    hidden = ScriptedReply((TextPart(text="Fine.\u200b"),), "end", USAGE)
    assert trial.run(playing(hidden)).gradable
    # The model's own reply is kept as it came; the reply it gives is shown.
    (ready,) = [e.payload for e in saved_events(trial) if e.type == "reply_ready"]
    assert str(ready["text"]).startswith("Fine.⟨U+200B⟩\n\n")
