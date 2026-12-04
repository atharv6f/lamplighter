"""The SQLite conversations keep their sessions after the file is opened again."""

import asyncio
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteConversations
from tests.sqlite.helpers import opened


def test_the_current_session_is_there_after_the_file_is_opened_again(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    first = opened(path)
    saved = asyncio.run(
        SqliteConversations(first).set_current("telegram", "c:1", "sess-a")
    )
    assert saved is None
    first.close()
    again = SqliteConversations(opened(path))
    assert asyncio.run(again.current("telegram", "c:1")) == "sess-a"
