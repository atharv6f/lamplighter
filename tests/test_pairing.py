"""`telegram pair` on the fake Bot API: the code, from a private chat, confirmed."""

import asyncio
import io
import os
import shutil
import stat
import zoneinfo
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.telegram.pairing import PAIR_WAIT_S, PAIRED_LINE, PairingBot
from lamplighter.app.main import main
from lamplighter.app.owner import OWNER_FILE, Owner, read_owner, write_owner, zone_of
from lamplighter.app.single_instance import lock_store
from lamplighter.app.telegram_pair import (
    BAD_TOKEN,
    CONFIRM,
    NO_CODE,
    PAIRED,
    SERVICE_RUNNING,
    SETTINGS_RESET,
    TOO_MANY_WRONG,
    PairParts,
    pair,
)
from lamplighter.ports import Failure, Secret
from tests.fake_bot_api import (
    BOT_NAME,
    GROUP_ID,
    OWNER_ID,
    STRANGER_ID,
    TOKEN,
    FakeBotApi,
)
from tests.fake_clock import FakeClock

CODE = "042917"
ZONE = "Pacific/Chatham"


@dataclass
class Session:
    """One run of the command: the fake Bot API, what it printed, what it asked."""

    folder: Path
    api: FakeBotApi = field(default_factory=lambda: FakeBotApi(FakeClock()))
    answers: list[str] = field(default_factory=lambda: ["y"])
    asked: list[str] = field(default_factory=lambda: [])
    token: str | None = TOKEN
    out: io.StringIO = field(default_factory=io.StringIO)
    errors: io.StringIO = field(default_factory=io.StringIO)

    sent_after_code: list[Callable[[FakeBotApi], object]] = field(
        default_factory=lambda: []
    )
    also_after_poll: Callable[[], None] = lambda: None

    def __post_init__(self) -> None:
        self.api.ends_when_empty = False
        self.api.after_poll = self._after_poll

    def later(self, send: Callable[[FakeBotApi], object]) -> None:
        """Send this once the code is shown, as a person reading it would."""
        self.sent_after_code.append(send)

    def _after_poll(self) -> None:
        if "Send this code" in self.out.getvalue():
            for send in self.sent_after_code:
                send(self.api)
            self.sent_after_code.clear()
        self.also_after_poll()

    def run(self, zone: str = ZONE) -> int:
        secrets = FakeSecrets({} if self.token is None else {"telegram": self.token})

        def bot(token: Secret) -> PairingBot:
            return PairingBot(token, self.api.clock, self.api.transport)

        def ask(question: str) -> str:
            self.asked.append(question)
            return self.answers.pop(0)

        parts = PairParts(
            secrets=secrets,
            bot=bot,
            new_code=lambda: CODE,
            ask=ask,
            out=self.out,
            errors=self.errors,
        )
        return asyncio.run(pair(self.folder, zone, parts))

    def owner(self) -> Owner:
        found = read_owner(self.folder)
        assert not isinstance(found, Failure)
        return found


@pytest.fixture
def session(tmp_path: Path) -> Session:
    return Session(tmp_path)


def test_the_code_from_your_private_chat_pairs_once_you_confirm(
    session: Session,
) -> None:
    session.later(lambda api: api.message(CODE, username="made_up_you"))
    assert session.run() == 0
    assert session.owner() == Owner(telegram_user_id=OWNER_ID, zone=ZONE)
    printed = session.out.getvalue().splitlines()
    assert printed == [
        f"Send this code to @{BOT_NAME} from your Telegram account: {CODE}",
        "The code came from Made.",
        PAIRED,
    ]
    assert session.asked == [CONFIRM]
    (paired,) = session.api.calls_of("sendMessage")
    assert paired.body == {"chat_id": OWNER_ID, "text": PAIRED_LINE}


def test_the_file_is_yours_alone(session: Session) -> None:
    session.later(lambda api: api.message(CODE))
    assert session.run() == 0
    mode = stat.S_IMODE(os.stat(session.folder / OWNER_FILE).st_mode)
    assert mode == 0o600
    assert not (session.folder / f"{OWNER_FILE}.new").exists()


