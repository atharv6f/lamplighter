"""The crash table on the running service: a kill before and after every write.

Each scenario of the chat path's table runs here on the whole service,
over Telegram: your message waits on Telegram, the service takes it, runs
the tool call, asks for your yes when the policy says so, and shows its
reply, and the world stops it politely once all is done. The service's own
scenarios add an update given twice, a long reply, `/new`, a compaction, a
stop and a polite stop part way. The default run plays each scenario with
no kill, checks it, and checks that its writes reach every cell on a tool
call's path and every point the scenario is for. Under `sim`, each write of each
calm run is killed in turn on each side, a new process starts 11 minutes
later and carries on, and the checker reads what is left. Under `crash`,
each process after such a kill is killed again at each of its writes.
`--part i/n` keeps the cells whose place is i modulo n.
"""

import asyncio
import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from lamplighter.app.config_record import read_draft
from lamplighter.app.owner import Owner, read_owner
from lamplighter.app.service import EXIT_LEFT_SAFE_MODE
from lamplighter.core.button_answers import TYPED_NOTICE
from lamplighter.core.event_types import MODE_CHANGED, NOTICE_SAVED, SESSION_MOVED
from lamplighter.core.policy import MODE_READ_ONLY
from lamplighter.core.undo_plan import UNDO_TOOL
from lamplighter.ports import (
    Effect,
    Event,
    Failure,
    JsonObject,
    RolloutRow,
    config_record_id,
    rollout_state,
    service_session_id,
    session_id_for,
    side_log_id,
    told_text,
)
from tests.config_kit import SKILL
from tests.crash_points import PATH_POINTS, SERVICE_POINTS
from tests.crash_table.cells import SIDES, Cell, cells_of, in_order, in_part
from tests.faults.hook import Point
from tests.invariants import Saved, deleted_gone, of, problems
from tests.real_folder import snapshot
from tests.saved_jobs_kit import jobs_saved
from tests.service_kit import ZONE
from tests.service_table.jobs_by_link import JobsAtEnd
from tests.service_table.owed_skill import SKILL_NAME
from tests.service_table.rollout_play import rollout_wrong, written_wrong
from tests.service_table.scenarios import (
    ASKED_AGAIN,
    CHECK_FINDS,
    CODING,
    DELETED,
    DELETED_BESIDE_A_JOB,
    EMPTIED,
    JOB_ON_TIME,
    JOB_READS,
    KEPT_JOB_REFUSED,
    LONG_RUN,
    MAIL_PAST_THE_CAP,
    MOVED,
    NEW_SESSION,
    NOTES,
    NOTICE_IN_SAFE_MODE,
    NOTICE_SHOWN,
    NOTICE_TOLD,
    PERMISSION_SET,
    RACED,
    RE_RUN_FROM_A_STEP,
    REPAIR_CAPPED,
    REPAIRED,
    RESUMED,
    SCENARIOS,
    SPENT_FOR_THE_DAY,
    SPENT_FOR_THE_RUN,
    STARTED_BY_MAIL,
    TIGHTENED,
    TWICE_AND_LONG,
    TYPED_YES,
    UNDONE_AT_THE_TERMINAL,
    WAKE_TESTED,
    WOKEN_BY_A_PAGE,
    YOUR_CHAT,
    ServiceScenario,
)
from tests.service_table.scripted_place import NAME, PLACES, PlaceChanger
from tests.service_table.scripted_promote import promote_wrong
from tests.service_table.scripted_rerun import (
    FROM_STEP,
    asked_again_wrong,
    re_run_wrong,
)
from tests.service_table.scripted_rules import ALLOWED, REQUEST
from tests.service_table.scripted_signer import signed_wrong
from tests.service_table.scripted_work import work_wrong
from tests.service_table.world import (
    ServiceWorld,
    is_done,
    is_new,
    native_id,
    played,
    remove,
    sessions_by_text,
    still_traced,
    undo_line,
)

NAMES = [scenario.name for scenario in SCENARIOS]


def wrong_in(world: ServiceWorld) -> list[str]:
    """Give each rule the world breaks, and say if work was left undone."""
    done = [] if is_done(world) else ["went_quiet: work was left undone"]
    saved = world.saved()
    done += _mail_wrong(world, saved)
    checked = _checked(world, saved)
    spun = [] if world.spun is None else [world.spun]
    apps = _apps_wrong(world, saved)
    kept = spun + world.terminal_wrong + apps + world.wake_wrong
    kept += new_kept(world, saved)
    play = world.scenario.in_share
    if play is not None:
        kept += rollout_wrong(world.store, play)
    if world.promoter is not None:
        own_dir = Path(world.config.context.own_dir)
        kept += promote_wrong(world.promoter) + written_wrong(
            own_dir, world.processes > 1
        )
    return done + kept + checked + folder_wrong(world, saved) + undo_wrong(world, saved)


