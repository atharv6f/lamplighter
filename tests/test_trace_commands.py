"""The traces and report commands: what they send, print, refuse and leave alone."""

import asyncio
import dataclasses
import io
import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets, FileLedger
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryJobLedger,
    InMemoryMemoryStore,
    InMemoryTraceCursor,
    InMemoryTraceSink,
)
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app import main as main_module
from lamplighter.app import trace_viewer
from lamplighter.app.chat import OFF_THIS_MAC
from lamplighter.app.main import main
from lamplighter.app.owner import OWNER_FILE
from lamplighter.app.report import day_lines
from lamplighter.app.secret_change import OLD_GIT_TOKEN, SECRET_NAMES
from lamplighter.app.traces import (
    AT,
    NOT_SENT,
    RESET,
    SENT,
    export_spans,
    reset_cursor,
)
from lamplighter.core import SPAN_LAYOUT, TraceProjector
from lamplighter.ports import Event, Failure, NewEvent, canonical_json
from tests.fake_clock import FakeClock
from tests.ledger_kit import audited
from tests.phoenix_stand_in import stand_in
from tests.projector_kit import DOWN, ListedLog, TroubledSink
from tests.redaction_kit import MADE_UP_KEY, keychain_with_key
from tests.span_checks import log_spans
from tests.span_kit import MadeUpLog, tool_call
from tests.test_connector_commands import reviewed
from tests.test_connector_file import HTTP_FILE
from tests.test_day_report import made_up_day
from tests.trace_place_kit import ListedFolders

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
DELETE = "Stop every chat, delete the file and start again."
STALE = Failure(kind="unavailable", effect="none", message="Made up.", source="t")


def runs_log(count: int) -> list[Event]:
    """A log of `count` plain runs, each with its own run id."""
    log = MadeUpLog()
    for number in range(count):
        run = log.run(run_id=f"run-{number}")
        run.start()
        run.answered()
        run.end()
    return log.events


EVENTS = runs_log(60)
TRUTH = {made.span.span_id for made in log_spans(EVENTS)}


@dataclasses.dataclass
class Exported:
    code: int
    out: str
    errors: str


def export(
    log: ListedLog,
    sink: TroubledSink | InMemoryTraceSink,
    cursor: InMemoryTraceCursor,
    clock: FakeClock | None = None,
) -> Exported:
    out, errors = io.StringIO(), io.StringIO()
    code = asyncio.run(
        export_spans(
            TraceProjector(
                log, InMemoryBlobStore(1_000_000), ListedFolders(), sink, cursor
            ),
            clock or FakeClock(),
            out,
            errors,
        )
    )
    return Exported(code, out.getvalue(), errors.getvalue())


def test_an_export_sends_every_span_and_ends_with_the_last_line() -> None:
    sink, cursor = InMemoryTraceSink(), InMemoryTraceCursor()
    done = export(ListedLog(EVENTS), sink, cursor)

    assert (done.code, done.errors) == (0, "")
    assert done.out == SENT.format(n=len(TRUTH), pos=EVENTS[-1].pos) + "\n"
    assert {span.span_id for span in sink.held} == TRUTH


def test_an_export_says_where_it_is_once_5_seconds_have_passed() -> None:
    sink, clock = TroubledSink(), FakeClock()

    async def six_seconds_on(number: int) -> None:
        clock.seconds += 6

    sink.after = six_seconds_on
    done = export(ListedLog(EVENTS), sink, InMemoryTraceCursor(), clock)

    assert done.out.splitlines() == [
        AT.format(pos=200),
        AT.format(pos=EVENTS[-1].pos),
        SENT.format(n=len(TRUTH), pos=EVENTS[-1].pos),
    ]


def troubled(where: str) -> tuple[ListedLog, TroubledSink, InMemoryTraceCursor]:
    log, sink, cursor = ListedLog(EVENTS), TroubledSink(), InMemoryTraceCursor()
    if where == "sink":
        sink.fail_on = {2}
    elif where == "log":

        async def fail_the_log(number: int) -> None:
            log.fail_next_tail(STALE)

        sink.after = fail_the_log
    else:

        async def fail_the_cursor(number: int) -> None:
            if number == 1:
                cursor.fail_next(STALE)

        sink.after = fail_the_cursor
    return log, sink, cursor