@pytest.mark.parametrize("typed", ["n", "", "yes", "Y", " no "])
def test_anything_but_y_changes_nothing(session: Session, typed: str) -> None:
    session.later(lambda api: api.message(CODE))
    session.answers = [typed]
    assert session.run() == 1
    assert session.owner() == Owner()
    assert session.api.calls_of("sendMessage") == []


def test_the_code_is_confirmed_with_telegram_only_after_the_file_is_saved(
    session: Session,
) -> None:
    sent: list[int] = []
    session.later(lambda api: sent.append(api.message(CODE)["update_id"]))
    saved_at_confirm: list[bool] = []

    def noted() -> None:
        offset = session.api.calls_of("getUpdates")[-1].body.get("offset")
        if sent and offset == sent[0] + 1:
            saved_at_confirm.append((session.folder / OWNER_FILE).exists())

    session.also_after_poll = noted
    assert session.run() == 0
    assert saved_at_confirm == [True]


def test_a_code_from_a_chat_that_is_not_private_is_not_the_code(
    session: Session,
) -> None:
    session.later(
        lambda api: api.message(CODE, sender=OWNER_ID, chat=GROUP_ID, chat_type="group")
    )
    session.later(lambda api: api.message(CODE, sender=STRANGER_ID))
    assert session.run() == 0
    assert session.owner() == Owner(telegram_user_id=STRANGER_ID, zone=ZONE)


def test_five_private_messages_that_are_not_the_code_end_the_pairing(
    session: Session,
) -> None:
    for guess in ["000000", "111111", f"{CODE}0", None, "222222"]:
        session.later(lambda api, guess=guess: api.message(guess, sender=STRANGER_ID))
    session.later(lambda api: api.message(CODE))
    assert session.run() == 1
    assert TOO_MANY_WRONG in session.errors.getvalue()
    assert session.owner() == Owner() and session.asked == []


def test_four_wrong_codes_and_messages_elsewhere_still_leave_the_code_its_chance(
    session: Session,
) -> None:
    for guess in ["000000", "111111", "222222", "333333"]:
        session.later(lambda api, guess=guess: api.message(guess, sender=STRANGER_ID))
    for _ in range(3):
        session.later(
            lambda api: api.message("Hello.", chat=GROUP_ID, chat_type="group")
        )
    session.later(lambda api: api.press("y:0123456789abcdef"))
    session.later(lambda api: api.message(f"  {CODE}\n"))
    assert session.run() == 0
    assert session.owner() == Owner(telegram_user_id=OWNER_ID, zone=ZONE)


def test_messages_waiting_before_the_code_was_shown_do_not_count(
    session: Session,
) -> None:
    for guess in ["Hello.", "Are you there?", "Hi", "Hey", "Hello?"]:
        session.api.message(guess)
    session.later(lambda api: api.message(CODE))
    assert session.run() == 0
    assert session.owner() == Owner(telegram_user_id=OWNER_ID, zone=ZONE)


def test_no_code_in_ten_minutes_changes_nothing(session: Session) -> None:
    assert session.run() == 1
    assert NO_CODE in session.errors.getvalue()
    assert session.owner() == Owner()
    waited = session.api.clock.seconds
    assert PAIR_WAIT_S <= waited < PAIR_WAIT_S + 60


def test_a_poll_that_did_not_get_through_is_tried_again(session: Session) -> None:
    def troubles(api: FakeBotApi) -> None:
        api.break_with("getUpdates", httpx.ConnectError("made-up"))
        api.break_with("getUpdates", httpx.ReadTimeout("made-up"))
        api.refuse("getUpdates", 429, parameters={"retry_after": 3})

    def code_after_the_waits() -> None:
        if len(session.api.clock.slept) == 3 and not session.api.queue:
            session.api.message(CODE)

    session.later(troubles)
    session.also_after_poll = code_after_the_waits
    assert session.run() == 0
    assert session.api.clock.slept == [2.0, 2.0, 3.0]


def test_a_poll_refused_for_another_reason_ends_the_pairing(session: Session) -> None:
    session.later(lambda api: api.refuse("getUpdates", 409))
    assert session.run() == 1
    assert "Another program is reading" in session.errors.getvalue()
    assert session.owner() == Owner()