def _apps_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    # Each way the service broke the contract with you in an app, and the
    # store differs from what you did there.
    apps = [line for app in world.apps for line in app.wrong]
    if world.asker is not None:
        apps += world.asker.wrong + work_wrong(world.asker, world.store)
    if world.changer is not None:
        apps += world.changer.wrong + yes_ran_a_change(saved)
    if world.permission_setter is not None:
        apps += world.permission_setter.wrong + rule_wrong(world)
    if world.placer is not None:
        apps += world.placer.wrong + placed_wrong(world.placer, saved)
    if world.deleter is not None:
        apps += world.deleter.wrong + _traced_wrong(world)
    if world.resumer is not None:
        apps += world.resumer.wrong + taken_back_ran(world.resumer.taken, saved)
    if world.phone is not None:
        apps += world.phone.wrong + phone_wrong(world, saved)
    if world.signer is not None:
        apps += signed_wrong(world.signer, world.store)
    apps += _rerun_wrong(world, saved) + _jobs_wrong(world, saved)
    return apps + _asked_job_wrong(world)


def _traced_wrong(world: ServiceWorld) -> list[str]:
    # Once you empty a chat, it must be gone from the trace store too.
    held = still_traced(world)
    return [f"the emptied chat is still traced: {held}"] if held else []


def _rerun_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    # How the service broke the contract with you as you asked a model
    # again, or ran a run again, in the app.
    rerunner = world.rerunner
    if rerunner is None:
        return []
    if rerunner.call == FROM_STEP:
        return rerunner.wrong + re_run_wrong(rerunner, saved, world.store)
    return rerunner.wrong + asked_again_wrong(
        rerunner, saved, world.requests, world.store
    )


def _jobs_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    # How the service broke the contract with you as you changed your jobs
    # in the app, and how your jobs at the end differ from what you did.
    app_jobs, jobs_app = world.scenario.app_jobs, world.jobs_app
    if app_jobs is None or jobs_app is None:
        return []
    end = JobsAtEnd(world.store, jobs_app, saved.occurrences)
    return jobs_app.wrong + app_jobs.wrong(end)


def _mail_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    # Whether each mail is in just one run of the job, in the order it came,
    # through every kill. One from before the job's first tick is not new to it,
    # which two early kills can make so.
    first = world.ticks[0].wall if world.ticks else ""
    came = [mail.id for mail in world.scenario.mail if mail.at >= first]
    rows = sorted(saved.occurrences, key=lambda row: row.due_at)
    started = [message for row in rows for mail in row.mail for message in mail.ids]
    return [] if started == came else [f"the mail {came} started {started}"]


def _asked_job_wrong(world: ServiceWorld) -> list[str]:
    # Whether the job you said yes to in your chat is saved, once and whole.
    # A kill just before the save leaves none, and the chat then says so.
    asked = world.scenario.asks_for_job
    if asked is None:
        return []
    jobs = [(job.id, told_text(job)) for job in jobs_saved(world.store)]
    wanted = [(asked, "Read my made-up notes.")]
    if not jobs and world.processes > 1:
        return []
    return [] if jobs == wanted else [f"the jobs are {jobs}"]


def placed_wrong(you: PlaceChanger, saved: Saved) -> list[str]:
    """How your chat's side log differs from the name and moves you made.

    Each act is saved once, whatever kills fell between its save and its
    answer, since a repeat with its request id finds the first.
    """
    if you.chat is None:
        return ["the chat you name and move was never seen"]
    events = saved.events.get(side_log_id(you.chat), [])
    names = [e.payload.get("name") for e in events if e.type == "session_named"]
    places = tuple(e.payload.get("to") for e in events if e.type == "session_moved")
    wrong: list[str] = []
    if names != [NAME]:
        wrong.append(f"the chat's side log names it {names}, not once {NAME!r}")
    if places != PLACES:
        wrong.append(f"the chat's side log moves it to {places}, not {PLACES}")
    return wrong


def taken_back_ran(taken: str | None, saved: Saved) -> list[str]:
    """The message you took back, if it was taken into a session or ran.

    It must be saved as taken back, in its session's side log, and never
    as what you said.
    """
    if taken is None:
        return []
    every = saved.every_event()
    said = {e.event_id for e in of(every, "user_message")}
    marked = {str(e.payload["message"]) for e in of(every, "message_taken_back")}
    wrong = [f"{taken} was taken back but ran"] if taken in said else []
    if taken not in marked:
        wrong.append(f"{taken} was taken back but its session does not say so")
    return wrong


def _checked(world: ServiceWorld, saved: Saved) -> list[str]:
    # A deleted chat is held to the rules about messages and replies as it
    # would be brought back. Only the rule that nothing of it
    # is left reads the store as it is.
    kept = world.kept()
    if kept is saved:
        return problems(saved, world.seen(), world.expected())
    others = problems(kept, world.seen(), world.expected())
    return [
        *(line for line in others if not line.startswith("deleted_gone: ")),
        *(f"deleted_gone: {line}" for line in deleted_gone(saved)),
    ]


def yes_ran_a_change(saved: Saved) -> list[str]:
    """Each call a yes let run where you say yes only after a move to read only.

    You answer a question only once the move is saved, so the first result
    of each call you said yes to must be the mode's refusal. A call may
    still run with no question at all, when a kill kept you from seeing
    the helper in time.
    """
    wrong: list[str] = []
    for session_id, events in sorted(saved.events.items()):
        wrong += [
            f"{session_id}: the call {call_id} ran after a yes"
            for at, call_id in _said_yes_to(events)
            if _ran_after(events, at, call_id)
        ]
    return wrong