@pytest.mark.parametrize("where", ["sink", "log", "cursor"])
def test_a_failure_ends_the_export_and_the_next_one_sends_the_rest(
    where: str,
) -> None:
    log, sink, cursor = troubled(where)
    failed = export(log, sink, cursor)
    sink.fail_on, sink.after = set(), None
    again = export(log, sink, cursor)

    message = DOWN.message if where == "sink" else STALE.message
    assert (failed.code, failed.out) == (1, "")
    assert failed.errors == NOT_SENT.format(message=message) + "\n"
    assert again.code == 0
    assert {span.span_id for span in sink.store.held} == TRUTH
    mark = asyncio.run(cursor.read())
    assert not isinstance(mark, Failure) and mark.pos == EVENTS[-1].pos


def test_a_second_export_sends_nothing() -> None:
    log, sink, cursor = ListedLog(EVENTS), InMemoryTraceSink(), InMemoryTraceCursor()
    export(log, sink, cursor)
    again = export(log, sink, cursor)

    assert again.out == SENT.format(n=0, pos=EVENTS[-1].pos) + "\n"
    assert set(sink.copies.values()) == {1}


def test_a_reset_then_an_export_sends_every_span_again() -> None:
    log, sink, cursor = ListedLog(EVENTS), InMemoryTraceSink(), InMemoryTraceCursor()
    export(log, sink, cursor)
    out = io.StringIO()
    assert asyncio.run(reset_cursor(cursor, out, io.StringIO())) == 0
    again = export(log, sink, cursor)

    assert out.getvalue() == RESET + "\n"
    assert again.out == SENT.format(n=len(TRUTH), pos=EVENTS[-1].pos) + "\n"
    assert sink.copies == dict.fromkeys(TRUTH, 2)


def test_a_reset_that_fails_prints_the_failure_and_gives_1() -> None:
    cursor, errors = InMemoryTraceCursor(), io.StringIO()
    cursor.fail_next(STALE)

    assert asyncio.run(reset_cursor(cursor, io.StringIO(), errors)) == 1
    assert errors.getvalue() == "Made up.\n"


def test_the_fixed_texts_are_the_ones_in_the_spec() -> None:
    assert AT == "At position {pos}."
    assert SENT == "Sent {n} spans. The cursor is at position {pos}."
    assert NOT_SENT == (
        "{message} Run the command again once this is cured. It goes on where"
        " this one stopped."
    )
    assert RESET == "The cursor is at 0. The next export sends every span again."


# The commands as the entry point runs them, on a real store.


def settings(tmp_path: Path, phoenix_url: str = "http://127.0.0.1:6006") -> str:
    path = tmp_path / "lamplighter.toml"
    text = SETTINGS.read_text()
    text = text.replace('dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"')
    text = text.replace('"http://127.0.0.1:6006"', f'"{phoenix_url}"')
    # The report reads your connectors folder, so a real one is never read.
    own = 'own_dir = "~/.config/lamplighter"'
    assert own in text
    text = text.replace(own, f'own_dir = "{tmp_path / "own"}"')
    path.write_text(text)
    return str(path)


