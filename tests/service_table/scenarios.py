"""The service table's scenarios: the class scenarios over Telegram, and the service's.

A class scenario is one tool call under one variant, as on the chat path.
The service's own scenarios each reach points, or an end state, that no
class scenario reaches: an update Telegram gives twice and a reply too
long for one message, `/new`, a long run with a compaction, a stop, and
a polite stop of the service in the run after it, a job at its time, a
job's repair after its check failed, and one that meets the day's cap, a
coding job in its own copy, judged by its tests, a
job's wake test that skips one time and lets the next run, a job woken
by its page that runs one time and skips the next, a job that new
email starts, a check whose look finds something in new email, a kept job
refused and its notice kept on the Mac, a run undone at the terminal,
a yes typed to a question with buttons, a run past the day's cap or
its own limit, a notice with a copy for the phone, while serving and
in safe mode, a permission set from the app, and a key set up in the app that
then says yes to a strong question. In the app, a job is paused and
resumed, a job's time is skipped and a run by hand sent twice, and a
job is saved from its draft.
"""

import dataclasses
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.adapters.in_memory import MadeUpMail
from lamplighter.adapters.job_proposal import PROPOSE_JOB
from lamplighter.app.code_settings import CodeRepo, CodeSettings
from lamplighter.app.config import Config
from lamplighter.core.harness_texts import (
    EXPLORE_SYSTEM,
    SUMMARY_INSTRUCTION,
    WORK_LOG_LINE,
)
from lamplighter.core.look_ending import END_LOOK
from lamplighter.core.policy import Rule
from lamplighter.ports import (
    WEEKDAYS,
    ActionClass,
    CheckOutcome,
    Failure,
    ModelRequest,
    ScheduledJob,
    TextPart,
    ToldLine,
    ToolCallPart,
    ToolResultPart,
    Usage,
    WakeResult,
    session_id_for,
)
from scripts.made_up_jobs import jobs_in
from tests.check_life_kit import ends_look
from tests.check_life_kit import found as found_by_look
from tests.crash_table.scenarios import SCENARIOS as CLASS_SCENARIOS
from tests.crash_table.world import ClassScenario
from tests.fake_bot_api import OWNER_ID
from tests.folder_scenarios import write
from tests.kill_kit import HARNESS_NOTE, TOLD_TIME, answers, last_said
from tests.kill_scenarios import calls, text
from tests.mail_start_kit import READ_MAIL, mail_job
from tests.model_by_request import Choose, check_request
from tests.service_table.jobs_by_link import (
    DRAFT_SAVED,
    LATE_JOB,
    PAUSED_AND_RESUMED,
    SKIPPED_AND_RUN_BY_HAND,
    SKIPPED_JOB,
    AppJobs,
)
from tests.service_table.rollout_play import InShare
from tests.summary_log import log_lines, texts_from
from tests.watch_kit import ANYONE, check_job

type Asked = Callable[[ModelRequest], bool]

# What the made-up job is told to do.
BRIEF = "Read my made-up notes."
# A question's code: four ASCII digits.
_CODE = re.compile(r"[0-9]{4}")
# How a compaction's note quotes your messages from the part it replaced.
_QUOTED = re.compile(r"<user_message>(.*?)</user_message>", re.DOTALL)


def your_texts(request: ModelRequest) -> list[str]:
    """Give each text you wrote that the request holds, in order.

    A compaction replaces the start of a run with its note, which quotes
    your messages from that part word for word, so those count too. A
    summary call shows the history as one log, whose user texts are read
    the same way.
    """
    found: list[str] = []
    for message in request.messages:
        for part in message.parts:
            if not isinstance(part, TextPart) or message.role != "user":
                continue
            if part.text.startswith(WORK_LOG_LINE):
                for logged in texts_from(log_lines(request.messages), "user"):
                    found += _yours(logged)
            else:
                found += _yours(part.text)
    return found


def _yours(text: str) -> list[str]:
    if text.startswith(HARNESS_NOTE):
        return [TOLD_TIME.sub("", said) for said in _QUOTED.findall(text)]
    return [TOLD_TIME.sub("", text)]


@dataclass(frozen=True, slots=True)
class Said:
    """One message you send, when after the start, and if Telegram gives it twice."""

    text: str
    after_s: float = 0.0
    twice: bool = False


@dataclass(frozen=True, slots=True)
class CheckFile:
    """A job's check or wake test in the store's checks folder, and its answers.

    `outcomes` gives its verdict on each reply, as a check. `wakes` gives
    what it finds for each time the job was due, as the occurrence's
    message gives that time, as a wake test.
    """

    name: str
    outcomes: Mapping[str, CheckOutcome] = dataclasses.field(
        default_factory=dict[str, CheckOutcome]
    )
    wakes: Mapping[str, WakeResult] = dataclasses.field(
        default_factory=dict[str, WakeResult]
    )


def _as_given(config: Config) -> Config:
    return config


def _never(request: ModelRequest) -> bool:
    del request
    return False


