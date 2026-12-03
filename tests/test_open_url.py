"""A sign-in's address reaches the browser as one argument, with no shell."""

from typing import Any

import pytest

from lamplighter.app import open_url
from lamplighter.app.open_url import open_in_browser


def test_the_address_is_one_argument_of_open(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[tuple[list[str], dict[str, Any]]] = []

    def run(argv: list[str], **options: Any) -> None:
        started.append((argv, options))

    monkeypatch.setattr(open_url.subprocess, "run", run)
    url = "https://auth.example.invalid/authorize?a=1&b=two words;$(x)"
    open_in_browser(url)
    [(argv, options)] = started
    assert argv == ["/usr/bin/open", url]
    # No shell reads the address, and the browser never reads this terminal.
    assert "shell" not in options
    assert options["stdin"] == open_url.subprocess.DEVNULL
    assert options["check"] is False
