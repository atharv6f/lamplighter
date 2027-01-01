"""The artifact stores as the service builds them, behind the scrub of secrets."""

from dataclasses import replace
from pathlib import Path

from lamplighter.adapters.redacting import Redaction
from lamplighter.app.main import artifact_stores_on
from lamplighter.ports import NewComment, SetTitle
from tests.artifact_kit import ARTIFACT, YOU, change, done, new, text, there
from tests.config_kit import loaded
from tests.fake_clock import FakeClock
from tests.redaction_kit import MADE_UP_KEY, made_up_key
from tests.sqlite.helpers import opened, run


def test_a_key_in_use_is_scrubbed_from_what_the_service_saves(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    redaction = Redaction((made_up_key(),), lambda _store, _name: None)
    stores = artifact_stores_on(connection, loaded(tmp_path), FakeClock(), redaction)
    made = replace(new(text(1, "Bread")), title=f"Plan {MADE_UP_KEY}")
    done(run(stores.store.make(made)))
    done(run(stores.store.save(change(SetTitle(made.title, f"{MADE_UP_KEY} plan")))))
    comment = NewComment(
        comment_id="c-000000000001",
        artifact_id=ARTIFACT,
        part_id=None,
        at_version=1,
        marked=None,
        session_id=None,
        written_in_chat=True,
        text=MADE_UP_KEY,
        by=YOU,
        asker="you",
        outside=False,
    )
    assert run(stores.comments.add(comment)) is None
    head = there(run(stores.library.get(ARTIFACT))).head
    assert head.title == "<secret anthropic> plan"
    connection.close()
    assert MADE_UP_KEY.encode() not in (tmp_path / "state.db").read_bytes()