def _said_yes_to(events: Sequence[Event]) -> list[tuple[int, str]]:
    # The seq of each yes, and the call its question asked about.
    asked = {
        str(e.payload["approval_id"]): str(e.payload["call_id"])
        for e in of(events, "approval_asked")
    }
    return [
        (e.seq, asked[str(e.payload["approval_id"])])
        for e in of(events, "approval_answered")
        if e.payload["answer"] == "yes"
    ]


def _ran_after(events: Sequence[Event], at: int, call_id: str) -> bool:
    # Whether the call's first result after `at` is anything but the
    # mode's refusal. A kill may leave it with no result at all.
    first = next(
        (
            e
            for e in of(events, "tool_result")
            if e.seq > at and e.payload["call_id"] == call_id
        ),
        None,
    )
    return first is not None and first.payload.get("rule_id") != MODE_READ_ONLY


def phone_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    """Once unpaired, no phone is in the owner file and no session sends to one.

    Your chat began on the phone, so its newest move is the unpairing's,
    back to the Mac. Each session the unpairing moved was on the phone.
    """
    wrong: list[str] = []
    owner = read_owner(world.store)
    if owner != Owner(zone=ZONE):
        wrong.append(f"phone: the owner file reads {owner} after the unpairing")
    for session_id in sessions_by_text(saved).values():
        moves = of(saved.events.get(side_log_id(session_id), []), SESSION_MOVED)
        last = moves[-1].payload if moves else None
        if last is None or (last["to"], last["by"]) != ("mac", "unpaired"):
            wrong.append(f"phone: {session_id} was not moved back, {last}")
    return wrong


def rule_wrong(world: ServiceWorld) -> list[str]:
    """Your rule is in your draft once, the draft is in use, the owed skill written.

    The act adds one override of yours, and its request is noted once.
    """
    owed = world.owed
    assert owed is not None
    draft = read_draft(owed.settings)
    if isinstance(draft, str):
        return [f"rule: your draft does not load: {draft}"]
    wrong: list[str] = []
    rows = _rollout_rows(world)
    if rollout_state(rows).active != config_record_id(draft.record):
        wrong.append("rule: your draft is not the config in use")
    ids = [rule["id"] for rule in _policy_rules(draft.record)]
    if ids.count(ALLOWED) != 1:
        wrong.append(f"rule: your draft's rules are {ids}")
    skill = Path(world.config.context.own_dir) / "skills" / SKILL_NAME / "SKILL.md"
    if not skill.is_file() or skill.read_text() != SKILL:
        wrong.append("rule: the skill the promotion owed is not in your folder")
    added = [(row.kind, row.by) for row in rows[owed.seeded :]]
    if added != [("override", "you")]:
        wrong.append(f"rule: the rows the act added are {added}")
    if _requests(world, "permission.set") != [REQUEST]:
        wrong.append(f"rule: the noted requests are {_requests(world, 'rule.put')}")
    return wrong


def _rollout_rows(world: ServiceWorld) -> list[RolloutRow]:
    rows = asyncio.run(world.rollout.rows())
    assert not isinstance(rows, Failure), rows
    return list(rows)


def _policy_rules(record: JsonObject) -> list[JsonObject]:
    settings = record["settings"]
    assert isinstance(settings, dict)
    policy = settings["policy"]
    assert isinstance(policy, dict) and isinstance(policy["rules"], list)
    return [rule for rule in policy["rules"] if isinstance(rule, dict)]


def folder_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    """The work folder holds the seed with each change the ledger says stands.

    A change undone no longer stands, so after an undo the file is the
    seed's again.
    """
    if world.folder is None:
        return []
    return world.folder.wrong({row.effect_id: row for row in saved.effects})


def undo_wrong(world: ServiceWorld, saved: Saved) -> list[str]:
    """Each change of the run you undid that happened is undone, when you undo one.

    The run is the one its reply's undo line named, and it is its session's
    only run, so every change of that session counts.
    """
    named = undo_line(world)
    if not world.scenario.undoes or named is None:
        return []
    session_id, _ = named
    return [
        f"row {row.effect_id} of {row.action.tool} is {row.state} after its undo"
        for row in saved.effects
        if row.action.session_id == session_id
        and row.action.tool != UNDO_TOOL
        and _happened(row)
    ]


def _happened(row: Effect) -> bool:
    if row.state == "resolved" and row.resolution is not None:
        return row.resolution.happened
    return row.state == "done"


def new_kept(world: ServiceWorld, saved: Saved) -> list[str]:
    """Each message after a `/new` is taken into the session the `/new` began."""
    session_of = {
        row.inbound.native_id: row.routed[0]
        for row in saved.inbox
        if row.routed is not None
    }
    wrong: list[str] = []
    current: str | None = None
    for update in world.api.updates:
        if is_new(update):
            current = session_id_for("telegram", native_id(update))
        elif current is not None and session_of.get(native_id(update)) != current:
            wrong.append(
                f"new_kept: {native_id(update)} is not in the session /new began"
            )
    return wrong


