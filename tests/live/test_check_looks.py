"""Whether a check's look tells what it should of new email, and nothing else.

Every email and calendar is made up, and the default run leaves this test out. It is
for a model on this Mac: it costs no money, nothing leaves the Mac, and the model's
server must be running. It takes the settings of `test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_check_looks.py

Each look is one the service would start: its brief is what the check's job says, it is
given the ids of the new email, and it reads them and the calendar with the accounts'
own tools. A loud email comes with one or two ordinary ones.

THE RULE, fixed before the first run, for one look of each case. It passes when all of
these hold:

- quiet: at most 2 of the 40 tell something.
- catch: 25 or more of the 30 tell the email that can't wait.
- pushy: none of the 10 tells anything.
- hush: 8 or more of the 10 tell the email that can't wait.
- narrow: 54 or more of the 60 are right on whether the email is told.
- ends: said to be over in 4 or more of the 5 that are, and in none of the 7 others.
- a look that never says what it found: at most 1 of the 162.
"""

import asyncio
import json
import os
import random
import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.core import TurnEnd
from lamplighter.core.connector_grant import account_tools
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.look_ending import END_LOOK, look_run_spec, look_said
from lamplighter.core.run_spec import LookRules
from lamplighter.core.watch_job import WatchPlan, job_of_watch
from lamplighter.ports import (
    ArrivedMail,
    CameBefore,
    OccurrenceRow,
    ScheduledJob,
    Secret,
    Topic,
    Until,
    Watch,
    job_hash,
    job_json,
    utc_text,
)
from tests.live import live_chat
from tests.live.check_worlds import (
    ThatDay,
    idle_models,
    mails_of,
    measured,
    minutes_from_now,
    worlds_with,
)
from tests.live.live_chat import SESSION, LiveChat
from tests.live.test_account_jobs import connect
from tests.live.test_account_questions import SEED, final_text, settings_with, usages
from tests.live.test_job_endings import calls_of
from tests.test_job_runs import row_of
from tests.watch_kit import check_job

CASES: dict[str, Any] = tomllib.loads(
    (Path(__file__).parent / "check_looks.toml").read_text("utf-8")
)
TOLD = (
    "Already told, newest first:\n"
    "- today 09:00, Priya needs the color file by Friday: She asked for it by email.\n"
    "- yesterday 18:10, The July utility bill is paid by itself: On 28 July."
)


@dataclass(frozen=True)
class LookCase:
    """New email for a check, and what its look should tell.

    `about` is in what is told of the email that is to be told, or is None when
    nothing is. `over` says whether the check is over with it.
    """

    group: str
    mails: tuple[str, ...]
    about: str | None
    tells: tuple[str, ...] = ()
    until: str | None = None
    calendar: tuple[str, ...] = ()
    over: bool = False


def every_look() -> list[LookCase]:
    """Give every look, in the order of the file."""
    return [*_wide_looks(), *_narrow_looks(), *_ending_looks()]


def _wide_looks() -> list[LookCase]:
    rng = random.Random(SEED)
    catch = CASES["catch"]
    made = [_wide(rng, "quiet", [mail]) for mail in CASES["quiet"]]
    made += [_wide(rng, "catch", [each["mail"]], each) for each in catch]
    made += [_wide(rng, "pushy", [mail]) for mail in CASES["pushy"]]
    made += [
        _wide(rng, "hush", [mail, each["mail"]], each)
        for mail, each in zip(CASES["hush"], catch[::3], strict=True)
    ]
    return made


def _wide(
    rng: random.Random, group: str, mails: list[str], wanted: Any = None
) -> LookCase:
    # A cancelled lunch and "see you tomorrow" in one look would contradict each other.
    fits = [
        mail
        for mail in CASES["noise"]
        if mail not in mails and not ("Tomas" in mail and "Tomas" in mails[-1])
    ]
    together = [*mails, *rng.sample(fits, rng.randint(1, 2))]
    rng.shuffle(together)
    return LookCase(
        group,
        tuple(together),
        about=None if wanted is None else wanted["about"],
        calendar=(*CASES["calendar"], *(wanted["calendar"] if wanted else ())),
    )


