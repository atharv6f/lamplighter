"""The spans against a real Phoenix 22.1.0, started by the repo's script for each test.

These carry the `phoenix` marker, which the default run leaves out:

    uv run pytest -m phoenix

The first run installs Phoenix into scripts/phoenix/.venv, about 700 MB.
Each test starts a Phoenix of its own on a temp folder and two free ports,
so the owner's own Phoenix and its folder are never touched.
"""

import asyncio
import random
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryTraceCursor
from lamplighter.adapters.phoenix import PhoenixSink
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.app.main import main
from lamplighter.core import TraceProjector
from lamplighter.ports import Event, Failure, Span, TextPart
from tests.kill_kit import ended, killed_once, new_world, points, run_process
from tests.kill_scenarios import ALL
from tests.one_phoenix_client import OnePhoenixClient
from tests.phoenix_process import (
    VERSION,
    Phoenix,
    free_port,
    launch,
    listed_projects,
    running_phoenix,
)
from tests.phoenix_stand_in import stand_in
from tests.projector_kit import ListedLog
from tests.span_checks import log_spans
from tests.span_count import promised_spans
from tests.span_kit import MadeUpLog
from tests.test_trace_commands import runs_log, saved, settings
from tests.trace_place_kit import PLACE, ListedFolders, shown_name
from tests.two_chats import A, B, TwoChats

pytestmark = pytest.mark.phoenix

ROOT = Path(__file__).parents[1]
# Phoenix's own word for each kind of span.
PHOENIX_KIND = {
    "run": "AGENT",
    "step": "CHAIN",
    "model": "LLM",
    "tool": "TOOL",
    "check": "EVALUATOR",
    "screen": "GUARDRAIL",
}
KILLS = 10


def drained(
    url: str,
    events: Sequence[Event],
    cursor: InMemoryTraceCursor,
    on_answer: Callable[[httpx.Response], Awaitable[None]] | None = None,
) -> list[object]:
    """Pass over `events` into the Phoenix at `url` until a pass is idle or fails.

    `on_answer`, if given, is called with each answer Phoenix sends.
    """
    hooks = {"response": [on_answer]} if on_answer else {}

    async def passes() -> list[object]:
        async with httpx.AsyncClient(trust_env=False, event_hooks=hooks) as http:
            sink = PhoenixSink(url, "lamplighter", http, SystemClock())
            projector = TraceProjector(
                ListedLog(events),
                InMemoryBlobStore(1_000_000),
                ListedFolders(),
                sink,
                cursor,
            )
            done: list[object] = []
            while True:
                done.append(await projector.run_pass())
                last = done[-1]
                if isinstance(last, Failure) or getattr(last, "events", 0) == 0:
                    return done

    return asyncio.run(passes())


def ms(text: str) -> int:
    moment = datetime.fromisoformat(text)
    return int(moment.timestamp() * 1000 + 0.5)


def test_the_script_starts_the_pinned_version(tmp_path: Path) -> None:
    with running_phoenix(tmp_path / "phoenix") as phoenix:
        version = phoenix.get("/arize_phoenix_version").decode()

    assert version == VERSION


def test_a_kill_log_reads_back_from_phoenix_as_it_was_sent(tmp_path: Path) -> None:
    scenario = next(s for s in ALL if s.name.startswith("three steps with two tools"))
    world = new_world(scenario)
    calls = run_process(world, scenario).calls
    events = ended(killed_once(scenario, points(calls)[40])).events
    truth = {made.span.span_id: made.span for made in log_spans(events)}

    with running_phoenix(tmp_path / "phoenix") as phoenix:
        assert drained(phoenix.url, events, InMemoryTraceCursor())[-1] is not None
        rows = phoenix.spans("lamplighter")

    assert len(truth) == promised_spans(events) >= 10
    assert {row["context"]["span_id"] for row in rows} == truth.keys()
    for row in rows:
        sent: Span = truth[row["context"]["span_id"]]
        attributes = row["attributes"]
        assert row["context"]["trace_id"] == sent.trace_id
        assert row["parent_id"] == sent.parent_id
        assert row["name"] == sent.name
        assert ms(row["start_time"]) == sent.start_ms
        assert ms(row["end_time"]) == sent.start_ms + sent.duration_ms
        assert row["span_kind"] == PHOENIX_KIND[sent.kind]
        assert attributes["lamp.config_id"] == sent.attributes["lamp.config_id"]
        assert attributes["lamp.run_id"] == sent.attributes["lamp.run_id"]
        session = sent.attributes["gen_ai.conversation.id"]
        assert attributes["gen_ai.conversation.id"] == session
        # Phoenix files a span under a session by the name it holds of its chat.
        assert attributes["session.id"] == shown_name(
            "Note one and tick.", str(session), "lamplighter"
        )
        assert (row["status_code"] == "ERROR") == (sent.error is not None)
        assert (row["status_code"] == "OK") == sent.went_well