_CALM: dict[str, ServiceWorld] = {}


@pytest.fixture(scope="module", autouse=True)
def _remove_calm_worlds() -> Iterator[None]:
    yield
    for world in _CALM.values():
        remove(world)
    _CALM.clear()


def calm(scenario: ServiceScenario) -> ServiceWorld:
    """Give the scenario's run with no kill, played once per test process."""
    if scenario.name not in _CALM:
        _CALM[scenario.name] = played(scenario)
    return _CALM[scenario.name]


def every_cell() -> list[Cell]:
    """Give every cell the calm runs reach, in one fixed order."""
    return in_order(
        {
            cell
            for scenario in SCENARIOS
            for found in cells_of(calm(scenario).passed, scenario.action_class)
            for cell in found
        }
    )


def kills_of(scenario: ServiceScenario, part: str) -> list[Point]:
    """Give each point to kill the scenario at, in the part asked for."""
    passed = calm(scenario).passed
    table = every_cell()
    return [
        (write.number, side)
        for write, reached in zip(
            passed, cells_of(passed, scenario.action_class), strict=True
        )
        if in_part(part, reached[0], table)
        for side in SIDES
    ]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_with_no_kill_each_scenario_ends_clean(scenario: ServiceScenario) -> None:
    world = calm(scenario)
    assert wrong_in(world) == []
    assert world.processes == 1 + scenario.stops
    assert {name for name, _ in world.made.changed} == scenario.changes
    reached = {point for write in world.passed for point in write.points}
    assert sorted(scenario.reaches - reached) == []


def test_an_update_given_twice_is_taken_once_and_a_long_reply_has_its_file() -> None:
    world = calm(TWICE_AND_LONG)
    assert world.api.given_again
    assert len(world.saved().inbox) == 1
    assert world.api.files == 1


def test_after_new_the_next_message_starts_a_session_of_its_own() -> None:
    world = calm(NEW_SESSION)
    first, new, then = world.api.updates
    session_of = {
        row.inbound.native_id: row.routed[0]
        for row in world.saved().inbox
        if row.routed is not None
    }
    assert set(session_of) == {native_id(first), native_id(then)}
    assert session_of[native_id(then)] == session_id_for("telegram", native_id(new))
    assert session_of[native_id(first)] != session_of[native_id(then)]


def test_an_emptied_chat_leaves_nothing_but_its_id() -> None:
    world = calm(EMPTIED)
    deleter = world.deleter
    assert deleter is not None and deleter.emptied is not None
    assert deleter.emptied.emptied == 1
    saved = world.saved()
    assert deleter.chat not in saved.events
    assert [row for row in saved.inbox if row.routed] == []
    service = saved.events[service_session_id()]
    [emptied] = of(service, "session_emptied")
    assert emptied.payload["session"] == deleter.chat


def test_a_deleted_chat_is_kept_whole_and_the_next_message_starts_a_new_one() -> None:
    world = calm(DELETED)
    deleter = world.deleter
    assert deleter is not None and deleter.deleted is not None
    saved = world.saved()
    assert deleter.chat not in saved.events
    [(text, routed)] = [
        (row.inbound.text, row.routed) for row in saved.inbox if row.routed
    ]
    assert text == "Hi again." and routed[0] != deleter.chat
    # The message from the phone just before the delete refused it, and the
    # next one put it aside with the chat.
    assert world.said_before_delete and deleter.tries >= 1
    kept = world.kept()
    took = [
        row.inbound.text
        for row in kept.inbox
        if row.routed and row.routed[0] == deleter.chat
    ]
    assert took == ["Hi.", "One more thing."]
    [deleted] = of(saved.events[service_session_id()], "session_deleted")
    assert deleted.payload["session"] == deleter.chat


def test_a_chat_is_deleted_at_once_while_a_job_works_and_the_job_goes_on() -> None:
    world = calm(DELETED_BESIDE_A_JOB)
    deleter = world.deleter
    assert deleter is not None and deleter.deleted is not None
    # The service refused none of your presses.
    assert deleter.tries == 0
    saved = world.saved()
    assert deleter.chat not in saved.events
    [deleted] = of(saved.events[service_session_id()], "session_deleted")
    [job] = saved.occurrences
    log = saved.events[job.session_id or ""]
    [began], [ended] = of(log, "run_started"), of(log, "run_end")
    assert began.pos < deleted.pos < ended.pos
    assert job.state == "ok"
    assert len(of(log, "tool_result")) == JOB_READS


def test_a_chat_named_and_moved_while_it_asks_keeps_both_and_its_yes_runs() -> None:
    world = calm(MOVED)
    placer = world.placer
    assert placer is not None and placer.done
    assert placed_wrong(placer, world.saved()) == []
    # The question is shown on the phone once: the moves came before the
    # sender's round had pushed it, so the round showed it, not a repeat.
    asked = [out for out in world.shown if out.kind == "approval_request"]
    assert [out.maybe_duplicate for out in asked] == [False]


