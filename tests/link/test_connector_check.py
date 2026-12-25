"""The act `connector.check`: one call to the server, and what it found held."""

from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.link.connectors import connectors_mark
from lamplighter.app.link.handlers import MARKS
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import ConnectorCheckParams, ConnectorSignOutParams
from tests.link.act_kit import refused, run
from tests.link.test_connectors import ENDS, Bench, made_bench
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE

NO_ANSWER = Failure(kind="unavailable", effect="none", message="no answer", source="t")


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    found = made_bench(tmp_path)
    found.approve()
    return found


class Checks:
    """Checks as the app sends them, each with a request id of its own."""

    def __init__(self, bench: Bench) -> None:
        self.bench = bench
        self.requests = 0

    def check(self, server: str = "notes") -> dict[str, Any]:
        found = self.sent(server)
        assert isinstance(found, dict), found
        return cast(dict[str, Any], found)

    def sent(self, server: str) -> object:
        self.requests += 1
        params = ConnectorCheckParams(server=server, request_id=f"req-{self.requests}")
        return self.bench.link.act("connector.check", params)


def _state(found: dict[str, Any]) -> str:
    return found["connector"]["state"]


def test_a_server_that_lists_its_tools_is_ready_and_its_tools_are_kept(
    bench: Bench,
) -> None:
    found = Checks(bench).check()
    assert _state(found) == "ready"
    line = found["line"]
    assert (line["text"], line["source"]) == (
        "notes listed its tools. notes is signed in.",
        "harness",
    )
    assert "notes" in bench.parts.live
    # The sign-in was renewed if it ends within a day, before the call.
    assert ("ensure_fresh", "notes") in bench.broker.calls


def test_a_server_that_does_not_answer_stays_down_in_the_list_until_it_does(
    bench: Bench,
) -> None:
    checks = Checks(bench)
    bench.review.refusal = NO_ANSWER
    found = checks.check()
    assert _state(found) == "down"
    assert found["line"]["text"] == "notes could not be reached: no answer"
    assert [each.state for each in bench.listed()] == ["down"]
    bench.review.refusal = None
    assert _state(checks.check()) == "ready"
    assert [each.state for each in bench.listed()] == ["ready"]


def test_a_get_that_finds_the_server_down_is_held_too(bench: Bench) -> None:
    bench.review.refusal = NO_ANSWER
    bench.got()
    assert [each.state for each in bench.listed()] == ["down"]


def test_a_server_that_asks_for_a_sign_in_needs_one_in_the_list(
    bench: Bench,
) -> None:
    bench.review.server.token = "made-up-token-2"
    assert _state(Checks(bench).check()) == "sign_in_needed"
    assert [each.state for each in bench.listed()] == ["sign_in_needed"]


def test_a_sign_in_that_cannot_be_renewed_calls_no_server(bench: Bench) -> None:
    broker = bench.broker
    token = run(broker.token("notes"))
    assert not isinstance(token, Failure)
    run(broker.renew("notes", token))
    broker.calls.clear()
    found = Checks(bench).check()
    assert _state(found) == "sign_in_needed"
    assert found["line"]["text"].startswith("notes: notes needs you to sign in again")
    assert broker.calls == [("ensure_fresh", "notes")]


def test_a_sign_in_made_at_the_mac_shows_once_checked(bench: Bench) -> None:
    assert bench.listed()[0].sign_in_ends == "2026-12-26T07:35:12.345Z"
    later = ENDS.replace(year=2027)
    bench.broker.ends["notes"] = later
    # The end is held, so a list alone does not read the Keychain again.
    assert bench.listed()[0].sign_in_ends == "2026-12-26T07:35:12.345Z"
    found = Checks(bench).check()
    assert found["connector"]["sign_in_ends"] == "2027-12-26T07:35:12.345Z"
    # The check read the end, and holds it, so a list reads it no more.
    reads = bench.broker.reads
    assert bench.listed()[0].sign_in_ends == "2027-12-26T07:35:12.345Z"
    assert bench.broker.reads == reads


def test_an_end_that_could_not_be_read_is_read_again_by_the_list(
    bench: Bench,
) -> None:
    bench.broker.ends["notes"] = Failure(
        kind="unavailable", effect="none", message="locked", source="t"
    )
    assert _state(Checks(bench).check()) == "sign_in_needed"
    bench.broker.ends["notes"] = ENDS
    assert [each.state for each in bench.listed()] == ["ready"]


def test_a_tool_not_as_approved_is_named_in_the_line(bench: Bench) -> None:
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    found = Checks(bench).check()
    assert _state(found) == "held_back"
    assert [each.state for each in bench.listed()] == ["held_back"]
    assert found["line"]["text"] == (
        "notes listed its tools. notes is signed in. These are not as you"
        " approved them: notes__list_notes. A run cannot call them until you"
        " approve them again."
    )


def test_a_file_that_does_not_read_calls_no_server(bench: Bench) -> None:
    bench.review.write("not toml [")
    bench.broker.calls.clear()
    found = Checks(bench).check()
    assert _state(found) == "held_back"
    assert found["line"]["text"].startswith("connectors/notes.toml: the file:")
    assert bench.broker.calls == []


def test_a_file_held_back_shows_so_over_a_server_found_down(bench: Bench) -> None:
    bench.review.refusal = NO_ANSWER
    Checks(bench).check()
    bench.review.write(HTTP_FILE + "\n# A line added.\n")
    assert [each.state for each in bench.listed()] == ["held_back"]


def test_a_check_of_no_such_server_is_refused(bench: Bench) -> None:
    refused(Checks(bench).sent("mail"), "no_such")


def test_a_repeat_of_a_check_gives_its_first_answer(bench: Bench) -> None:
    params = ConnectorCheckParams(server="notes", request_id="same")
    first = bench.link.act("connector.check", params)
    bench.review.refusal = NO_ANSWER
    again = bench.link.act("connector.check", params)
    assert again == first


def test_the_connectors_mark_moves_when_a_check_finds_the_server_down(
    bench: Bench,
) -> None:
    async def mark() -> object:
        return await MARKS["connectors"](bench.link.context)

    before = run(mark())
    assert before == connectors_mark(bench.listed())
    bench.review.refusal = NO_ANSWER
    Checks(bench).check()
    after = run(mark())
    assert after != before
    assert after == connectors_mark(bench.listed())


def test_no_sign_in_saved_is_held_as_known(bench: Bench) -> None:
    del bench.broker.ends["notes"]
    assert _state(Checks(bench).check()) == "sign_in_needed"
    reads = bench.broker.reads
    assert [each.state for each in bench.listed()] == ["sign_in_needed"]
    assert bench.broker.reads == reads


def test_a_server_found_down_and_then_signed_out_needs_a_sign_in(
    bench: Bench,
) -> None:
    bench.review.refusal = NO_ANSWER
    Checks(bench).check()
    out = ConnectorSignOutParams(server="notes", request_id="out")
    bench.link.act("connector.sign_out", out)
    assert [each.state for each in bench.listed()] == ["sign_in_needed"]


def test_a_check_that_finds_a_sign_in_has_the_waiting_runs_look_for_it(
    bench: Bench,
) -> None:
    Checks(bench).check()
    assert bench.looks == ["looked"]


def test_a_check_that_finds_none_leaves_the_waiting_runs_alone(bench: Bench) -> None:
    del bench.broker.ends["notes"]
    Checks(bench).check()
    assert bench.looks == []