def test_phoenix_holds_the_words_of_each_span_where_it_shows_them(
    tmp_path: Path,
) -> None:
    log = MadeUpLog()
    run = log.run("sess-a", "run-1")
    run.start(text="What is on my list?")
    run.answered("Two made-up books.")
    run.ready("Two made-up books.")
    run.end()
    with running_phoenix(tmp_path / "phoenix") as phoenix:
        drained(phoenix.url, log.events, InMemoryTraceCursor())
        rows = phoenix.spans("lamplighter")

    [chat] = [row["attributes"] for row in rows if row["name"] == "chat message"]
    assert chat["input.value"] == "What is on my list?"
    assert chat["output.value"] == "Two made-up books."
    [model] = [row["attributes"] for row in rows if row["span_kind"] == "LLM"]
    assert model["output.value"] == "Two made-up books."


def test_the_charts_of_the_most_used_models_name_a_model_on_this_mac(
    tmp_path: Path,
) -> None:
    log = MadeUpLog()
    run = log.run("sess-a", "run-1")
    run.start()
    run.request(model="local", provider="openai_chat", label="Made-up 35B (4-bit)")
    run.reply(TextPart(text="Two made-up books."))
    run.end()
    asked = """query { projects { edges { node { ... on Project { name
      byCost: topModelsByCost(timeRange: {start: "2020-01-01T00:00:00Z"})
        { name costSummary { total { cost tokens } } }
      byTokens: topModelsByTokenCount(timeRange: {start: "2020-01-01T00:00:00Z"})
        { name costSummary { total { cost tokens } } }
    } } } } }"""
    with running_phoenix(tmp_path / "phoenix") as phoenix:
        drained(phoenix.url, log.events, InMemoryTraceCursor())
        rows = phoenix.spans("lamplighter")
        answer = httpx.post(
            f"{phoenix.url}/graphql", json={"query": asked}, trust_env=False
        ).json()

    projects = [edge["node"] for edge in answer["data"]["projects"]["edges"]]
    [ours] = [made for made in projects if made["name"] == "lamplighter"]
    for chart in (ours["byCost"], ours["byTokens"]):
        [bar] = chart
        assert bar["name"] == "Made-up 35B (4-bit)"
        assert bar["costSummary"]["total"]["cost"] == 0
        assert bar["costSummary"]["total"]["tokens"] > 0
    [model] = [row for row in rows if row["span_kind"] == "LLM"]
    assert model["name"] == "model Made-up 35B (4-bit)"
    assert model["attributes"]["llm.model_name"] == "Made-up 35B (4-bit)"


def one_run(run_id: str) -> list[Event]:
    log = MadeUpLog()
    run = log.run("sess-a", run_id)
    run.start()
    run.answered()
    run.end()
    return log.events


def test_an_export_after_a_reset_keeps_the_same_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    events = runs_log(60)
    saved(tmp_path, events)
    with running_phoenix(tmp_path / "phoenix") as phoenix:
        path = settings(tmp_path, phoenix.url)
        assert main(["--config", path, "traces", "export"]) == 0
        first = len(phoenix.names())
        assert main(["--config", path, "traces", "reset"]) == 0
        assert main(["--config", path, "traces", "export"]) == 0
        second = len(phoenix.names())

    assert first == second == promised_spans(events)
    sent = [line for line in capsys.readouterr().out.splitlines() if "Sent" in line]
    assert len(sent) == 2 and sent[0] == sent[1]


def test_a_phoenix_that_is_not_running_leaves_the_cursor_and_then_gets_all(
    tmp_path: Path,
) -> None:
    events = runs_log(20)
    port, cursor = free_port(), InMemoryTraceCursor()
    url = f"http://127.0.0.1:{port}"

    before = drained(url, events, cursor)
    assert len(before) == 1 and isinstance(before[0], Failure)
    assert before[0].kind == "unavailable"
    assert asyncio.run(cursor.read()) == asyncio.run(InMemoryTraceCursor().read())

    phoenix = launch(tmp_path / "phoenix", port, free_port())
    try:
        drained(url, events, cursor)
        held = set(phoenix.names())
    finally:
        phoenix.stop()
    assert held == {made.span.span_id for made in log_spans(events)}