def test_a_take_back_wins_until_the_lane_has_saved_the_message() -> None:
    picked, read, saved = (calm(scenario).resumer for scenario in RACED)
    assert picked is not None and picked.taken is not None
    assert read is not None and read.taken is not None
    assert saved is not None and saved.lost and saved.taken is None


def test_a_message_taken_back_in_safe_mode_never_runs_and_the_other_does() -> None:
    world = calm(RESUMED)
    resumer = world.resumer
    assert resumer is not None and resumer.done and resumer.taken is not None
    every = world.saved().every_event()
    [taken] = of(every, "message_taken_back")
    assert taken.payload["message"] == resumer.taken
    [said] = of(every, "user_message")
    assert said.payload["text"] == "Run this."
    # The resume ends safe mode by ending the service, for launchd to start.
    assert world.exits == [EXIT_LEFT_SAFE_MODE, 0]


def test_the_long_run_is_stopped_and_the_next_carries_on_past_a_polite_stop() -> None:
    world = calm(LONG_RUN)
    assert world.stop_typed and world.stopped
    # The reply ends with the line of its check's verdict.
    assert world.shown[-1].text.partition("\n\n")[0] == "Hi."


def test_the_job_runs_once_and_its_reply_is_shown_with_its_time() -> None:
    world = calm(JOB_ON_TIME)
    (row,) = world.saved().occurrences
    assert (row.job_id, row.state, row.mode) == ("notes", "ok", "on_time")
    (reply,) = [out for out in world.shown if out.text.startswith("Read them.")]
    assert reply.stamp is not None
    assert (reply.stamp.job_id, reply.stamp.sent_at) == ("notes", row.due_at)


def test_new_email_starts_one_run_for_all_that_came_between_two_looks() -> None:
    world = calm(STARTED_BY_MAIL)
    rows = sorted(world.saved().occurrences, key=lambda row: row.due_at)
    assert [row.mail[0].ids for row in rows] == [("m1", "m2"), ("m3",)]
    assert [row.state for row in rows] == ["ok", "ok"]
    # Each run asks the model twice, the second time for how the job went, and
    # your message once. The looks that found nothing asked it for nothing.
    assert len(world.requests) == 5


def test_what_a_look_found_is_told_in_the_chat_of_its_check() -> None:
    world = calm(CHECK_FINDS)
    saved = world.saved()
    rows = sorted(saved.occurrences, key=lambda row: row.due_at)
    assert [row.state for row in rows] == ["ok", "ok"]
    told = [out.text for out in world.shown if out.session_id == YOUR_CHAT]
    assert [text.partition(".")[0] for text in told] == [
        "Hello",
        "**Rosa sent the lease",
        "**Rosa asks for a day",
        "Hello",
    ]
    assert [found.told_at is not None for found in saved.findings] == [True, True]


def test_new_email_waits_for_a_day_with_room() -> None:
    world = calm(MAIL_PAST_THE_CAP)
    (row,) = world.saved().occurrences
    assert row.mail[0].ids == ("m1", "m2")


def test_the_coding_job_works_in_one_copy_and_its_tests_judge_it() -> None:
    world = calm(CODING)
    (row,) = world.saved().occurrences
    assert (row.job_id, row.state) == ("notes", "ok")
    assert world.copies is not None
    copies = asyncio.run(world.copies.workspaces())
    assert not isinstance(copies, Failure), copies
    assert [copy.job for copy in copies] == ["notes"]
    events = world.saved().events[row.session_id or ""]
    (verdict,) = [e for e in events if e.type == "check_verdict"]
    assert (verdict.payload["check_id"], verdict.payload["outcome"]) == (
        "tests:shop",
        "pass",
    )
    (reply,) = [out for out in world.shown if out.text.startswith("Read them.")]
    assert "Tests: pass on this snapshot." in reply.text


def _attempts_of(world: ServiceWorld) -> tuple[str, list[tuple[object, ...]]]:
    # The job's one row, and each attempt's trigger, number and end.
    (row,) = world.saved().occurrences
    events = world.saved().events[row.session_id or ""]
    starts = [e for e in events if e.type == "run_started"]
    ends = [e for e in events if e.type == "run_end"]
    return f"{row.state} {row.reason}", [
        (start.payload["trigger"], start.payload["attempt"], end.payload["reason"])
        for start, end in zip(starts, ends, strict=True)
    ]


def test_a_failed_attempt_is_held_and_its_repair_s_reply_is_shown() -> None:
    world = calm(REPAIRED)
    assert _attempts_of(world) == (
        "ok None",
        [("job", 0, "done"), ("repair", 1, "done")],
    )
    assert world.check is not None
    assert [result.reply for _, result in world.check.calls] == [
        "Read them.",
        "Read them again.",
    ]
    # The first attempt's reply was held, so only the repair's is shown.
    replies = [out.text for out in world.shown if out.text.startswith("Read them")]
    assert [text.partition("\n\n")[0] for text in replies] == ["Read them again."]


def test_a_repair_that_meets_the_day_s_cap_refuses_the_time() -> None:
    world = calm(REPAIR_CAPPED)
    assert _attempts_of(world) == (
        "refused daily_cap",
        [("job", 0, "done"), ("repair", 1, "limit")],
    )
    assert not [out for out in world.shown if out.text.startswith("Read them")]