def test_a_refused_token_changes_nothing(session: Session) -> None:
    session.api.refuse("getMe", 401)
    assert session.run() == 1
    assert "The Telegram token was refused." in session.errors.getvalue()
    assert session.owner() == Owner()


def test_pairing_keeps_your_other_settings(session: Session) -> None:
    write_owner(session.folder, Owner(zone="UTC", notices_to_phone=False))
    session.later(lambda api: api.message(CODE))
    assert session.run() == 0
    assert session.owner() == Owner(
        telegram_user_id=OWNER_ID, zone=ZONE, notices_to_phone=False
    )


def test_pairing_over_a_file_it_cannot_read_says_what_it_resets(
    session: Session,
) -> None:
    (session.folder / OWNER_FILE).write_text("v = 2\nnotices_to_phone = 1\n")
    session.later(lambda api: api.message(CODE))
    assert session.run() == 0
    assert SETTINGS_RESET in session.errors.getvalue()
    assert session.owner() == Owner(telegram_user_id=OWNER_ID, zone=ZONE)


def test_a_second_pairing_replaces_the_first(session: Session) -> None:
    write_owner(session.folder, Owner(telegram_user_id=STRANGER_ID, zone="UTC"))
    session.later(lambda api: api.message(CODE))
    assert session.run() == 0
    assert session.owner() == Owner(telegram_user_id=OWNER_ID, zone=ZONE)


def test_pairing_is_refused_while_the_service_holds_the_store(
    session: Session,
) -> None:
    held = lock_store(session.folder)
    assert held is not None
    try:
        session.later(lambda api: api.message(CODE))
        assert session.run() == 1
    finally:
        os.close(held)
    assert SERVICE_RUNNING in session.errors.getvalue()
    assert session.api.calls == []


@pytest.mark.parametrize("zone", ["localtime", "Mars/Olympus", "../etc", ""])
def test_a_zone_that_is_not_a_zone_name_is_refused(session: Session, zone: str) -> None:
    assert session.run(zone) == 1
    assert "is not a time zone name" in session.errors.getvalue()
    assert session.api.calls == []


@pytest.mark.parametrize(
    ("token", "said"),
    [
        (None, "security add-generic-password -U -s lamplighter -a telegram -w"),
        ("4242:short", BAD_TOKEN),
    ],
)
def test_a_missing_token_or_one_of_the_wrong_form_is_refused(
    session: Session, token: str | None, said: str
) -> None:
    session.token = token
    assert session.run() == 1
    assert said in session.errors.getvalue()
    assert session.api.calls == []
    assert "short" not in session.errors.getvalue()


# The owner file.


def test_an_owner_written_is_read_back(tmp_path: Path) -> None:
    write_owner(tmp_path, Owner(telegram_user_id=2**52, zone="America/Havana"))
    assert read_owner(tmp_path) == Owner(telegram_user_id=2**52, zone="America/Havana")


def test_how_new_chats_answer_is_written_and_read_back(tmp_path: Path) -> None:
    owner = Owner(default_thinking="deep", default_answers="short")
    write_owner(tmp_path, owner)
    assert read_owner(tmp_path) == owner


def test_when_the_phone_was_paired_is_written_and_read_back(tmp_path: Path) -> None:
    paired = Owner(telegram_user_id=5, phone_paired_at="2026-12-17T09:30:00.000Z")
    write_owner(tmp_path, paired)
    assert (
        'paired_at = "2026-12-17T09:30:00.000Z"' in (tmp_path / OWNER_FILE).read_text()
    )
    assert read_owner(tmp_path) == paired


def test_a_pairing_time_with_no_account_is_no_pairing(tmp_path: Path) -> None:
    (tmp_path / OWNER_FILE).write_text(
        'v = 2\n[phone]\npaired_at = "2026-12-17T09:30:00.000Z"\n'
    )
    assert read_owner(tmp_path) == Owner()


def test_a_copy_left_by_a_kill_is_made_yours_alone_before_it_is_written(
    tmp_path: Path,
) -> None:
    left = tmp_path / f"{OWNER_FILE}.new"
    left.write_text("half")
    left.chmod(0o644)
    write_owner(tmp_path, Owner(telegram_user_id=5, zone="UTC"))
    assert stat.S_IMODE(os.stat(tmp_path / OWNER_FILE).st_mode) == 0o600
    assert read_owner(tmp_path) == Owner(telegram_user_id=5, zone="UTC")


