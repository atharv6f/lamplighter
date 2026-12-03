"""A server held back is said on standard error, until a service takes the notices."""

import pytest

from lamplighter.app.held_back import HeldBackNotices


def test_a_server_held_back_is_said_where_it_is_sent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    notices = HeldBackNotices()
    notices.say("notes", "notes is held back")
    assert capsys.readouterr().err == "notes is held back.\n"
    heard: list[str] = []
    notices.send_to(heard.append)
    notices.say("notes", "notes is held back again")
    assert heard == ["notes is held back again."]
    assert capsys.readouterr().err == ""