def saved(tmp_path: Path, events: list[Event]) -> None:
    """Save the made-up events in a real store, in the same order."""
    folder = tmp_path / "store"
    folder.mkdir(mode=0o700, exist_ok=True)
    connection = open_database(folder / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    log = SqliteEventLog(connection, {}, 100_000)

    async def save() -> None:
        for event in events:
            new = NewEvent(
                type=event.type,
                v=event.v,
                payload=event.payload,
                at=event.at,
                run_id=event.run_id,
                step=event.step,
                duration_ms=event.duration_ms,
                cause=event.cause,
                event_id=event.event_id if event.type == "user_message" else None,
            )
            assert await log.append(event.session_id, [new], event.seq - 1) == event.seq

    try:
        asyncio.run(save())
    finally:
        connection.close()


@pytest.mark.parametrize("action", ["export", "reset"])
def test_both_traces_commands_refuse_a_trace_store_off_this_mac(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], action: str
) -> None:
    marker = "made-up-marker-in-the-setting"
    path = settings(tmp_path, f"http://localhost:6006/{marker}")
    saved(tmp_path, EVENTS[:3])

    assert main(["--config", path, "traces", action]) == 1
    err = capsys.readouterr().err
    assert err == OFF_THIS_MAC + "\n"
    assert marker not in err
    assert not (tmp_path / "store" / "trace_cursor.json").exists()


def test_a_reset_with_no_store_folder_says_so_and_makes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", settings(tmp_path), "traces", "reset"]) == 0
    assert capsys.readouterr().out == RESET + "\n"
    assert not (tmp_path / "store").exists()


@pytest.mark.parametrize("action", ["export", "reset"])
def test_a_cursor_file_this_program_did_not_write_is_left_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], action: str
) -> None:
    saved(tmp_path, EVENTS[:3])
    cursor_file = tmp_path / "store" / "trace_cursor.json"
    cursor_file.write_bytes(b'{"made": "up"}')

    assert main(["--config", settings(tmp_path), "traces", action]) == 1
    assert DELETE in capsys.readouterr().err
    assert cursor_file.read_bytes() == b'{"made": "up"}'


def test_an_export_from_the_entry_point_reaches_the_trace_store(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, EVENTS)
    with stand_in() as server:
        path = settings(tmp_path, server.url)
        code = main(["--config", path, "traces", "export"], keychain_with_key())
        held = set(server.names())

    assert code == 0
    assert capsys.readouterr().out == (
        SENT.format(n=len(TRUTH), pos=EVENTS[-1].pos) + "\n"
    )
    assert held == TRUTH
    written = (tmp_path / "store" / "trace_cursor.json").read_text()
    target = canonical_json([server.url, "lamplighter", SPAN_LAYOUT])
    assert written == canonical_json(
        {"cursors": {target: {"pos": EVENTS[-1].pos, "resets": 0}}, "v": 1}
    )