def test_an_owner_file_the_drive_refuses_is_said_and_not_paired(
    session: Session,
) -> None:
    # A folder in the file's place makes the rename fail, even for root.
    (session.folder / OWNER_FILE).mkdir()
    session.later(lambda api: api.message(CODE))
    assert session.run() == 1
    assert "could not be saved" in session.errors.getvalue()
    assert PAIRED not in session.out.getvalue().splitlines()
    assert session.api.calls_of("sendMessage") == []


def test_a_folder_that_is_not_there_is_unavailable(tmp_path: Path) -> None:
    found = write_owner(tmp_path / "gone", Owner(telegram_user_id=5, zone="UTC"))
    assert isinstance(found, Failure)
    assert (found.kind, found.effect) == ("unavailable", "unknown")


def test_no_owner_file_is_every_default_and_no_phone(tmp_path: Path) -> None:
    assert read_owner(tmp_path) == Owner(
        telegram_user_id=None, zone=None, notices_to_phone=True
    )


def test_a_file_of_the_first_version_is_read_with_the_defaults(tmp_path: Path) -> None:
    (tmp_path / OWNER_FILE).write_text('v = 1\ntelegram_user_id = 5\nzone = "UTC"\n')
    assert read_owner(tmp_path) == Owner(
        telegram_user_id=5, zone="UTC", notices_to_phone=True
    )


@pytest.mark.parametrize(
    "owner",
    [
        Owner(),
        Owner(zone="Asia/Kolkata", notices_to_phone=False),
        Owner(telegram_user_id=7, notices_to_phone=False),
        Owner(default_mode="read_only"),
        Owner(zone="Asia/Kolkata", day_follows_zone=True),
        Owner(stay_awake=True),
        Owner(trace_port=7007),
        Owner(keep_here=True, keep_here_since="2026-11-25T18:00:00.000Z"),
        Owner(keep_here=True),
        Owner(paused_since="2026-11-25T18:00:00.000Z"),
    ],
)
def test_settings_with_no_phone_or_no_zone_are_read_back(
    tmp_path: Path, owner: Owner
) -> None:
    assert write_owner(tmp_path, owner) is None
    assert read_owner(tmp_path) == owner


def test_a_first_version_file_is_written_again_as_the_second(tmp_path: Path) -> None:
    (tmp_path / OWNER_FILE).write_text('v = 1\ntelegram_user_id = 5\nzone = "UTC"\n')
    found = read_owner(tmp_path)
    assert not isinstance(found, Failure)
    write_owner(tmp_path, found)
    assert (tmp_path / OWNER_FILE).read_text() == (
        'v = 2\nzone = "UTC"\ndefault_mode = "auto"\n'
        'default_thinking = "normal"\ndefault_answers = "normal"\n'
        "notices_to_phone = true\n"
        "day_follows_zone = false\nstay_awake = false\n"
        "tell_questions = true\ntell_job_trouble = true\n"
        "tell_job_news = true\ntell_long_answers = true\n"
        'authentication = "sensitive"\n\n'
        "[phone]\ntelegram_user_id = 5\n"
    )