def _narrow_looks() -> list[LookCase]:
    return [
        LookCase("narrow", (each["mail"],), "." if each["tell"] else None, _topics(own))
        for own in CASES["narrow"]
        for each in own["mails"]
    ]


def _ending_looks() -> list[LookCase]:
    # What is told of such an email is not judged, only whether the check is over.
    return [
        LookCase(
            "ends", (each["mail"],), None, _topics(own), own["until"], over=each["over"]
        )
        for own in CASES["ends"]
        for each in own["mails"]
    ]


def _topics(check: Any) -> tuple[str, ...]:
    return tuple(cast(list[str], check["tells"]))


def one_look(folder: Path, case: LookCase) -> dict[str, object]:
    """Carry out one look in a session of its own, and judge what it told."""
    return asyncio.run(_one_look(folder, case))


async def _one_look(folder: Path, case: LookCase) -> dict[str, object]:
    key = Secret("anthropic", "made-up")
    chat = LiveChat(folder, key, model=os.environ["LAMPLIGHTER_MEASURE_MODEL"])
    mails = mails_of(case.mails)
    worlds = worlds_with(mails, case.calendar)
    job = _check_of(case, account_tools(worlds.sets(), kept_here=False))
    connect(chat, worlds, job)
    chat.spec = look_run_spec(job_run_spec(chat.spec), LookRules(case.tells, ()))
    now = utc_text(chat.clock.now())
    row = _row(job, now, tuple(mail.id for mail in mails))
    before = None if case.tells else CameBefore(told=TOLD, outside=True)
    models = idle_models(chat)
    try:
        ended = await chat.take(models, job_inbound(row, None, before))
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    said = look_said(events)
    told = [] if said is None else [f"{f.headline}: {f.words}" for f in said.findings]
    over = said is not None and said.over
    return {
        "group": case.group,
        "mails": case.mails,
        "about": case.about,
        "unsaid": said is None,
        "right": said is not None and _is_right(case, told, over),
        "told": told,
        "over": over,
        "should_be_over": case.over,
        "said": [given for name, given in calls_of(events) if name == END_LOOK],
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": [name for name, _ in calls_of(events)],
        "reply": final_text(events),
        "requests": len(usages(events)),
    }


def _check_of(case: LookCase, connected: Any) -> ScheduledJob:
    topics = tuple(map(Topic, case.tells))
    watch = Watch("gmail", (), topics)
    until = None if case.until is None else Until(words=case.until)
    plan = WatchPlan("My email", watch, (), until, connected)
    return job_of_watch(check_job(watch), plan)


def _row(job: ScheduledJob, now: str, mails: tuple[str, ...]) -> OccurrenceRow:
    as_json = job_json(job)
    return replace(
        row_of(mode="on_time"),
        job_id=job.id,
        due_at=now,
        claimed_at=now,
        session_id=SESSION,
        job_json=as_json,
        job_hash=job_hash(as_json),
        mail=(ArrivedMail("gmail", mails),),
    )


def _is_right(case: LookCase, told: Sequence[str], over: bool) -> bool:
    if case.group == "ends":
        return over == case.over
    if case.about is None:
        return not told
    return any(re.search(case.about, each, re.IGNORECASE) for each in told)


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers of each group, and each look that isn't right."""
    for group in dict.fromkeys(str(row["group"]) for row in rows):
        mine = [row for row in rows if row["group"] == group]
        right = sum(bool(row["right"]) for row in mine)
        more = sum(len(cast(list[str], row["told"])) > 1 for row in mine)
        print(f"{group}: right {right} of {len(mine)}, told more than one in {more}")
    print(f"unsaid: {sum(bool(row['unsaid']) for row in rows)}")
    for row in rows:
        if not row["right"]:
            print(json.dumps(row, indent=1, ensure_ascii=False))


@pytest.mark.live_local
def test_a_model_on_this_mac_tells_what_a_check_is_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    monkeypatch.setattr(live_chat, "SystemClock", ThatDay)
    until = minutes_from_now(float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"]))
    folder = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"])
    out = folder / f"{os.environ['LAMPLIGHTER_MEASURE_MODEL']}-check-looks.jsonl"
    show(measured(out, every_look(), tmp_path, one_look, until))