@pytest.mark.parametrize("name", [*SECRET_NAMES, OLD_GIT_TOKEN])
def test_an_export_scrubs_every_secret_the_store_was_saved_with(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    log = MadeUpLog()
    run = log.run()
    run.start(f"The key is {MADE_UP_KEY}.")
    run.answered()
    run.end()
    saved(tmp_path, log.events)
    with stand_in() as server:
        path = settings(tmp_path, server.url)
        code = main(
            ["--config", path, "traces", "export"], FakeSecrets({name: MADE_UP_KEY})
        )
        sent = b"".join(server.bodies)

    assert code == 0, capsys.readouterr().err
    assert f"The key is <secret {name}>.".encode() in sent
    assert MADE_UP_KEY.encode() not in sent


def test_no_part_of_a_secret_is_in_the_name_a_chat_has_there(tmp_path: Path) -> None:
    log = MadeUpLog()
    run = log.run()
    # The title is cut at 80 characters, which is inside the key.
    run.start(f"{'Made up. ' * 8}{MADE_UP_KEY}")
    run.answered()
    run.end()
    saved(tmp_path, log.events)
    with stand_in() as server:
        path = settings(tmp_path, server.url)
        secrets = FakeSecrets({SECRET_NAMES[0]: MADE_UP_KEY})
        assert main(["--config", path, "traces", "export"], secrets) == 0
        [(_, name)] = set(server.filed().values())

    assert MADE_UP_KEY[:6] not in name


def test_an_export_with_no_store_gives_the_store_commands_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", settings(tmp_path), "traces", "export"]) == 1
    state = tmp_path / "store" / "state.db"
    assert capsys.readouterr().err == f"There is no store at {state}.\n"


@pytest.fixture
def bench(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Give a home of its own, outside the settings file's folder, and its bench."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    return home / "lamplighter-bench"


def test_the_report_prints_the_day_from_the_store(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    path = settings(tmp_path)

    assert main(["--config", path, "report", "--day", "2026-11-26"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:3] == [
        "Day 2026-11-26, 00:00 to 24:00 UTC",
        "Runs ended: 3 (1 done, 1 failed, 1 limit)",
        "Steps: 5",
    ]
    assert len(lines) == 34
    assert "Questions and refusals: none" in lines
    # No memory was proposed that day, and the store holds nothing.
    assert lines[-8] == "Memory: none"
    # The loop has done nothing yet.
    assert lines[-7:] == [
        "Loop:",
        "  In use: no config yet.",
        "  Moves today: none.",
        "  Candidate: none.",
        "  Held-out uses: 0 in all, 0 this month of 4, 0 since the last refresh of 10.",
        "  Loop spend this month: $0.00 of $40.",
        "  Failure cases not tagged: 0. Unmeasured skills in use: none.",
    ]
    # No label was ever kept, so the audit is due.
    start = lines.index("Checks:")
    assert lines[start + 1] == "  The weekly audit is due: lamplighter audit"
    assert bench.is_dir()


def test_the_report_ends_with_each_connector_server_that_needs_you(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    folder = tmp_path / "own" / "connectors"
    folder.mkdir(parents=True)
    (folder / "notes.toml").write_text(HTTP_FILE)
    argv = ["--config", settings(tmp_path), "report", "--day", "2026-11-26"]
    assert main(argv, secrets=FakeSecrets({})) == 0
    assert before_the_loop(capsys.readouterr().out)[-3:] == [
        "Memory: none",
        "Connectors:",
        "  notes is held back until you review it in the app, under Connections, or"
        " with lamplighter connectors review notes",
    ]
    assert bench.is_dir()


def test_the_report_reads_each_sign_in_through_the_secrets_it_is_given(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Reviewed and signed in, in the folder and store the settings name.
    commands = reviewed(tmp_path)
    saved(tmp_path, made_up_day().events)
    argv = ["--config", settings(tmp_path), "report", "--day", "2026-11-26"]
    assert main(argv, secrets=commands.secrets) == 0
    assert before_the_loop(capsys.readouterr().out)[-1] == "Connectors: none"
    # The same store with no sign-in in the secrets given.
    assert main(argv, secrets=FakeSecrets({})) == 0
    assert before_the_loop(capsys.readouterr().out)[-2:] == [
        "Connectors:",
        "  notes needs a sign-in: lamplighter connectors sign-in notes",
    ]
    assert bench.is_dir()


def test_a_folder_with_no_file_named_as_a_server_sets_none_up(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    folder = tmp_path / "own" / "connectors"
    folder.mkdir(parents=True)
    (folder / "Bad Name.toml").write_text(HTTP_FILE)
    argv = ["--config", settings(tmp_path), "report", "--day", "2026-11-26"]
    assert main(argv, secrets=FakeSecrets({})) == 0
    assert before_the_loop(capsys.readouterr().out)[-1] == "Memory: none"
    assert bench.is_dir()


def before_the_loop(out: str) -> list[str]:
    """Give the report's lines before the loop's section, which always ends it."""
    lines = out.splitlines()
    return lines[: lines.index("Loop:")]


def connector_report(
    events: list[Event], states: list[str] | None
) -> list[str] | Failure:
    return asyncio.run(
        day_lines(
            ListedLog(events),
            InMemoryMemoryStore(),
            InMemoryJobLedger(),
            "2026-11-26",
            None,
            states,
        )
    )


def one_connector_call() -> list[Event]:
    log = MadeUpLog()
    run = log.run()
    run.start()
    call = tool_call("c1", "notes__list_notes")
    run.request()
    reply = run.reply(call, reason="tool_calls")
    run.result(call, cause=reply.event_id)
    run.end()
    return log.events


def test_the_connectors_section_is_left_out_with_no_server_and_no_call() -> None:
    lines = connector_report(made_up_day().events, None)
    assert not isinstance(lines, Failure)
    assert lines[-1] == "Memory: none"
    assert not any(line.startswith("Connectors") for line in lines)


def test_a_server_that_needs_nothing_says_none() -> None:
    lines = connector_report(made_up_day().events, [])
    assert not isinstance(lines, Failure)
    assert lines[-1] == "Connectors: none"


def test_the_day_s_calls_are_shown_with_no_server_set_up_now() -> None:
    lines = connector_report(one_connector_call(), None)
    assert not isinstance(lines, Failure)
    assert lines[-2:] == ["Connectors:", "  notes calls: done 1"]


def test_the_servers_that_need_you_come_before_the_day_s_calls() -> None:
    lines = connector_report(one_connector_call(), ["notes needs a sign-in: made up"])
    assert not isinstance(lines, Failure)
    assert lines[-3:] == [
        "Connectors:",
        "  notes needs a sign-in: made up",
        "  notes calls: done 1",
    ]


def test_the_report_says_no_more_once_a_label_of_the_week_is_kept(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    bench.mkdir(mode=0o700)
    label = audited(at="2026-11-20T09:00:00.000Z")
    assert asyncio.run(FileLedger(bench / "ledger.jsonl").append(label)) is None
    path = settings(tmp_path)
    assert main(["--config", path, "report", "--day", "2026-11-26"]) == 0
    assert "Checks: none" in capsys.readouterr().out.splitlines()
    # A week after that day's end, it is due again.
    assert main(["--config", path, "report", "--day", "2026-11-27"]) == 0
    assert "  The weekly audit is due: lamplighter audit" in (
        capsys.readouterr().out.splitlines()
    )


def test_a_bench_folder_that_cannot_be_made_is_said_in_the_report(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    bench.write_text("Made-up file where the bench's folder goes.\n")
    assert main(["--config", settings(tmp_path), "report", "--day", "2026-11-26"]) == 0
    assert f"  The weekly audit could not be checked: {bench} could not be made:" in (
        capsys.readouterr().out
    )


@pytest.mark.usefixtures("bench")
def test_bench_settings_that_cannot_be_read_are_said_in_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    (tmp_path / "bench").mkdir()
    (tmp_path / "bench" / "bench.toml").write_text('dir = "~/made-up"\n')
    monkeypatch.setattr("lamplighter.app.main.BENCH", tmp_path / "bench")
    assert main(["--config", settings(tmp_path), "report", "--day", "2026-11-26"]) == 0
    (said,) = [line for line in capsys.readouterr().out.splitlines() if "audit" in line]
    assert said.startswith(
        f"  The weekly audit could not be checked: {tmp_path / 'bench' / 'bench.toml'}"
    )


def test_a_bench_ledger_that_cannot_be_read_is_said_in_the_report(
    tmp_path: Path, bench: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved(tmp_path, made_up_day().events)
    bench.mkdir(mode=0o700)
    (bench / "ledger.jsonl").write_text("Made-up words, not a row.\n")
    path = settings(tmp_path)
    assert main(["--config", path, "report", "--day", "2026-11-26"]) == 0
    lines = capsys.readouterr().out.splitlines()
    (said,) = [line for line in lines if "audit" in line]
    assert said.startswith("  The weekly audit could not be checked: ")
    # The loop reads the same ledger, and says so too.
    assert lines[-2] == "Loop:"
    assert lines[-1].startswith("  It could not be read: ")
    assert len(lines) == 29


@pytest.mark.parametrize(
    "day", ["2026-13-01", "2026-02-30", "26-11-2026", "20261126", "2026-11-26 ", ""]
)
def test_a_day_that_is_not_a_date_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], day: str
) -> None:
    with pytest.raises(SystemExit) as ended:
        main(["--config", settings(tmp_path), "report", "--day", day])
    assert ended.value.code == 2
    assert "not a day as YYYY-MM-DD" in capsys.readouterr().err


@pytest.mark.usefixtures("bench")
def test_a_report_with_no_store_gives_the_store_commands_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", settings(tmp_path), "report"]) == 1
    state = tmp_path / "store" / "state.db"
    assert capsys.readouterr().err == f"There is no store at {state}.\n"


def test_the_report_reads_the_whole_log_however_long() -> None:
    events = runs_log(300)
    log = ListedLog(events)
    lines = asyncio.run(
        day_lines(
            log, InMemoryMemoryStore(), InMemoryJobLedger(), "2026-11-26", None, None
        )
    )

    assert len(events) > 1_000
    assert not isinstance(lines, Failure)
    assert "Steps: 300" in lines
    assert "Runs ended: 300 (300 done)" in lines


@pytest.fixture
def local_date_not_utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Put the machine in a zone whose date is not the date in UTC right now."""
    # At any hour of the UTC day one of these two zones is on another date.
    far = "Etc/GMT-14" if datetime.now(UTC).hour >= 10 else "Etc/GMT+12"
    monkeypatch.setenv("TZ", far)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.usefixtures("local_date_not_utc", "bench")
def test_a_report_with_no_day_is_of_the_day_now_in_utc(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert datetime.now().date() != datetime.now(UTC).date()
    saved(tmp_path, EVENTS[:3])
    before = datetime.now(UTC).date().isoformat()
    assert main(["--config", settings(tmp_path), "report"]) == 0
    after = datetime.now(UTC).date().isoformat()

    first = capsys.readouterr().out.splitlines()[0]
    assert first in {f"Day {day}, 00:00 to 24:00 UTC" for day in (before, after)}


def owner_file(tmp_path: Path, text: str) -> None:
    folder = tmp_path / "store"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / OWNER_FILE).write_text(text)


def test_an_export_goes_to_your_trace_port(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Nothing listens on port 1: only your port reaches the trace store.
    saved(tmp_path, EVENTS)
    with stand_in() as server:
        port = int(server.url.rpartition(":")[2])
        owner_file(tmp_path, f"v = 2\ntrace_port = {port}\n")
        path = settings(tmp_path, "http://127.0.0.1:1")
        code = main(["--config", path, "traces", "export"])
        held = set(server.names())

    assert code == 0, capsys.readouterr().err
    assert held == TRUTH
    # The cursor is the settings file's store's: your port moves it, and
    # the spans it holds are not sent again.
    written = json.loads((tmp_path / "store" / "trace_cursor.json").read_text())
    target = canonical_json(["http://127.0.0.1:1", "lamplighter", SPAN_LAYOUT])
    assert list(written["cursors"]) == [target]


class Started(Exception):
    """The program the viewer command started in its place."""


@pytest.mark.parametrize(
    ("owner", "port"),
    [(None, "6006"), ("v = 2\ntrace_port = 7007\n", "7007")],
)
def test_the_viewer_starts_on_the_port_in_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: str | None, port: str
) -> None:
    def started(program: str, line: list[str]) -> None:
        raise Started(program, line)

    monkeypatch.setattr(trace_viewer.os, "execv", started)
    if owner is not None:
        owner_file(tmp_path, owner)
    with pytest.raises(Started) as found:
        main(["--config", settings(tmp_path), "traces", "viewer"])
    script = str(main_module.CODE.files / "scripts" / "phoenix" / "start.sh")
    assert found.value.args == ("/bin/sh", ["/bin/sh", script, "", port])


def test_with_the_store_off_this_mac_the_viewer_starts_on_its_own_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def started(program: str, line: list[str]) -> None:
        raise Started(program, line)

    monkeypatch.setattr(trace_viewer.os, "execv", started)
    owner_file(tmp_path, "v = 2\ntrace_port = 7007\n")
    path = settings(tmp_path, "https://traces.example:7003")
    with pytest.raises(Started) as found:
        main(["--config", path, "traces", "viewer"])
    script = str(main_module.CODE.files / "scripts" / "phoenix" / "start.sh")
    assert found.value.args == ("/bin/sh", ["/bin/sh", script])