@dataclass(frozen=True, slots=True)
class ServiceScenario:
    """What you send, what the model and the policy answer, and what the run must reach.

    `action_class` is the class of the scenario's first tool call, whose
    path its cells follow, or None for a scenario with no call. You press
    the button named `answer` when a question shows, `answer_after_s`
    later, or type the code for a yes that only the code may give, or type
    `typed_answer` instead when it is set. You type `/stop` the first time
    the model is asked a request that `stop_typed` holds for, and the
    service is stopped politely, as launchd stops it, the first time it is
    asked one that `stopped` holds for. `changes` are the tools whose
    change a run with no kill makes, and `reaches` the crash points it must
    pass that no class scenario passes. `jobs` is the text of the jobs
    in the store before the first process, or empty for none, and
    `settings` changes the settings the service is given, and the service
    starts in safe mode, after three starts close together, when
    `safe_mode` is set. With `viewer_down` the trace viewer never answers.
    You are an app on the Mac at the owner link
    for each of `link_clients`.
    With `asks_long_work` an app starts two tries of long work and cancels
    one, through a made-up act the service is given for it. With
    `tightens_mode` you tighten your chat's mode in the app: to `ask` once
    it has a helper at work, then to `read_only` once it asks you, and
    you answer the question only after that. With `puts_rule` you add a
    rule from the app that allows a tool, while a promotion still owes
    your own folder a skill.
    With `moves_chat` you name
    your chat in the app once it asks you, move it to the Mac and back to
    the phone, and answer only then. With `deletes_chat` you
    delete your chat in the app once it is idle, and later messages start
    a new one; `said_before_delete`, if given, you send from the phone just
    before the first delete is sent. With `deletes_beside_a_job` you wait with
    the delete until a job works. With `empties_deleted` you then empty
    what you deleted, in the app.
    With `resumes` you take the oldest kept message back in the app once
    safe mode keeps them all, then leave safe mode; with `takes_back_at`
    you leave safe mode first, and take the message back at that read of
    the inbox in the next process, or the first read after it that the
    service is ready for.
    With `changes_phone` you pair a second phone from the app once your
    chat has its reply, unpair it, and say the made-up key is in the
    Keychain.
    The tools are the built-in ones on a real work folder when
    `in_a_folder` is set, and you undo the run whose reply you were shown,
    at the terminal, when `undoes` is set. `check_file` is the file of the
    check or the wake test the job names, if any, and `pages` the made-up pages
    `web_fetch` gives, by address, beside the other tools. `mail` is what comes
    into your made-up account of email, each at its time, which starts the one
    job there is, `mail_starts`. `in_share` puts
    a candidate in share in the store before the first process, its report
    within limits; when it has no wait, you promote it in the app, with
    your presence.
    With `signs` your key is in the store's anchor before the first
    process; you set it up in the app, and say yes in the app to each
    strong question, signed with it, instead of on the phone.
    With `asks_again` you ask the model again, in the app, at the first
    step of your chat's run once it has ended. With `re_runs_from` you run
    your chat's run again from that step, in the app, once it has ended.
    `app_jobs` are your jobs changed in the app, at the owner link, if any.
    `asks_for_job` is the id of the job you ask your chat for, if any.
    """

    name: str
    action_class: ActionClass | None
    said: tuple[Said, ...]
    choose: Choose
    rules: tuple[Rule, ...] = ()
    answer: str | None = None
    typed_answer: str | None = None
    answer_after_s: float = 0.0
    lies: bool = False
    model_seconds: float = 0.0
    stop_typed: Asked = _never
    stopped: Asked = _never
    changes: frozenset[str] = frozenset()
    reaches: frozenset[str] = frozenset()
    jobs: str = ""
    settings: Callable[[Config], Config] = _as_given
    safe_mode: bool = False
    viewer_down: bool = False
    link_clients: tuple[str, ...] = ()
    asks_long_work: bool = False
    tightens_mode: bool = False
    puts_rule: bool = False
    moves_chat: bool = False
    deletes_chat: bool = False
    empties_deleted: bool = False
    said_before_delete: str | None = None
    deletes_beside_a_job: bool = False
    resumes: bool = False
    takes_back_at: int | None = None
    changes_phone: bool = False
    in_a_folder: bool = False
    undoes: bool = False
    check_file: CheckFile | None = None
    pages: Mapping[str, str] = dataclasses.field(default_factory=dict[str, str])
    mail: tuple[MadeUpMail, ...] = ()
    mail_starts: ScheduledJob = dataclasses.replace(mail_job(), told=(ToldLine(BRIEF),))
    app_jobs: AppJobs | None = None
    asks_for_job: str | None = None
    in_share: InShare | None = None
    signs: bool = False
    asks_again: bool = False
    re_runs_from: int | None = None

    @property
    def your_jobs(self) -> tuple[ScheduledJob, ...]:
        """The jobs in the store before the first process."""
        if not self.mail:
            return jobs_in(self.jobs)
        return (self.mail_starts,)

    @property
    def stops(self) -> int:
        """Give how many ends a run with no kill has before its last.

        A polite stop is one, and so is the end of safe mode a resume asks for.
        """
        return (0 if self.stopped is _never else 1) + self.resumes