def test_a_wake_test_skips_the_time_it_found_nothing_new_and_runs_the_next() -> None:
    world = calm(WAKE_TESTED)
    saved = world.saved()
    first, second = sorted(saved.occurrences, key=lambda row: row.due_at)
    assert (first.state, first.reason) == ("skipped", "nothing_new")
    assert (second.state, second.reason) == ("ok", None)
    # The skipped time saved only its test's answer, and asked no model.
    skipped = saved.events[first.session_id or ""]
    assert [event.type for event in skipped] == ["session_started", "wake_checked"]
    ran = saved.events[second.session_id or ""]
    assert [e.payload["result"] for e in ran if e.type == "wake_checked"] == ["wake"]
    (reply,) = [out for out in world.shown if out.text.startswith("Read them.")]
    assert reply.session_id == second.session_id
    assert world.check is not None
    assert [due_at for _, _, due_at in world.check.wake_calls] == [
        "2026-11-26T07:40:00.000Z",
        "2026-11-26T07:50:00.000Z",
    ]


def test_a_job_woken_by_its_page_runs_once_and_skips_the_same_page() -> None:
    world = calm(WOKEN_BY_A_PAGE)
    saved = world.saved()
    first, second = sorted(saved.occurrences, key=lambda row: row.due_at)
    assert (first.state, first.reason) == ("ok", None)
    assert (second.state, second.reason) == ("skipped", "nothing_new")
    (url,) = WOKEN_BY_A_PAGE.pages
    assert world.fetched == [url, url]
    checks = [
        event.payload
        for row in (first, second)
        for event in saved.events[row.session_id or ""]
        if event.type == "wake_checked"
    ]
    assert [check["result"] for check in checks] == ["wake", "nothing_new"]
    assert checks[0]["pages"] == checks[1]["pages"]
    (reply,) = [out for out in world.shown if out.text.startswith("Read them.")]
    assert reply.session_id == first.session_id


def test_a_kept_job_refused_for_no_local_model_keeps_its_notice_on_the_mac() -> None:
    world = calm(KEPT_JOB_REFUSED)
    (row,) = world.saved().occurrences
    assert (row.state, row.reason, row.deliver_to) == (
        "refused",
        "local_model_down",
        "terminal",
    )
    # Its notice stays on the Mac: marked sent there, never sent to Telegram.
    (notice,) = [
        saved
        for saved in world.saved().outbox
        if saved.out.session_id == row.session_id
    ]
    assert (notice.out.kind, notice.state) == ("notice", "sent")
    assert notice.out.text.startswith("Job notes, due 7:40 AM: not run")
    assert [out for out in world.shown if out.session_id == row.session_id] == []


@pytest.mark.parametrize(
    ("scenario", "kind"),
    [(NOTICE_TOLD, "program_down"), (NOTICE_IN_SAFE_MODE, "safe_mode")],
    ids=["serving", "safe mode"],
)
def test_a_notice_is_saved_once_and_its_phone_copy_pushed_once(
    scenario: ServiceScenario, kind: str
) -> None:
    world = calm(scenario)
    saved = world.saved()
    notices = [e for e in saved.events[service_session_id()] if e.type == NOTICE_SAVED]
    (notice,) = notices
    assert (notice.payload["notice_kind"], notice.payload["to_phone"]) == (kind, True)
    rows = {row.out.place: row.state for row in saved.outbox}
    # The Mac's row waits for the app's receipt; the phone's was pushed.
    assert rows == {"mac": "pending", "phone": "sent"}
    (shown,) = world.shown
    assert shown.text == notice.payload["text"]


def test_a_notice_two_apps_showed_is_marked_sent_once() -> None:
    world = calm(NOTICE_SHOWN)
    saved = world.saved()
    rows = {row.out.place: row for row in saved.outbox}
    assert {place: row.state for place, row in rows.items()} == {
        "mac": "sent",
        "phone": "sent",
    }
    mac = rows["mac"]
    # Each app said so once, under its own request, and the first marked it.
    assert [app.drawn for app in world.apps] == [[mac.out.out_id]] * 2
    assert _receipts(world) == sorted(
        app.request_id(mac.out.out_id) for app in world.apps
    )


def _receipts(world: ServiceWorld) -> list[str]:
    # The request id of each receipt the link saved.
    return _requests(world, "delivery.shown")


def _requests(world: ServiceWorld, call: str) -> list[str]:
    # The request id of each act of `call` the link saved.
    path = (world.store / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT request_id FROM act_requests WHERE call = ?", (call,)
        ).fetchall()
    finally:
        connection.close()
    return sorted(row[0] for row in rows)


def test_the_run_undone_at_the_terminal_puts_the_file_back() -> None:
    world = calm(UNDONE_AT_THE_TERMINAL)
    assert world.folder is not None and world.terminal is not None
    assert snapshot(world.folder.work) == {"pot.txt": b"hot\n"}
    assert world.terminal.undo_ended == [
        "Undo finished: 1 put back, 0 left as they are."
    ]
    states = sorted((row.action.tool, row.state) for row in world.saved().effects)
    assert states == [("undo", "done"), ("write_file", "undone")]