def killed_at_answer(
    phoenix: Phoenix, answers: int
) -> Callable[[httpx.Response], Awaitable[None]]:
    """Kill `phoenix` as its answer number `answers` arrives, before it is read."""
    seen = 0

    async def on_answer(response: httpx.Response) -> None:
        nonlocal seen
        seen += 1
        if seen == answers:
            phoenix.stop()

    return on_answer


def test_phoenix_killed_at_ten_moments_of_an_export_loses_no_span(
    tmp_path: Path,
) -> None:
    # Long enough that the first rounds never reach the end of the log.
    events = runs_log(500)
    folder, port, grpc = tmp_path / "phoenix", free_port(), free_port()
    url, cursor, chance = (
        f"http://127.0.0.1:{port}",
        InMemoryTraceCursor(),
        random.Random(7),
    )
    at_an_answer: list[list[object]] = []
    on_a_timer: list[object] = []
    # Half the kills land as one of Phoenix's first answers of the round
    # arrives: after a 200 to a batch, or between two questions about it.
    for _ in range(KILLS // 2):
        phoenix = launch(folder, port, grpc)
        try:
            killer = killed_at_answer(phoenix, chance.randint(1, 3))
            at_an_answer.append(drained(url, events, cursor, killer))
        finally:
            phoenix.stop()
    # The other half land at a moment of the clock, which may be while
    # Phoenix stores a batch, or after the export has ended.
    for _ in range(KILLS - KILLS // 2):
        phoenix = launch(folder, port, grpc)
        killer = threading.Timer(chance.uniform(0.3, 3.0), phoenix.stop)
        killer.start()
        try:
            on_a_timer += [
                d for d in drained(url, events, cursor) if isinstance(d, Failure)
            ]
        finally:
            killer.join()
            phoenix.stop()
    phoenix = launch(folder, port, grpc)
    try:
        last = drained(url, events, cursor)
        held = set(phoenix.names())
    finally:
        phoenix.stop()

    assert all(isinstance(each[-1], Failure) for each in at_an_answer), [
        each[-1] for each in at_an_answer
    ]
    assert not isinstance(last[-1], Failure), last[-1]
    assert len(held) == promised_spans(events)
    assert held == {made.span.span_id for made in log_spans(events)}


def test_a_chat_is_one_session_that_moves_whole_and_comes_back_whole(
    tmp_path: Path,
) -> None:
    def shown() -> dict[tuple[str, str], int]:
        """Give how many traces each session has, by its project and its name."""
        return Counter(phoenix.filed().values())

    with running_phoenix(tmp_path / "phoenix") as phoenix:
        world = TwoChats(OnePhoenixClient(phoenix.url))
        world.turn(A, "run-2")
        world.helper(A, "run-1")
        world.send()
        first = shown()

        world.name(A, name="Lisbon, \"spring\" & 'sun' 🌞")
        world.name(A, folder="f-1")
        world.send()
        moved = shown()

        world.folders.names["f-1"] = "Trips / 2027"
        world.name(A, folder="f-1")
        world.send()
        renamed, projects = shown(), listed_projects(phoenix.url)

        world.delete(A)
        world.send()
        deleted, left = shown(), listed_projects(phoenix.url)
        world.bring_back(A)
        world.send()
        back = shown()
        held = set(phoenix.names())

    title = shown_name("Lisbon, \"spring\" & 'sun' 🌞", A)
    began = shown_name("Hello.", A)
    other = {("Chats", shown_name("Hello.", B)): 1}
    assert first == {("Chats", began): 3, **other}
    assert moved == {("Travel", title): 3, **other}
    assert renamed == back == {("Trips / 2027", title): 3, **other}
    assert deleted == other
    # A folder's old name, or a folder with nothing left, is no project.
    assert "Travel" not in projects
    assert sorted(left) == ["Chats", "default"]
    assert held == {made.span.span_id for made in log_spans(world.log.events)}


def outside_address() -> str | None:
    """Give this machine's address on its network, or None when it has none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # A datagram socket sends nothing when it connects.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        address = str(probe.getsockname()[0])
    return None if address.startswith("127.") else address


def test_phoenix_has_no_assistant_and_no_shell_to_run(tmp_path: Path) -> None:
    folder = tmp_path / "phoenix"
    with running_phoenix(folder) as phoenix:

        async def ask_the_assistant() -> int:
            async with httpx.AsyncClient(trust_env=False) as http:
                url = f"{phoenix.url}/v1/agent_sessions/made-up/chat"
                return (await http.post(url, json={})).status_code

        status = asyncio.run(ask_the_assistant())
    banner = (tmp_path / "phoenix.log").read_text(errors="replace").splitlines()

    # With no assistant route, only the page route has this path, and it
    # takes no POST. With the assistant on, the route answers 422 to `{}`.
    assert status == 405
    for setting in ("Agent assistant", "Server-side bash"):
        [line] = [line for line in banner if line.strip().startswith(setting)]
        assert line.rstrip().endswith("Disabled"), line


def test_phoenix_answers_no_other_name_and_its_page_loads_nothing_from_outside(
    tmp_path: Path,
) -> None:
    with running_phoenix(tmp_path / "phoenix") as phoenix:
        page = httpx.get(phoenix.url, trust_env=False)
        question = {"query": "{ projects { edges { node { name } } } }"}
        asked = httpx.post(
            f"{phoenix.url}/graphql",
            json=question,
            headers={"Host": f"site.example:{phoenix.port}"},
            trust_env=False,
        )

    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert asked.status_code == 403
    assert "projects" not in asked.text


def test_a_hostile_environment_changes_nothing_phoenix_does(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    with stand_in() as listener:
        env_file = tmp_path / "more.env"
        env_file.write_text(
            f"PHOENIX_SQL_DATABASE_URL=sqlite:///{other}/second.db\n"
            "PHOENIX_SERVER_INSTRUMENTATION_OTLP_TRACE_COLLECTOR_HTTP_ENDPOINT="
            f"{listener.url}/v1/traces\n"
        )
        hostile = {
            "PATH": f"{Path(sys.executable).parent}:/usr/local/bin:/usr/bin:/bin",
            "HOME": str(Path.home()),
            "UV_ENV_FILE": str(env_file),
            "PHOENIX_SQL_DATABASE_URL": f"sqlite:///{other}/first.db",
            "PHOENIX_SERVER_INSTRUMENTATION_OTLP_TRACE_COLLECTOR_HTTP_ENDPOINT": (
                f"{listener.url}/v1/traces"
            ),
            "OTEL_EXPORTER_OTLP_ENDPOINT": listener.url,
            "PHOENIX_HOST": "0.0.0.0",
            "ANTHROPIC_API_KEY": "made-up-key-0000",
        }
        hostile = _with_uv(hostile)
        with running_phoenix(tmp_path / "phoenix", env=hostile) as phoenix:
            spans = [made.span for made in log_spans(one_run("run-1"))][:5]
            asyncio.run(_send(phoenix.url, spans))
            # Phoenix sends traces of its own work a few seconds after it.
            time.sleep(6)
            outside = outside_address()
            ports = (phoenix.port, phoenix.grpc_port)
            reachable = [p for p in ports if outside and _answers(outside, p)]
            reached = len(listener.asked)

    assert outside is not None, "no address off loopback to try"
    assert reachable == []
    assert any((tmp_path / "phoenix").glob("*.db"))
    assert list(other.iterdir()) == []
    assert reached == 0


def _with_uv(env: dict[str, str]) -> dict[str, str]:
    """Put the folder of the `uv` that runs these tests on PATH."""
    found = shutil.which("uv")
    assert found is not None
    return env | {"PATH": f"{Path(found).parent}:{env['PATH']}"}


async def _send(url: str, spans: Sequence[Span]) -> None:
    async with httpx.AsyncClient(trust_env=False) as http:
        sink = PhoenixSink(url, "lamplighter", http, SystemClock())
        assert await sink.export(spans, PLACE) is None


def _answers(address: str, port: int) -> bool:
    try:
        with socket.create_connection((address, port), timeout=2):
            return True
    except OSError:
        return False


def test_the_count_command_compares_the_log_with_what_phoenix_lists(
    tmp_path: Path,
) -> None:
    events = runs_log(30)
    saved(tmp_path, events)
    with running_phoenix(tmp_path / "phoenix") as phoenix:
        path = settings(tmp_path, phoenix.url)
        before = _count(path)
        assert main(["--config", path, "traces", "export"]) == 0
        after = _count(path)

    promised = promised_spans(events)
    assert before == (
        f"The log promises {promised} spans. Phoenix lists 0 in all its projects.\n"
    )
    assert after == (
        f"The log promises {promised} spans. Phoenix lists {promised} in all"
        " its projects.\n"
    )


def _count(path: str) -> str:
    return subprocess.run(
        [sys.executable, "-m", "tests.span_count", "--config", path],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