# The inbox reads of the process after a resume, just after which a
# scenario takes a kept message back: the lane's read once it has claimed
# the session it picked, its first as it takes that session's messages, and
# its first after it saved them. The fifth is left out: the messages are
# saved right after it, and nothing can come between. So is the fourth, which
# only looks for an answer of yours to another chat.
TAKE_BACK_READS = (2, 3, 6)
# Past the time a question stays open, as the policy below sets it.
APPROVAL_MINUTES = 30
LATER_S = APPROVAL_MINUTES * 60 + 1


def _code_as_yes(script: dict[str, tuple[ScriptedReply, ...]]) -> Choose:
    # Over Telegram, a yes to a question that only its code may answer is
    # its code. Typed after the question closed, it is a message of its
    # own, which gets the reply a late typed yes gets on the chat path.
    chosen = answers(script)

    def choose(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        check_request(request)
        said, _ = last_said(request)
        if _CODE.fullmatch(said):
            return script["yes"][0]
        return chosen(request)

    return choose


def of_class(scenario: ClassScenario) -> ServiceScenario:
    """Give the class scenario as the service plays it, with one rule for its tool."""
    verdict = "ask" if scenario.asks else "allow"
    unanswered = scenario.variant == "asked, no answer"
    changes_nothing = unanswered or scenario.variant == "asked, late yes"
    return ServiceScenario(
        name=scenario.name,
        action_class=scenario.action_class,
        said=(Said(scenario.message),),
        choose=_code_as_yes(scenario.script()),
        rules=(Rule(f"{verdict}_{scenario.tool}", verdict, tool=scenario.tool),),
        answer=scenario.answer,
        answer_after_s=LATER_S if scenario.variant == "asked, late yes" else 0.0,
        lies=scenario.variant == "lies",
        changes=frozenset()
        if changes_nothing or scenario.action_class == "read"
        else frozenset({scenario.tool}),
    )


# Longer than one Telegram message, so it goes as a first part and a file.
LONG_REPLY = "A made-up line of a long reply. " * 160
# Longer than the wait before a run's first progress line.
SLOW_MODEL_S = 12.0

TWICE_AND_LONG = ServiceScenario(
    name="an update given twice, and a reply too long for one message",
    action_class=None,
    said=(Said("Write a long one.", twice=True),),
    choose=answers({"Write a long one.": (text(LONG_REPLY),)}),
    model_seconds=SLOW_MODEL_S,
    reaches=frozenset({"channel.show_progress"}),
)

NEW_SESSION = ServiceScenario(
    name="a message, then /new, then a message in the new session",
    action_class=None,
    said=(Said("Hi."), Said("/new"), Said("Hi again.")),
    choose=answers({"Hi.": (text("Hello."),), "Hi again.": (text("Hello again."),)}),
)

# The long run reads this many big texts, unless it is stopped first.
READS = 6
# The read whose next step the model refuses as too large, once, so the
# run compacts, and the read after which you type `/stop`.
REFUSED_AFTER = 2
STOP_AFTER = 3
SUMMARY = "Read some big texts. Next: the one after the newest."
TOO_LARGE = Failure(
    kind="too_large", effect="none", message="The prompt is too long.", source="t"
)
FIRST = "Read the big texts."
NEXT = "Say hi."
# Long after the first run has ended, even with a kill or two before.
NEXT_AFTER_S = 3600.0
# Each model call takes this long, so a stop typed during one is taken
# before the run goes on.
STEP_MODEL_S = 5.0


def _reads_done(request: ModelRequest) -> int:
    # Each read's call carries its count in its id, and the newest is kept
    # word for word by a compaction.
    found = [
        int(part.id.removeprefix("read-"))
        for message in request.messages
        for part in message.parts
        if isinstance(part, ToolCallPart) and part.id.startswith("read-")
    ]
    return max(found, default=0)


def _is_summary(request: ModelRequest) -> bool:
    return request.messages[-1].parts[-1] == TextPart(SUMMARY_INSTRUCTION)


def _compacted(request: ModelRequest) -> bool:
    return any(
        isinstance(part, TextPart) and SUMMARY in part.text
        for message in request.messages
        for part in message.parts
    )


def _reader(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    # Reads the big texts one call at a time, sums up when asked, and says
    # hi to the next message. It depends only on the request, so a request
    # made again after a kill gets the same reply.
    check_request(request)
    if _is_summary(request):
        return text(SUMMARY)
    if your_texts(request)[-1] == NEXT:
        return text("Hi.")
    done = _reads_done(request)
    if done == REFUSED_AFTER and not _compacted(request):
        return ScriptedBreak((), TOO_LARGE)
    if done == READS:
        return text("Read them all.")
    n = done + 1
    return calls(ToolCallPart(id=f"read-{n}", name="big", arguments={"size": 900 + n}))


def _asked_after_stop_read(request: ModelRequest) -> bool:
    return your_texts(request)[-1] == FIRST and _reads_done(request) == STOP_AFTER


def _asked_next(request: ModelRequest) -> bool:
    return your_texts(request)[-1] == NEXT


LONG_RUN = ServiceScenario(
    name="a long run with a compaction and a stop, and a polite stop in the next",
    action_class="read",
    said=(Said(FIRST), Said(NEXT, after_s=NEXT_AFTER_S)),
    choose=_reader,
    rules=(Rule("allow_big", "allow", tool="big"),),
    model_seconds=STEP_MODEL_S,
    stop_typed=_asked_after_stop_read,
    stopped=_asked_next,
    reaches=frozenset(
        {
            "log.append:compaction_request",
            "log.append:compaction",
            "log.append:cancelled",
        }
    ),
)

# Once a day, a few minutes after the world's clock starts, so the run
# sees one time of the job.
ONE_JOB = (
    f'zone = "UTC"\n[[jobs]]\nid = "notes"\ntimes = ["07:40"]\nbrief = "{BRIEF}"\n'
)
# After the job's time, so the run is quiet only once its run has ended.
BARRIER = Said("Hi.", after_s=600.0)


def _job_or_hi(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    # A job's text starts with a line that names its time and how it was
    # run, which a kill changes, so it is told by its brief.
    check_request(request)
    said, _ = last_said(request)
    return text("Read them." if said.endswith(f"\n{BRIEF}") else "Hello.")


JOB_ON_TIME = ServiceScenario(
    name="a job at its time, with a check that passes, on the jobs channel",
    action_class=None,
    said=(BARRIER,),
    choose=_job_or_hi,
    jobs=ONE_JOB,
    reaches=frozenset({"jobs.record_tick", "jobs.move", "log.append:check_verdict"}),
)

# A kept job stays on the Mac, and runs only on a model of this Mac:
# the table's model set has no health check for one, so none answers and
# the job is refused.
KEPT_JOB = ONE_JOB + 'kept_here = true\nchannel = "terminal"\n'

KEPT_JOB_REFUSED = ServiceScenario(
    name="a private job with no local model, refused, its notice kept on the Mac",
    action_class=None,
    said=(BARRIER,),
    choose=_job_or_hi,
    jobs=KEPT_JOB,
)

# Twice, and you write once after both times, so the run is quiet only
# once the second occurrence's run has ended.
TWICE_TESTED = (
    'zone = "UTC"\n[[jobs]]\nid = "notes"\ntimes = ["07:40", "07:50"]\n'
    f'brief = "{BRIEF}"\nwake_test = "notes-new"\n'
)
# The first time finds nothing new, and the second something.
NOTES_NEW = CheckFile(
    "notes-new",
    wakes={
        "2026-11-26T07:40:00.000Z": "nothing_new",
        "2026-11-26T07:50:00.000Z": "wake",
    },
)

WAKE_TESTED = ServiceScenario(
    name="a job's wake test, which skips its first time and lets its second run",
    action_class=None,
    said=(Said("Hi.", after_s=1200.0),),
    choose=_job_or_hi,
    jobs=TWICE_TESTED,
    check_file=NOTES_NEW,
    reaches=frozenset({"log.append:wake_checked"}),
)

# A job with a check of its own, which fails the first attempt's reply and
# passes the repair's.
CHECKED_JOB = ONE_JOB + 'check = "notes-tidy"\n'
FIRST_TRY = "Read them."
SECOND_TRY = "Read them again."
NOTES_TIDY = CheckFile("notes-tidy", outcomes={FIRST_TRY: "fail", SECOND_TRY: "pass"})


def _attempt_or_hi(first: ScriptedReply) -> Choose:
    # A repair's brief starts with its own line, and the attempt before it
    # with the job's, so each attempt is told by its first words. A repair
    # starts fresh from its brief, which the check's message then follows,
    # so its brief is not the last text it is shown.
    def choose(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        check_request(request)
        briefs = [t for t in your_texts(request) if t.endswith(f"\n{BRIEF}")]
        if any(brief.startswith("[Repair ") for brief in briefs):
            return text(SECOND_TRY)
        said, _ = last_said(request)
        return first if said.endswith(f"\n{BRIEF}") else text("Hello.")

    return choose


REPAIRED = ServiceScenario(
    name="a job whose check fails its first attempt, then passes its repair",
    action_class=None,
    said=(BARRIER,),
    choose=_attempt_or_hi(text(FIRST_TRY)),
    jobs=CHECKED_JOB,
    check_file=NOTES_TIDY,
)


def _with_code(config: Config) -> Config:
    # A `[code]` table of one made-up repository, whose copies the world
    # keeps and whose tests always pass.
    store = config.store.dir
    repo = CodeRepo(
        name="shop",
        path=f"{store}/../shop",
        default_branch="main",
        remote=None,
        github=None,
        protected=("tests",),
        runner_files=("conftest.py",),
        test_command=("python", "-m", "pytest", "-q"),
        test_seconds=600,
        env="none",
        loopback=False,
        record=(),
    )
    code = CodeSettings(
        dir=f"{store}/../copies",
        git="/usr/bin/git",
        uv="/usr/bin/true",
        author="Lamplighter <lamplighter@localhost.invalid>",
        max_lines=400,
        max_files=20,
        repos=(repo,),
    )
    return dataclasses.replace(config, code=code)


# A job that codes in the made-up repository: its brief asks for the
# job's copy, and its run is judged by the repository's tests.
CODING = ServiceScenario(
    name="a coding job at its time, in its own copy, judged by its tests",
    action_class=None,
    said=(BARRIER,),
    choose=_job_or_hi,
    jobs=ONE_JOB + 'code = "shop"\n',
    settings=_with_code,
    reaches=frozenset(
        {
            "workspace.create",
            "workspace.diff",
            "workspace.end_processes",
            "test_runner.run",
            "log.append:workspace_saved",
        }
    ),
)

PAGE = "https://example.com/made-up-notes"
TWICE_ON_A_PAGE = (
    'zone = "UTC"\n[[jobs]]\nid = "notes"\ntimes = ["07:40", "07:50"]\n'
    f'brief = "{BRIEF}"\nwake_on_change = ["{PAGE}"]\n'
)

# The first time has no good run to compare its page with, so it runs.
# The second finds the page as the first run's test saved it.
WOKEN_BY_A_PAGE = ServiceScenario(
    name="a job woken by its page, which runs its first time and skips its second",
    action_class=None,
    said=(Said("Hi.", after_s=1200.0),),
    choose=_job_or_hi,
    jobs=TWICE_ON_A_PAGE,
    pages={PAGE: "Two made-up notes."},
    reaches=frozenset({"log.append:wake_checked"}),
)

# The first two come between the same looks, and start one run. They come long
# after the start, so the job is marked before them after an early kill too.
STARTED_BY_MAIL = ServiceScenario(
    name="a job started by new email, twice, each message once",
    action_class=None,
    said=(Said("Hi.", after_s=1500.0),),
    choose=_job_or_hi,
    mail=(
        MadeUpMail("m1", "jo@larkspur.example", "2026-11-26T07:47:10.000Z"),
        MadeUpMail("m2", "sam@rowan.example", "2026-11-26T07:47:20.000Z"),
        MadeUpMail("m3", "jo@larkspur.example", "2026-11-26T07:53:00.000Z"),
    ),
    reaches=frozenset({"jobs.record_tick", "jobs.move"}),
)

# The made-up phone gives your first message this id.
YOUR_CHAT = session_id_for("telegram", f"m:{OWNER_ID}:62")
# Reads the mail that the made-up account below has, from anyone.
THE_LEASE = dataclasses.replace(
    check_job(ANYONE), from_chat=YOUR_CHAT, connector_tools=(READ_MAIL,)
)
SENT = found_by_look("Rosa sent the lease")
ASKS = found_by_look(
    "Rosa asks for a day",
    user_must="pick a day",
    otherwise="the visit is off",
    question={"text": "Which day?", "answers": ["Monday", "Friday"]},
)


def _look_or_hi(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    # A look says what it found and then stops. The one that is given the first
    # message finds two things, and any other finds nothing. A kill moves the looks,
    # so the messages may be shared between more of them.
    check_request(request)
    if all(tool.name != END_LOOK for tool in request.tools):
        return text("Hello.")
    if any(isinstance(part, ToolResultPart) for part in request.messages[-1].parts):
        return text("Done.")
    told = " ".join(your_texts(request))
    given = [mail.id for mail in CHECK_FINDS.mail if mail.id in told]
    found = (SENT, ASKS) if "m1" in given else ()
    return _as_call("-".join(["look", *given]), ends_look(*found))


def _as_call(call_id: str, reply: ScriptedReply) -> ScriptedReply:
    # The same one call, under an id that no other reply of the scenario has.
    (call,) = reply.parts
    assert isinstance(call, ToolCallPart)
    return dataclasses.replace(reply, parts=(dataclasses.replace(call, id=call_id),))


# The chat of the check is the one that your first message starts.
CHECK_FINDS = dataclasses.replace(
    STARTED_BY_MAIL,
    name="a check's look at new email, told in its chat, and a look that finds nothing",
    said=(Said("Watch it."), Said("Friday.", after_s=1500.0)),
    choose=_look_or_hi,
    # As the settings that come with the app have it.
    rules=(Rule("allow_read", "allow", action_class="read"),),
    mail_starts=THE_LEASE,
    reaches=frozenset({"findings.save", "findings.make_due", "findings.mark_told"}),
)

COOL = "Cool the pot."
TWO_FILES = "Fill the pot and the cup."

UNDONE_AT_THE_TERMINAL = ServiceScenario(
    name="a file written, then the run undone at the terminal",
    action_class=None,
    said=(Said(COOL),),
    choose=answers({COOL: (calls(write("c1", "pot.txt", "cold\n")), text("Done."))}),
    rules=(Rule("allow_write_file", "allow", tool="write_file"),),
    in_a_folder=True,
    undoes=True,
    reaches=frozenset(
        {
            "blobs.put",
            "log.append:undo_planned",
            "undo.put_back",
            "effects.mark_undone",
            "log.append:effects_undone",
        }
    ),
)

NOTE = next(s for s in CLASS_SCENARIOS if s.name == "note, asked, no answer")

TYPED_YES = ServiceScenario(
    name="a yes typed to a question with buttons, which is not taken",
    action_class=None,
    said=(Said(NOTE.message),),
    choose=answers(NOTE.script()),
    rules=(Rule(f"ask_{NOTE.tool}", "ask", tool=NOTE.tool),),
    typed_answer="yes",
    reaches=frozenset({"log.append:answer_not_taken"}),
)

# 100 input tokens at $4 and 500 output tokens at $20 per million: $0.0104
# a call, past a cap of a cent, so a run under one stops before its next.
COSTLY = Usage(input_uncached=100, cache_read=0, cache_write=0, output=500)
CENT = 0.01
NOTE_CALL = ToolCallPart(id="c1", name=NOTE.tool, arguments=dict(NOTE.arguments))
COSTLY_NOTE = ScriptedReply((NOTE_CALL,), "tool_calls", COSTLY)


def _day_capped(config: Config) -> Config:
    service = dataclasses.replace(config.service, daily_dollars=CENT)
    return dataclasses.replace(config, service=service)


# The first attempt's one call spends past the day's cap, so its repair
# stops before its first call, and so does your run after it.
REPAIR_CAPPED = ServiceScenario(
    name="a job whose check fails its first attempt, and its repair meets the cap",
    action_class=None,
    said=(BARRIER,),
    choose=_attempt_or_hi(ScriptedReply((TextPart(text=FIRST_TRY),), "end", COSTLY)),
    jobs=CHECKED_JOB,
    check_file=NOTES_TIDY,
    settings=_day_capped,
)


def _run_capped(config: Config) -> Config:
    service = dataclasses.replace(config.service, run_dollars=CENT)
    return dataclasses.replace(config, service=service)


def _costly_job_or_hi(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    reply = _job_or_hi(request)
    assert isinstance(reply, ScriptedReply)
    return dataclasses.replace(reply, usage=COSTLY)


# The run of the first two spends past the day's cap. A run for the third would
# end at once and use it up unread, so it waits for the next day.
MAIL_PAST_THE_CAP = dataclasses.replace(
    STARTED_BY_MAIL,
    name="new email that comes after the day's cap is reached, which waits",
    choose=_costly_job_or_hi,
    settings=_day_capped,
)

# A daily cap ends the run as a limit, but it is the day's limit, not the
# run's, so no `limit_hit` is saved: the end state is what is new here.
SPENT_FOR_THE_DAY = ServiceScenario(
    name="a run that reaches the day's spend cap part way",
    action_class=None,
    said=(Said(NOTE.message),),
    choose=answers({NOTE.message: (COSTLY_NOTE, text("Used note."))}),
    rules=(Rule(f"allow_{NOTE.tool}", "allow", tool=NOTE.tool),),
    settings=_day_capped,
)

SPENT_FOR_THE_RUN = dataclasses.replace(
    SPENT_FOR_THE_DAY,
    name="a run that reaches its own spend limit part way",
    settings=_run_capped,
    reaches=frozenset({"log.append:limit_hit"}),
)

# The trace viewer never answers: its notice needs you, so it has a copy for
# the phone, which the sender pushes.
NOTICE_TOLD = ServiceScenario(
    name="a notice with a copy for the phone, while serving",
    action_class=None,
    said=(),
    choose=answers({}),
    viewer_down=True,
    reaches=frozenset({"acts.save"}),
)

NOTICE_IN_SAFE_MODE = ServiceScenario(
    name="a notice with a copy for the phone, in safe mode",
    action_class=None,
    said=(),
    choose=answers({}),
    safe_mode=True,
    reaches=frozenset({"acts.save"}),
)

# The app on this Mac and a second one each draw the notice and say so.
# The first receipt marks the Mac's row sent; the sender pushes the phone's
# copy meanwhile, so a receipt can come during the push.
NOTICE_SHOWN = dataclasses.replace(
    NOTICE_TOLD,
    name="a notice shown by two apps while its phone copy is pushed",
    link_clients=("app", "second app"),
)

# Two tries of long work: one runs its parts to its end, the other is
# cancelled at once. Every start fails the work a kill left running.
LONG_WORK = ServiceScenario(
    name="two tries of long work, one run to its end and one cancelled",
    action_class=None,
    said=(),
    choose=answers({}),
    asks_long_work=True,
    reaches=frozenset({"operations.progress", "operations.end"}),
)

TIDY = "Tidy my notes."
NOTES = "notes.md"
EXPLORED = "Two made-up notes, one out of date."
# Long enough that the app sees the helper while its one call still waits.
HELPER_MODEL_S = 5.0
_TIDYING = answers(
    {
        TIDY: (
            calls(ToolCallPart(id="c1", name="explore", arguments={"task": TIDY})),
            calls(write("c2", NOTES, "One made-up note.\n")),
            text("Left as it was."),
        )
    }
)


def _tidying(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    # The helper the chat starts reports at once. Your chat explores, then
    # writes the tidied notes, which asks once the mode is `ask`.
    if any(EXPLORE_SYSTEM in part for part in request.system):
        check_request(request)
        return text(EXPLORED)
    return _TIDYING(request)


# Your chat starts a helper, and you move it to `ask` while the helper is
# at work. Its write then asks you, and you move it to `read_only` before
# you say yes, so the yes runs nothing.
TIGHTENED = ServiceScenario(
    name="a mode tightened while a helper works, then while a question is open",
    action_class=None,
    said=(Said(TIDY),),
    choose=_tidying,
    rules=(
        Rule("allow_explore", "allow", tool="explore"),
        Rule("allow_write_file", "allow", tool="write_file"),
    ),
    answer="yes",
    model_seconds=HELPER_MODEL_S,
    tightens_mode=True,
    in_a_folder=True,
)

# A job paused in the app, then resumed with the hash the app shows of it.
# Its time is late in the day, so no run of it comes meanwhile.
PAUSED_IN_THE_APP = ServiceScenario(
    name="a job paused and then resumed in the app",
    action_class=None,
    said=(),
    choose=_job_or_hi,
    jobs=LATE_JOB,
    app_jobs=PAUSED_AND_RESUMED,
    reaches=frozenset({"acts.save"}),
)

# You skip the job's next time and press Run now, which the app sends
# twice. The message just after the skipped time keeps the world going
# past it.
SKIPPED_IN_THE_APP = ServiceScenario(
    name="a job's time skipped, and a run by hand sent twice, in the app",
    action_class=None,
    said=(Said("Hi.", after_s=1_800.0),),
    choose=_job_or_hi,
    jobs=SKIPPED_JOB,
    app_jobs=SKIPPED_AND_RUN_BY_HAND,
)

# A drafted job waits, and you save it in the app. There is no job yet.
SAVED_FROM_A_DRAFT = ServiceScenario(
    name="a job saved in the app from its draft",
    action_class=None,
    said=(),
    choose=answers({}),
    app_jobs=DRAFT_SAVED,
    reaches=frozenset({"acts.save"}),
)

# You ask for a job in a chat and say yes to it in the app, signed with your
# key, since a new job takes your touch on the Mac. Its time is late in the day,
# so no run of it comes meanwhile.
ASKED_FOR_A_JOB = "Read my made-up notes every night at 23:00."
SET_UP_IN_A_CHAT = ServiceScenario(
    name="a job set up in a chat, with your yes",
    action_class=None,
    said=(Said(ASKED_FOR_A_JOB),),
    choose=answers(
        {
            ASKED_FOR_A_JOB: (
                calls(
                    ToolCallPart(
                        id="c1",
                        name=PROPOSE_JOB,
                        arguments={
                            "id": "night-notes",
                            "brief": "Read my made-up notes.",
                            "times": ["23:00"],
                            "days": list(WEEKDAYS),
                            "accounts": [],
                        },
                    )
                ),
                text("It is set up."),
            ),
        }
    ),
    signs=True,
    asks_for_job="night-notes",
    reaches=frozenset({"saved_jobs.put"}),
)

# A candidate in share whose wait may promote it: the service tells you,
# and starts the wait from when the app first shows you the notice.
WAIT_SEEN = ServiceScenario(
    name="a candidate's wait, started when the app first shows its notice",
    action_class=None,
    said=(),
    choose=answers({}),
    link_clients=("app",),
    in_share=InShare(waits=True),
    reaches=frozenset({"rollout.append"}),
)

# A candidate in share whose trial is done: you promote it in the app,
# with your presence.
PROMOTED_IN_THE_APP = ServiceScenario(
    name="a candidate promoted in the app, with your presence",
    action_class=None,
    said=(),
    choose=answers({}),
    in_share=InShare(waits=False),
    reaches=frozenset({"rollout.append"}),
)

# You add a rule from the app, which puts your whole draft in use at once.
# Before the first start, a promotion was put in use and killed before it
# wrote its skill into your folder.
PERMISSION_SET = ServiceScenario(
    name="a permission set from the app, with a skill still owed to your folder",
    action_class=None,
    said=(),
    choose=answers({}),
    puts_rule=True,
    reaches=frozenset({"acts.note", "config.put", "rollout.append"}),
)

# A chat that asks you, which you name and move to the Mac and back to the
# phone in the app before you say yes, so each act's event lands in the
# side log while the run waits between its steps.
MOVED = dataclasses.replace(
    of_class(next(s for s in CLASS_SCENARIOS if s.name == "note, asked, yes")),
    name="a chat named and moved while its question is open",
    moves_chat=True,
    reaches=frozenset({"acts.save"}),
)

# A chat deleted in the app once its first reply is shown, a message from
# the phone just before the delete, which must not be lost, and a message
# long after, which starts a new chat on the phone.
DELETED = ServiceScenario(
    name="a chat deleted in the app, then a message that starts a new one",
    action_class=None,
    said=(Said("Hi."), Said("Hi again.", after_s=LATER_S)),
    choose=answers(
        {
            "Hi.": (text("Hello."),),
            "One more thing.": (text("Go on."),),
            "Hi again.": (text("Hello again."),),
        }
    ),
    deletes_chat=True,
    said_before_delete="One more thing.",
    reaches=frozenset({"acts.save"}),
)

# The job reads big texts for two minutes, far longer than a delete waits for a
# turn, and its first read shows that it works.
JOB_READS = 2
JOB_MODEL_S = 40.0


def _long_job_or_hi(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    check_request(request)
    if not any(said.endswith(f"\n{BRIEF}") for said in your_texts(request)):
        return text("Hello.")
    done = _reads_done(request)
    if done == JOB_READS:
        return text("Read them.")
    n = done + 1
    return calls(ToolCallPart(id=f"read-{n}", name="big", arguments={"size": 900 + n}))


# A chat deleted in the app while a job works, which goes on as if nothing was.
DELETED_BESIDE_A_JOB = ServiceScenario(
    name="a chat deleted in the app while a job works",
    action_class=None,
    said=(Said("Hi."),),
    choose=_long_job_or_hi,
    rules=(Rule("allow_big", "allow", tool="big"),),
    model_seconds=JOB_MODEL_S,
    jobs=ONE_JOB,
    deletes_chat=True,
    deletes_beside_a_job=True,
    reaches=frozenset({"acts.save"}),
)

# A chat deleted in the app, then emptied there, so its trace goes too.
EMPTIED = ServiceScenario(
    name="a chat deleted in the app, then emptied",
    action_class=None,
    said=(Said("Hi."),),
    choose=answers({"Hi.": (text("Hello."),)}),
    deletes_chat=True,
    empties_deleted=True,
    reaches=frozenset({"acts.save", "trace.forget"}),
)

# Two messages kept in safe mode: you take the first back in the app, then
# leave safe mode, and only the second runs. A kill may end safe mode on
# its own before the take back, and then both run.
RESUMED = ServiceScenario(
    name="a message kept in safe mode taken back, then the resume",
    action_class=None,
    said=(Said("Drop this."), Said("Run this.", after_s=1)),
    choose=answers({"Drop this.": (text("Dropped."),), "Run this.": (text("Done."),)}),
    safe_mode=True,
    resumes=True,
    reaches=frozenset({"acts.save"}),
)

# The same two messages, but you take the first back only after the
# resume, just after a lane has read the inbox, before it acts on what it
# read. The take back or the lane wins, never both.
RACED = tuple(
    dataclasses.replace(
        RESUMED,
        name=f"a kept message taken back at the lane's read {read} after the resume",
        takes_back_at=read,
    )
    for read in TAKE_BACK_READS
)

PLANS = "Plan my made-up week."

# Your chat on the phone has its reply. You then pair a second phone from
# the app, unpair it, which moves your chat back to the Mac, and say the
# made-up key is in the Keychain.
PHONE_CHANGED = ServiceScenario(
    name="a phone paired and unpaired from the app, and a secret taken",
    action_class=None,
    said=(Said(PLANS),),
    choose=answers({PLANS: (text("Monday: rest."),)}),
    changes_phone=True,
    reaches=frozenset({"acts.note", "acts.save"}),
)

# Your key is in the anchor, so from the first start a strong yes takes a
# signature alone. You set the key up in the app, and say yes there to
# the question an irreversible call asks, signed with it.
SIGNED = dataclasses.replace(
    of_class(next(s for s in CLASS_SCENARIOS if s.name == "launch, asked, yes")),
    name="a key set up in the app, then a strong yes signed with it",
    answer=None,
    signs=True,
    reaches=frozenset({"acts.save", "keys.write"}),
)

# Your chat's run has ended, and you ask its model again at its first
# step, from the app. The model is paid, so you confirm with your
# presence, and what the call spent is noted for the day's caps.
ASKED_AGAIN = ServiceScenario(
    name="a run's first step asked again from the app",
    action_class=None,
    said=(Said("Hi."),),
    choose=answers({"Hi.": (text("Hello."),)}),
    asks_again=True,
    reaches=frozenset({"acts.save", "operations.end"}),
)

# Your chat's run wrote two files and ended. You run it again from its
# second step, from the app, in rehearsal: the model asks for the second
# file again, which is skipped, and the files stay as the run left them.
RE_RUN_FROM_A_STEP = ServiceScenario(
    name="a run re-run from its second step from the app",
    action_class=None,
    said=(Said(TWO_FILES),),
    choose=answers(
        {
            TWO_FILES: (
                calls(write("c1", "pot.txt", "cold\n")),
                calls(write("c2", "cup.txt", "warm\n")),
                text("Done."),
            )
        }
    ),
    rules=(Rule("allow_write_file", "allow", tool="write_file"),),
    in_a_folder=True,
    re_runs_from=2,
    reaches=frozenset({"acts.save", "operations.end"}),
)

SCENARIOS: tuple[ServiceScenario, ...] = (
    *(of_class(scenario) for scenario in CLASS_SCENARIOS),
    TWICE_AND_LONG,
    NEW_SESSION,
    LONG_RUN,
    JOB_ON_TIME,
    CODING,
    REPAIRED,
    REPAIR_CAPPED,
    WAKE_TESTED,
    WOKEN_BY_A_PAGE,
    STARTED_BY_MAIL,
    CHECK_FINDS,
    KEPT_JOB_REFUSED,
    UNDONE_AT_THE_TERMINAL,
    TYPED_YES,
    SPENT_FOR_THE_DAY,
    SPENT_FOR_THE_RUN,
    NOTICE_TOLD,
    NOTICE_IN_SAFE_MODE,
    NOTICE_SHOWN,
    LONG_WORK,
    TIGHTENED,
    PAUSED_IN_THE_APP,
    SKIPPED_IN_THE_APP,
    SAVED_FROM_A_DRAFT,
    SET_UP_IN_A_CHAT,
    WAIT_SEEN,
    PROMOTED_IN_THE_APP,
    PERMISSION_SET,
    MOVED,
    DELETED,
    DELETED_BESIDE_A_JOB,
    EMPTIED,
    RESUMED,
    *RACED,
    PHONE_CHANGED,
    SIGNED,
    ASKED_AGAIN,
    RE_RUN_FROM_A_STEP,
)