def test_a_yes_typed_to_a_question_with_buttons_runs_nothing() -> None:
    world = calm(TYPED_YES)
    assert TYPED_NOTICE in [out.text for out in world.shown]
    assert world.made.started == []


def test_a_yes_after_a_move_to_read_only_runs_nothing() -> None:
    world = calm(TIGHTENED)
    saved = world.saved()
    chat, helper = _chat_and_helper(saved)
    assert _moves(saved, chat) == [("ask", "you"), ("read_only", "you")]
    assert _moves(saved, helper) == [("ask", "parent")]
    answered = [
        e.payload["answer"] for e in of(saved.events[chat], "approval_answered")
    ]
    assert answered == ["yes"]
    results = of(saved.events[chat], "tool_result")
    assert [e.payload.get("rule_id") for e in results] == [None, "mode_read_only"]
    assert world.folder is not None
    assert NOTES not in snapshot(world.folder.root)


def _chat_and_helper(saved: Saved) -> tuple[str, str]:
    # The chat's helper names its parent's call in its first event.
    sessions = [s for s in saved.events if of(saved.events[s], "session_started")]
    helpers = [s for s in sessions if "parent" in saved.events[s][0].payload]
    chats = [s for s in sessions if s not in helpers]
    assert len(chats) == 1 and len(helpers) == 1, sessions
    return chats[0], helpers[0]


def _moves(saved: Saved, session_id: str) -> list[tuple[object, object]]:
    events = saved.events.get(side_log_id(session_id), [])
    return [(e.payload["to"], e.payload["by"]) for e in of(events, MODE_CHANGED)]


def test_a_permission_set_from_the_app_asks_once_and_names_only_itself() -> None:
    # The skill the promotion owed is written before your draft is read,
    # so it never reads as a hand edit that would go in use with the rule.
    world = calm(PERMISSION_SET)
    assert world.permission_setter is not None
    assert world.permission_setter.asked == [
        ["Run commands: Lamplighter does this without asking you."]
    ]
    assert [rule["decision"] for rule in _in_use_rules(world)][-1] == "allow"


def _in_use_rules(world: ServiceWorld) -> list[JsonObject]:
    active = rollout_state(_rollout_rows(world)).active
    assert active is not None
    record = asyncio.run(world.configs.get(active))
    assert not isinstance(record, Failure), record
    return _policy_rules(record)


def test_a_step_asked_again_from_the_app_is_confirmed_and_its_spend_noted() -> None:
    world = calm(ASKED_AGAIN)
    you = world.rerunner
    assert you is not None and you.answer is not None, you
    # The model is paid: one challenge, which says what the call first cost.
    [statement] = you.asked
    assert any(line.startswith("This asks a paid model.") for line in statement)
    assert you.answer.same and you.answer.cost is not None
    # The run's one call, then the same request once more, with no retry.
    first, again = world.requests
    assert again.retries == 0 and first.retries > 0
    notes = [e for e in world.saved().every_event() if e.type == "spend_noted"]
    assert [e.payload["micro_dollars"] for e in notes] == [you.answer.cost]


def test_a_run_re_run_from_a_step_is_confirmed_and_changes_nothing() -> None:
    world = calm(RE_RUN_FROM_A_STEP)
    you = world.rerunner
    assert you is not None and you.rehearsal is not None, you
    # The model is paid: one challenge, which says what the rest cost.
    [statement] = you.asked
    assert any(line.startswith("This may ask a paid model.") for line in statement)
    own = world.saved().events[you.rehearsal.session]
    # The model asked for the second file again, which was skipped.
    skipped = [e for e in own if e.payload.get("harness") == "shadow_skipped"]
    assert len(skipped) == 1
    # The re-run's first request is the first run's second, as it was sent.
    assert world.requests[3].messages == world.requests[1].messages
    assert len(world.requests) == 5


@pytest.mark.parametrize(
    ("scenario", "detail"),
    [(SPENT_FOR_THE_DAY, "daily_cap"), (SPENT_FOR_THE_RUN, "micro_dollars")],
    ids=["day", "run"],
)
def test_a_run_past_a_spend_cap_ends_before_its_next_model_call(
    scenario: ServiceScenario, detail: str
) -> None:
    world = calm(scenario)
    (ended,) = [e for e in world.saved().every_event() if e.type == "run_end"]
    assert ended.payload == {
        "reason": "limit",
        "detail": detail,
        "second_look": [],
        "job_ending": None,
    }
    assert len(world.requests) == 1


def test_every_cell_on_a_calls_path_is_reached_by_some_scenario() -> None:
    expected = {
        (point, action_class)
        for point, reaching in PATH_POINTS.items()
        for action_class in reaching
    }
    assert sorted(expected - set(every_cell())) == []


