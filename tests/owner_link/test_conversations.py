"""Each recorded conversation is what the fake answers today, line for line."""

import json

import pytest

from tests.owner_link.record import SCRIPTS, conversation, path_of


@pytest.mark.parametrize("name", list(SCRIPTS))
def test_the_file_is_what_the_fake_answers_now(name: str) -> None:
    assert path_of(name).read_bytes() == conversation(name)


@pytest.mark.parametrize("name", list(SCRIPTS))
def test_each_line_is_one_json_rpc_message(name: str) -> None:
    for line in path_of(name).read_bytes().splitlines():
        message = json.loads(line)
        assert message["jsonrpc"] == "2.0"
        assert ("method" in message) != ("result" in message or "error" in message)
