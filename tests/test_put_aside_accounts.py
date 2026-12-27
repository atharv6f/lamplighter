"""A change put aside keeps the account it was going to."""

from dataclasses import replace

from lamplighter.core.account_picks import ACCOUNT_PICKED, pick_of
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.policy import Rule
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.run_spec import RunSpec
from tests.job_life_kit import JobLife, ends, says
from tests.question_kit import asks as calls
from tests.test_account_step import BOTH, HOME, OPEN, WORK, TwoMailboxes, asks, spec_of

FREE = ("open_gmail", "gmail__find", "gmail2__find", "end_job")
RULES = tuple(
    Rule(f"free-{place}", "allow", tool=tool)
    for place, tool in enumerate(
        ("open_gmail", "gmail__find", "gmail2__find", "end_job")
    )
) + (
    Rule("drafts", "ask", tool="gmail__draft"),
    Rule("work-drafts", "ask", tool="gmail2__draft"),
)
SPEC: RunSpec = replace(BOTH, rules=RULES, approval_ms=86_400_000)


def test_the_follow_up_asks_about_the_same_account_and_writes_there() -> None:
    boxes = TwoMailboxes()
    job = JobLife(tools=lambda _clock: boxes, spec=SPEC)
    row = job.run(
        calls(OPEN),
        calls(asks("find", {}, "Work")),
        calls(asks("draft", {"threadId": "mail-in-gmail2"}, call_id="c2")),
        ends(),
        says("A draft waits for your yes."),
    )
    looked = [name for name, _arguments in boxes.done]
    assert "gmail2__draft" not in looked and "gmail__draft" not in looked
    # You gave the account another name since.
    named = spec_of(HOME, replace(WORK, name="Studio"))
    job.turn(row, follow_up_spec(job_run_spec(replace(named, rules=RULES))))
    (asked,) = [e for e in job.events(row) if e.type == "approval_asked"]
    assert "In Gmail: Studio (sam@halyard.example)" in str(asked.payload["summary"])
    picked = [pick_of(e) for e in job.events(row) if e.type == ACCOUNT_PICKED]
    first, again = picked[-2:]
    assert (again.account, again.rule) == (first.account, first.rule)
    assert again.call_id == asked.payload["call_id"] != first.call_id
    job.answer(row, "yes", follow_up_spec(job_run_spec(SPEC)), says("Drafted."))
    assert [name for name, _ in boxes.done if "draft" in name] == ["gmail2__draft"]