# The service's points that no scenario here reaches yet, and why.
NOT_YET: dict[str, str] = {
    "outbox.mark_failed": "no scenario has Telegram refuse a send",
    "outbox.give_up": "no scenario has Telegram refuse a send",
    "executor.run": "no made-up tool runs a command",
    "log.append:context_trimmed": "no scenario's prompt is past its model's limit",
    "log.append:context_too_large": "no scenario's prompt is past its model's limit",
    "log.append:approval_superseded": "no scenario writes while a question is open",
    "log.append:spend_noted": (
        "no scenario drafts a job's check or runs a test of your memory"
    ),
    "log.append:model_gave_way": "no scenario works on a model of this Mac",
    "log.append:outward_held": "no scenario keeps all work on this Mac",
    "findings.drop": "no scenario takes a topic out while a finding of it waits",
    "log.append:pings_began": "no scenario pings the heartbeat",
    "blobs.renew": "no scenario copies a folder",
    "log.append:memory_candidate": "no scenario's model calls a memory tool",
    "memory.put": "no scenario's model calls a memory tool",
    "memory.change": "no scenario's model calls a memory tool",
    "broker.token": "no scenario's service has a connector",
    "broker.renew": "no scenario's service has a connector",
    "broker.ensure_fresh": "no scenario's service has a connector",
    "secrets.put": "no scenario's service has a connector",
    "log.append:account_picked": "no scenario's service has a connector",
    "log.append:sign_in_awaited": "no scenario's service has a connector",
    "log.append:signed_in_again": "no scenario's service has a connector",
    "log.append:send_read": (
        "no scenario's service has a connector: tests/test_job_sends_killed.py kills"
        " a job's own send at each of its writes"
    ),
    "log.append:second_reading": (
        "no scenario changes an own page after outside text:"
        " tests/test_second_reading_killed.py kills it at each write"
    ),
    "compensator.compensate": "no scenario's service has a connector",
    "reminders.add": "no scenario's service has Reminders",
    "reminders.remove": "no scenario's service has Reminders",
    "children.open": "no scenario's model starts a sub-run",
    "children.close": "no scenario's model starts a sub-run",
    "log.append:workspace_marked": "no coding run reads outside text or is kept here",
    "remote.commit_for_push": "no coding run pushes",
    "remote.fetch_branches": "no coding run pushes",
    "remote.fetch_for_copy": "no coding run is of a repository on GitHub",
    "remote.fetch_pull": "no scenario reviews a pull request",
    "remote.part_save": "no coding run pushes",
    "remote.push": "no coding run pushes",
    "wall_processes.end": "the made-up copies have no wall",
    "workspace.discard": "no scenario discards a copy",
    "log.append:screen_result": "no scenario's service has the screen on",
    "workspace.export": "the made-up tests runner exports nothing",
    "workspace.mark_kept_here": "no coding run is on a model of this Mac",
    "workspace.send_out": "no scenario works on a model of this Mac",
    "saved_jobs.keep_here": "no scenario works on a model of this Mac",
    "workspace.mark_tainted": "no coding run reads outside text",
}


def test_every_point_of_the_service_is_reached_or_named_as_not_yet() -> None:
    reached = {cell[0] for cell in every_cell()}
    assert sorted(SERVICE_POINTS - reached - set(NOT_YET)) == []
    # A point a scenario has come to reach leaves the list.
    assert sorted(reached & set(NOT_YET)) == []


def test_the_service_takes_telegram_s_updates_at_writes_of_its_own() -> None:
    # A kill between the poll that gives an update and its ack is what a
    # message lost or saved twice would come from, so both must be points.
    reached = {cell[0] for cell in every_cell()}
    assert {"channel.receive", "channel.ack", "conversations.set_current"} <= reached


def _killed(scenario: ServiceScenario, kills: Sequence[Point]) -> list[str]:
    world = played(scenario, kills)
    try:
        wrong = landed_wrong(scenario, world, kills[0][0]) + wrong_in(world)
        return [f"{scenario.name} {kills}: {line}" for line in wrong]
    finally:
        remove(world)


def landed_wrong(
    scenario: ServiceScenario, world: ServiceWorld, number: int
) -> list[str]:
    """The first kill landed on the write it was planned for.

    A kill is planned by its number in the run with no kill. Up to it, a
    killed run must pass the same writes in the same order, or the kill
    lands on another write and the one planned is never killed.
    """
    planned = [write.call for write in calm(scenario).passed[:number]]
    passed = [write.call for write in world.passed[:number]]
    if passed == planned:
        return []
    return [f"landed: the writes up to {number} were {passed}, not {planned}"]


@pytest.mark.sim
@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_a_kill_at_any_write_keeps_every_rule(
    scenario: ServiceScenario, request: pytest.FixtureRequest
) -> None:
    part = str(request.config.getoption("--part"))
    wrong = [
        line
        for point in kills_of(scenario, part)
        for line in _killed(scenario, [point])
    ]
    assert wrong == []


@pytest.mark.crash
@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_a_second_kill_in_the_recovery_keeps_every_rule(
    scenario: ServiceScenario, request: pytest.FixtureRequest
) -> None:
    part = str(request.config.getoption("--part"))
    wrong: list[str] = []
    for first in kills_of(scenario, part):
        once = played(scenario, [first])
        later = [write.number for write in once.passed if write.number > first[0]]
        remove(once)
        for number in later:
            for side in SIDES:
                wrong += _killed(scenario, [first, (number, side)])
    assert wrong == []