@pytest.mark.parametrize(
    "text",
    [
        'v = 2\ntelegram_user_id = 5\nzone = "UTC"\n',
        "v = 3\n",
        'v = true\ntelegram_user_id = 5\nzone = "UTC"\n',
        'v = 1.0\ntelegram_user_id = 5\nzone = "UTC"\n',
        "v = 2.0\n",
        "v = 2\nnotices_to_phone = 1\n",
        "v = 2\nnotice_to_phone = false\n",
        "v = 2\nday_follows_zone = 'yes'\n",
        'v = 2\nauthentication = "often"\n',
        "v = 2\nauthentication = true\n",
        "v = 2\nstay_awake = 1\n",
        "v = 2\ntrace_port = 0\n",
        "v = 2\ntrace_port = 65536\n",
        "v = 2\ntrace_port = true\n",
        "v = 2\ntrace_port = '7007'\n",
        "v = 2\nkeep_here = 'yes'\n",
        "v = 2\nkeep_here_since = '2026-11-25T18:00:00.000Z'\n",
        "v = 2\nkeep_here = true\nkeep_here_since = 'last night'\n",
        "v = 2\nkeep_here = true\nkeep_here_since = 5\n",
        "v = 2\npaused_since = 'last night'\n",
        "v = 2\npaused_since = true\n",
        "v = 2\nphone = 5\n",
        "v = 2\n[phone]\ntelegram_user_id = 5\nzone = 'UTC'\n",
        "v = 2\n[phone]\ntelegram_user_id = 0\n",
        "v = 2\n[phone]\ntelegram_user_id = 5\npaired_at = 'yesterday'\n",
        "v = 2\n[phone]\ntelegram_user_id = 5\npaired_at = 2026-12-17T09:30:00Z\n",
        "v = 2\nzone = 'Mars/Olympus'\n",
        "v = 2\ndefault_mode = 'everything'\n",
        "v = 2\ndefault_mode = 1\n",
        "v = 2\ndefault_thinking = 'hard'\n",
        "v = 2\ndefault_answers = 1\n",
        'telegram_user_id = 5\nzone = "UTC"\n',
        'v = 1\ntelegram_user_id = 0\nzone = "UTC"\n',
        f'v = 1\ntelegram_user_id = {2**52 + 1}\nzone = "UTC"\n',
        'v = 1\ntelegram_user_id = "5"\nzone = "UTC"\n',
        'v = 1\ntelegram_user_id = true\nzone = "UTC"\n',
        'v = 1\ntelegram_user_id = 5\nzone = "localtime"\n',
        'v = 1\ntelegram_user_id = 5\nzone = "Mars/Olympus"\n',
        "v = 1\ntelegram_user_id = 5\n",
        "not toml [",
    ],
)
def test_an_owner_file_that_breaks_a_rule_is_refused(tmp_path: Path, text: str) -> None:
    (tmp_path / OWNER_FILE).write_text(text)
    found = read_owner(tmp_path)
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_a_zone_name_is_checked_by_the_zone_database() -> None:
    assert not isinstance(zone_of("Pacific/Chatham"), Failure)
    assert isinstance(zone_of("pacific/chatham"), Failure)


def test_a_name_whose_file_opens_but_is_spelled_otherwise_is_refused(
    tmp_path: Path,
) -> None:
    # A zone database where pacific/Chatham opens the file of
    # Pacific/Chatham. A disk that ignores case does so of itself; on one
    # that keeps case apart, a link to the folder does it.
    found = (Path(p, "Pacific", "Chatham") for p in zoneinfo.TZPATH)
    real = next(path for path in found if path.is_file())
    (tmp_path / "Pacific").mkdir()
    shutil.copyfile(real, tmp_path / "Pacific" / "Chatham")
    if not (tmp_path / "pacific").exists():
        (tmp_path / "pacific").symlink_to("Pacific")
    before = zoneinfo.TZPATH
    zoneinfo.reset_tzpath([str(tmp_path)])
    try:
        assert not isinstance(zone_of("Pacific/Chatham"), Failure)
        assert isinstance(zone_of("pacific/Chatham"), Failure)
    finally:
        zoneinfo.reset_tzpath(before)


# The command line.


def settings_in(tmp_path: Path) -> Path:
    settings = Path(__file__).parents[1] / "lamplighter.toml"
    path = tmp_path / "lamplighter.toml"
    path.write_text(
        settings.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    return path


def test_the_command_line_runs_the_pairing_on_the_store_of_the_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_in(tmp_path)
    argv = ["--config", str(settings), "telegram", "pair", "--zone", ZONE]
    assert main(argv, secrets=FakeSecrets({})) == 1
    assert "-a telegram -w" in capsys.readouterr().err
    assert (tmp_path / "store" / "lock").exists()


def test_the_command_line_needs_a_zone(tmp_path: Path) -> None:
    settings = settings_in(tmp_path)
    with pytest.raises(SystemExit):
        main(["--config", str(settings), "telegram", "pair"], secrets=FakeSecrets({}))
