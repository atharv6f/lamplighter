"""A chat makes, reads, changes and finds artifacts, and what a kill leaves."""

import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.scripted_model import ScriptedReply
from lamplighter.core import ArtifactParts, artifact_replies, artifact_run_spec
from lamplighter.core.arguments_check import unsupported
from lamplighter.core.artifact_looks import LETTER, PLAIN, REPORT, look_faults
from lamplighter.core.artifact_replies import FOLLOWS_A_SHEET
from lamplighter.core.artifact_tools import artifact_entries, with_artifacts
from lamplighter.core.child_spec import child_spec
from lamplighter.core.job_run_tools import LOOKS_NOTHING_UP
from lamplighter.core.rehearsals import rehearsal_tools
from lamplighter.core.sub_run_brief import SubRunBrief
from lamplighter.ports import (
    ArtifactAt,
    ArtifactChange,
    ArtifactEdit,
    ArtifactForm,
    ArtifactType,
    ByRun,
    Failure,
    JsonObject,
    Look,
    SavedVersion,
    SentLink,
    SetLook,
    SetTitle,
    TextPart,
    WritePart,
    look_problem,
)
from tests.artifact_chat import (
    DOCUMENTS,
    FORMS,
    PAGE,
    ArtifactChat,
    call,
    make,
    open_chat,
    plain_text,
)
from tests.artifact_kit import YOU
from tests.documents.kit import id_of, whole
from tests.dying_artifact_store import DiesOnce
from tests.kill_kit import Killed
from tests.ladder_kit import on_this_mac
from tests.page_kit import MadeUpTrial, page_form
from tests.run_history import SESSION, SPEC, inbound
from tests.sheet_kit import NO_EXCEL

BRIEF = SubRunBrief("sess-child", "read_pages", "Look.", 10, 60, 1_000, 0, 1, {})
PLAN = "# Picnic\n\nWe meet at noon.\n\n## Food\n\n- Bread\n- Soup"


@pytest.fixture
def chat(tmp_path: Path) -> ArtifactChat:
    return open_chat(tmp_path)


def saved(result: JsonObject) -> tuple[str, int]:
    artifact: Any = result["artifact"]
    return artifact["id"], artifact["version"]


def made_by(chat: ArtifactChat, text: str = PLAN) -> str:
    (result,) = chat.run(make(text))
    return saved(result)[0]


def now(chat: ArtifactChat, artifact_id: str) -> ArtifactAt:
    found = asyncio.run(chat.world.library.get(artifact_id))
    assert isinstance(found, ArtifactAt), found
    return found


def change(artifact_id: str, version: int, *changes: JsonObject, **more: Any) -> Any:
    return call(
        "change_artifact",
        id=artifact_id,
        version=version,
        changes=list(changes),
        **more,
    )


def you_write(chat: ArtifactChat, artifact_id: str, words: str, text: str) -> None:
    """Change one part yourself, as in the app, while the model isn't looking."""
    at = now(chat, artifact_id)
    body: JsonObject = {"runs": [{"text": text}]}
    you_save(chat, artifact_id, WritePart(id_of(at, words), at.version, body, text))


def you_save(chat: ArtifactChat, artifact_id: str, edit: ArtifactEdit) -> None:
    done = asyncio.run(
        chat.world.store.save(
            ArtifactChange(
                artifact_id=artifact_id,
                change_id=f"yours-{now(chat, artifact_id).version}",
                edits=(edit,),
                by=YOU,
                asker="you",
                outside=False,
            )
        )
    )
    assert isinstance(done, SavedVersion), done


# --- make


def test_the_type_alone_answers_how_to_write_one_and_makes_none(
    chat: ArtifactChat,
) -> None:
    (result,) = chat.run(call("make_artifact", type="document"))
    how = artifact_replies.HOW.format(how=DOCUMENTS.how_to)
    assert plain_text(result).startswith(how)
    assert "Nothing is made yet, so there is no id." in plain_text(result)
    assert "artifact" not in result
    assert asyncio.run(chat.world.library.all(True)) == ()


def test_a_document_is_made_by_the_run_and_its_answer_names_every_part(
    chat: ArtifactChat,
) -> None:
    (result,) = chat.run(make(PLAN, title="Picnic\n plan"))
    artifact_id, version = saved(result)
    at = now(chat, artifact_id)
    assert (at.head.type, at.head.title, version) == ("document", "Picnic plan", 1)
    assert whole(at) == PLAN
    assert result["artifact"] == {
        "id": artifact_id,
        "version": 1,
        "what": "made",
        "type": "document",
    }
    assert result["is_error"] is False
    assert all(part.part_id in str(result["text"]) for part in at.parts)
    versions = asyncio.run(chat.world.library.versions(artifact_id))
    assert not isinstance(versions, Failure)
    by = versions[0].by
    assert isinstance(by, ByRun) and by.session_id == SESSION


def test_a_sheet_s_numbers_are_told_after_each_save(chat: ArtifactChat) -> None:
    text = """{"name": "Bills",
        "columns": [{"name": "Where"},
            {"name": "Cost", "type": "number", "total": "=SUM([Cost])"}],
        "rows": [{"Where": "Alma", "Cost": 30}, {"Where": "Taxi", "Cost": 22}]}"""
    made = chat.one(call("make_artifact", type="sheet", title="Bills", text=text))
    assert "- the total of Cost: 52" in made
    at = made.split()[1].strip(",")
    row = next(line.split()[1] for line in made.splitlines() if "Taxi" in line)
    change = {"do": "write", "part": row, "text": '{"Cost": 24}'}
    saved = chat.one(call("change_artifact", id=at, version=1, changes=[change]))
    assert "- the total of Cost: 54" in saved and "Taken out" not in saved
    change = {"do": "remove", "part": row}
    saved = chat.one(call("change_artifact", id=at, version=2, changes=[change]))
    assert "Taken out now:\n- row: Taxi" in saved
    assert "- the total of Cost: 30" in saved


def test_a_document_beside_a_sheet_is_told_how_a_number_follows(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    read = call("read_artifact", id=artifact_id)
    assert FOLLOWS_A_SHEET not in chat.one(read, session="first")
    sheet = '{"name": "Costs", "columns": [{"name": "What"}], "rows": []}'
    add: JsonObject = {"do": "add_tab", "type": "sheet", "name": "Costs", "text": sheet}
    chat.run(change(artifact_id, 1, add))
    once, again = chat.run(read, read, session="other")
    assert FOLLOWS_A_SHEET in plain_text(once)
    assert FOLLOWS_A_SHEET not in plain_text(again)


@pytest.mark.parametrize(
    "asked",
    [
        call("make_artifact", type="document", text=PLAN),
        make("  "),
        call(
            "make_artifact",
            type="document",
            title="Picnic",
            text=PLAN,
            look={"page": "blue"},
        ),
    ],
)
def test_what_can_not_be_made_says_that_nothing_was(
    chat: ArtifactChat, asked: Any
) -> None:
    (result,) = chat.run(asked)
    assert result["is_error"] is True
    assert str(result["text"]).startswith("Nothing was made.")
    assert "artifact" not in result
    assert asyncio.run(chat.world.library.all(True)) == ()


@pytest.mark.parametrize("size", [{"heading_size": 400}, {"text_size": 220}])
def test_a_look_with_letters_too_large_for_a_page_is_refused(
    chat: ArtifactChat, size: JsonObject
) -> None:
    artifact_id = made_by(chat)
    (result,) = chat.run(change(artifact_id, 1, look=size))
    assert "must be at most" in str(result["text"])
    assert now(chat, artifact_id).version == 1


def test_a_look_is_kept_as_asked_and_a_color_hard_to_read_is_told(
    chat: ArtifactChat,
) -> None:
    look = {"page": "#FFFFFF", "text": "#EEEEEE", "heading_size": 30}
    asked = call("make_artifact", type="document", title="Picnic", text=PLAN, look=look)
    (result,) = chat.run(asked)
    at = now(chat, saved(result)[0])
    assert (at.look.text, at.look.heading_size) == ("#eeeeee", 30)
    assert "The look's text color #eeeeee is hard to read" in str(result["text"])


def test_a_color_hard_to_read_is_told_though_the_rest_can_not_be_checked(
    chat: ArtifactChat,
) -> None:
    parts = chat.loop.artifacts
    assert parts is not None
    closed = Failure(kind="unavailable", effect="none", message="No app.", source="app")
    pages = page_form(chat.world.library, MadeUpTrial(closed))
    forms: dict[ArtifactType, ArtifactForm] = {**FORMS, "page": pages}
    chat.loop.artifacts = replace(parts, forms=forms)
    chat.spec = artifact_run_spec(SPEC, forms)
    page = {"type": "page", "title": "Plan", "text": "<p>Bring cups.</p>"}
    (pale,) = chat.run(call("make_artifact", **page, look={"text": "#eeeeee"}))
    said = plain_text(pale)
    assert "The look's text color #eeeeee is hard to read" in said
    assert "It could not be checked for mistakes (unavailable)" in said
    (plain,) = chat.run(call("make_artifact", **page))
    assert "It could not be checked for mistakes (unavailable)" in plain_text(plain)
    assert "What is wrong in it:" not in plain_text(plain)


def test_a_new_look_that_can_not_be_read_changes_nothing(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    dark = {"page": "#123524", "heading_size": 40}
    (result,) = chat.run(change(artifact_id, 1, look=dark))
    assert result["is_error"] is True
    said = str(result["text"])
    assert said.startswith("Nothing was changed. The look's text color #1e1c19 is hard")
    assert "#123524" in said and "The look stays as it was." in said
    assert now(chat, artifact_id).version == 1
    light = {**dark, "text": "#f5f1e6", "quiet": "#c9d3c4", "accent": "#e7b85c"}
    chat.run(change(artifact_id, 1, look=light))
    assert now(chat, artifact_id).look.page == "#123524"


def test_a_look_asked_for_after_your_own_is_read_again_and_given(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    chosen = SetLook(1, LETTER)
    asyncio.run(
        chat.world.store.save(
            ArtifactChange(artifact_id, "yours", (chosen,), YOU, "you", False, "")
        )
    )
    dark = {"accent": "#123524"}
    (told,) = chat.run(change(artifact_id, 1, look=dark))
    assert "read it again and give the look then" in str(told["text"])
    chat.run(change(artifact_id, 2, look=dark))
    assert now(chat, artifact_id).look == replace(LETTER, accent="#123524")


def test_a_look_that_was_hard_to_read_already_can_change_in_the_rest(
    chat: ArtifactChat,
) -> None:
    pale = {"text": "#eeeeee"}
    asked = call("make_artifact", type="document", title="Picnic", text=PLAN, look=pale)
    artifact_id = saved(chat.run(asked)[0])[0]
    (result,) = chat.run(change(artifact_id, 1, look={"heading_size": 40}))
    assert now(chat, artifact_id).look.heading_size == 40
    assert "hard to read" not in str(result["text"])


def test_a_color_hard_to_read_is_told_once_and_not_after_each_change(
    chat: ArtifactChat,
) -> None:
    pale = {"text": "#eeeeee"}
    text = '{"name": "Costs", "columns": [{"name": "What"}], "rows": []}'
    asked = call("make_artifact", type="sheet", title="Costs", text=text, look=pale)
    (made,) = chat.run(asked)
    assert "hard to read" in str(made["text"])
    artifact_id = saved(made)[0]
    table = now(chat, artifact_id).parts[0].part_id
    # What is wrong in the sheet itself is still told.
    wrong = '{"columns": [{"name": "Twice", "formula": "=1/0"}], "rows": [{}]}'
    more: JsonObject = {"do": "add", "after": table, "text": wrong}
    (result,) = chat.run(change(artifact_id, 1, more))
    said = str(result["text"])
    assert said.startswith("Saved") and "What is wrong in it:" in said
    assert "hard to read" not in said


@pytest.mark.parametrize("look", [PLAIN, LETTER, REPORT])
def test_every_look_that_is_offered_can_be_read_and_saved(look: Look) -> None:
    assert look_faults(look) == ()
    assert look_problem(look) is None


# --- read and find


def test_a_document_is_read_with_its_version_and_ids(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    text = chat.one(call("read_artifact", id=artifact_id))
    assert text.startswith(f'{artifact_id}, document, "Picnic", version 1.')
    at = now(chat, artifact_id)
    assert f"[{id_of(at, 'We meet')}] We meet at noon." in text
    part = chat.one(call("read_artifact", id=artifact_id, part=id_of(at, "Food")))
    assert "Bread" in part and "We meet" not in part


def test_it_is_found_by_its_words_and_with_none_the_newest_are_given(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    assert artifact_id in chat.one(call("find_artifacts", words="bread"))
    assert artifact_id in chat.one(call("find_artifacts"))
    assert chat.one(call("find_artifacts", words="cheese")).startswith("None found.")


@pytest.mark.parametrize("tool", ["read_artifact", "change_artifact"])
def test_one_that_is_kept_or_never_was_looks_the_same(
    tmp_path: Path, tool: str
) -> None:
    kept_here = open_chat(tmp_path, on_this_mac(SPEC, kept_here=True))
    artifact_id = made_by(kept_here)
    assert now(kept_here, artifact_id).head.kept_here
    assert artifact_id in kept_here.one(call("find_artifacts", words="bread"))
    open_one = replace(kept_here, spec=open_chat(tmp_path / "x").spec)
    more: dict[str, Any] = (
        {"version": 1, "title": "Mine"} if tool == "change_artifact" else {}
    )
    gone = "a-" + "0" * 12
    told = open_one.one(call(tool, id=artifact_id, **more), session="other")
    never = open_one.one(call(tool, id=gone, **more), session="other")
    assert told.replace(artifact_id, gone) == never
    assert "No artifact has the id" in told
    found = open_one.one(call("find_artifacts", words="bread"), session="other")
    assert artifact_id not in found
    assert artifact_id not in open_one.one(call("find_artifacts"), session="other")


@pytest.mark.parametrize("words", [None, "bread"])
def test_one_kept_on_this_mac_is_named_to_you_and_not_to_the_model(
    tmp_path: Path, words: str | None
) -> None:
    kept = open_chat(tmp_path, on_this_mac(SPEC, kept_here=True))
    artifact_id = made_by(kept)
    title = now(kept, artifact_id).head.title
    asked = {} if words is None else {"words": words}
    # To a chat on this Mac nothing is left out.
    (found,) = kept.run(call("find_artifacts", **asked), session="third")
    assert "left_out" not in found
    paid = replace(kept, spec=open_chat(tmp_path / "x").spec)
    named = [{"kind": "artifact", "id": artifact_id, "title": title}]
    (found,) = paid.run(call("find_artifacts", **asked), session="other")
    assert found["left_out"] == named
    assert title not in plain_text(found) and artifact_id not in plain_text(found)
    (read,) = paid.run(call("read_artifact", id=artifact_id), session="other")
    assert read["left_out"] == named


def test_a_chat_sent_out_goes_on_with_what_it_made(tmp_path: Path) -> None:
    # The service starts a run that is not kept in such a chat only after your yes.
    kept = open_chat(tmp_path, on_this_mac(SPEC, kept_here=True))
    artifact_id = made_by(kept)
    paid = replace(kept, spec=open_chat(tmp_path / "x").spec)
    assert artifact_id in paid.one(call("find_artifacts", words="bread"))
    assert "None found" not in paid.one(call("find_artifacts"))
    warm: JsonObject = {"page": "#fff4e5"}
    changed = paid.one(change(artifact_id, 1, title="Our picnic", look=warm))
    assert "version 2" in changed
    back = call("change_artifact", id=artifact_id, version=2, back_to=1)
    assert "version 3" in paid.one(back)
    # It stays kept from every other chat.
    assert now(paid, artifact_id).head.kept_here
    told = paid.one(call("read_artifact", id=artifact_id), session="other")
    assert "No artifact has the id" in told


def test_your_yes_opens_one_kept_here_as_it_was_then(tmp_path: Path) -> None:
    kept = open_chat(tmp_path, on_this_mac(SPEC, kept_here=True))
    artifact_id = made_by(kept)
    paid = replace(kept, spec=open_chat(tmp_path / "x").spec)
    link = SentLink("artifact", artifact_id, "Picnic", "", False, 1, sent_out="1")
    look = call("read_artifact", id=artifact_id)
    assert "We meet at noon" in paid.one(look, session="other", links=(link,))
    # The yes is for that chat alone.
    assert "No artifact has the id" in paid.one(look, session="third")
    # The two share an inbox, which takes each message number once.
    kept.messages, paid.messages = 10, 20
    kept.run(change(artifact_id, 1, title="A secret picnic"), session="fourth")
    assert now(kept, artifact_id).version == 2
    told = paid.one(look, session="fifth", links=(link,))
    assert "never make another one in its place" in told


def test_what_another_chat_wrote_in_it_does_not_go_with_the_chat(
    tmp_path: Path,
) -> None:
    kept = open_chat(tmp_path, on_this_mac(SPEC, kept_here=True))
    artifact_id = made_by(kept)
    kept.one(change(artifact_id, 1, title="Our secret picnic"), session="other")
    paid = replace(kept, spec=open_chat(tmp_path / "x").spec)
    told = paid.one(call("read_artifact", id=artifact_id))
    assert "never make another one in its place" in told
    refused = paid.one(change(artifact_id, 1, title="Mine"))
    assert refused.startswith("Nothing was changed.")
    assert "linking it with @" in refused
    # What the other chat wrote is not told, nor that it was there.
    assert "secret" not in told + refused
    # A chat that never had the id is told what it is told of one never made.
    never = paid.one(call("read_artifact", id=artifact_id), session="third")
    assert "No artifact has the id" in never


def told_how(chat: ArtifactChat, kind: str = "document") -> str:
    return chat.one(call("make_artifact", type=kind))


def test_a_later_run_is_told_of_what_is_there_before_it_makes_another(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    chat.run(change(artifact_id, 1, title="A secret picnic"))
    told = told_how(chat, "sheet")
    assert f"- {artifact_id}, document, version 2\n" in told
    assert "Change that one with change_artifact" in told
    assert "Nothing is made yet" not in told
    # A title can hold words from outside, and the rules stand beside it.
    assert "secret" not in told


@pytest.mark.parametrize("was", ["document", "sheet"])
def test_a_later_run_that_writes_at_once_makes_none_until_it_was_told(
    chat: ArtifactChat, was: str
) -> None:
    sheet = '{"name": "Costs", "columns": [{"name": "Who"}], "rows": []}'
    old = make(PLAN)
    if was == "sheet":
        old = call("make_artifact", type="sheet", title="Costs", text=sheet)
    (first,) = chat.run(old)
    artifact_id = saved(first)[0]
    # A call worked out at its turn, so that nothing asks how to write one before it.
    _, early, later = chat.run(
        call(PAGE.name), lambda _: make(PLAN), lambda _: make(PLAN)
    )
    said = plain_text(early)
    assert said.startswith("Nothing was made. Stop first.")
    assert f"- {artifact_id}, {was}, version 1\n" in said
    assert "a chat can have any number" in said
    assert "artifact" not in early
    # It was told, so the one it asks for now is one that is wanted.
    assert saved(later)[0] != artifact_id


def test_two_written_in_one_reply_are_both_stopped_until_it_was_told(
    chat: ArtifactChat,
) -> None:
    made_by(chat)
    asked = [replace(make(PLAN), id=f"two{place}") for place in (1, 2)]
    said: list[ScriptedReply] = [
        ScriptedReply(tuple(asked), "tool_calls"),
        ScriptedReply((replace(asked[0], id="again"),), "tool_calls"),
        ScriptedReply((TextPart("Done."),), "end"),
    ]
    chat.reply_with(said)
    first, second, again = chat.results()[-3:]
    assert plain_text(first).startswith("Nothing was made. Stop first.")
    assert plain_text(second).startswith("Nothing was made. Stop first.")
    assert plain_text(again).startswith("Saved. ")


def test_what_this_run_made_does_not_stand_in_the_way_of_a_second_one(
    chat: ArtifactChat,
) -> None:
    asked = call("make_artifact", type="sheet")
    *_, told = chat.run(make(PLAN), asked)
    assert "Nothing is made yet" in plain_text(told)


def test_only_what_the_chat_has_and_may_read_is_told_before_a_new_one(
    tmp_path: Path,
) -> None:
    kept = open_chat(tmp_path, on_this_mac(SPEC, kept_here=True))
    artifact_id = made_by(kept)
    assert "Nothing is made yet" in kept.one(
        call("make_artifact", type="document"), session="other"
    )
    paid = replace(kept, spec=open_chat(tmp_path / "x").spec)
    assert artifact_id in told_how(paid)
    kept.messages = paid.messages
    kept.one(change(artifact_id, 1, title="Our secret picnic"), session="fourth")
    paid.messages = kept.messages
    assert artifact_id not in told_how(paid)


def test_one_made_after_a_message_you_changed_is_not_told(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    events = asyncio.run(chat.loop.events(SESSION))
    (yours,) = (each for each in events if each.type == "user_message")
    changed = replace(inbound("again", "Go on.", SESSION), replaces=yours.event_id)
    assert not isinstance(asyncio.run(chat.loop.inbox.accept(changed)), Failure)
    chat.carry_on(call("make_artifact", type="document"))
    told = plain_text(chat.results()[-1])
    assert "Nothing is made yet" in told
    assert artifact_id not in told


def test_a_deleted_one_is_not_told_before_a_new_one(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    asyncio.run(chat.world.store.delete(artifact_id, YOU, "you"))
    assert "Nothing is made yet" in told_how(chat)


def test_a_deleted_one_is_told_as_deleted(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    asyncio.run(chat.world.store.delete(artifact_id, YOU, "you"))
    assert "deleted" in chat.one(call("read_artifact", id=artifact_id))


def test_text_from_outside_marks_what_is_made_and_what_reads_it(
    chat: ArtifactChat,
) -> None:
    clean = made_by(chat)
    (read,) = chat.run(call("read_artifact", id=clean))
    assert "outside" not in read and "tainted" not in read
    results = chat.run(call("page"), make("Soup is free."), session="other")
    artifact_id = saved(results[1])[0]
    assert now(chat, artifact_id).head.outside
    (read,) = chat.run(call("read_artifact", id=artifact_id), session="third")
    assert read["outside"] is True and read["tainted"] is True
    assert "Soup is free." in plain_text(read)
    (found,) = chat.run(call("find_artifacts", words="soup"), session="fourth")
    assert found["tainted"] is True
    # The answer to a change names what stands there, which may be a stranger's.
    replaced: JsonObject = {"do": "replace", "old": "free", "new": "hot"}
    (result,) = chat.run(change(artifact_id, 1, replaced), session="fifth")
    assert result["tainted"] is True and "Soup is hot." in plain_text(result)
    # So may the reason for not making one.
    nowhere: JsonObject = {"do": "add", "text": "Bring a cup."}
    (refused,) = chat.run(change(artifact_id, 2, nowhere), session="sixth")
    assert refused["outside"] is True and refused["tainted"] is True


def test_a_long_text_is_read_again_once_in_a_run(chat: ArtifactChat) -> None:
    long = (
        "# Picnic 2026\n\nWe are 14, and 52 came last year. " + "We eat outside. " * 50
    )

    def rewritten(told: str) -> Any:
        found = re.search(r"a-[0-9a-f]{12}", told)
        assert found is not None
        anew = long.replace("outside", "by the lake") + " Bring 77 cups."
        return change(found[0], 1, {"do": "write", "text": anew})

    first, second = chat.run(make(long), rewritten)
    asked = "Before you answer, read it once more"
    assert asked in plain_text(first)
    assert plain_text(first).endswith("in nothing you were given: 14, 52.")
    assert "by the lake" in plain_text(second)
    assert asked not in plain_text(second)
    # A new run is asked again, and what a tool read is given. It is asked once
    # there too, where the results stand in the wrapper for text from outside.
    _, third, fourth = chat.run(call(PAGE.name), make(long), rewritten, session="other")
    assert plain_text(third).endswith("in nothing you were given: 52.")
    assert asked not in plain_text(fourth)


def test_what_can_not_stay_is_not_told_that_it_can(chat: ArtifactChat) -> None:
    drawn = "# Parcels\n\n```\nIn --> Check --> Out\n```"
    _, early = chat.run(call(PAGE.name), lambda _: make(drawn))
    said = plain_text(early)
    assert "is a drawing made of signs." in said
    assert "It can stay as you wrote it." not in said


def test_what_a_model_wrote_before_it_was_told_how_is_kept(chat: ArtifactChat) -> None:
    _, early, later = chat.run(
        call(PAGE.name), lambda _: make(PLAN), lambda _: make(PLAN)
    )
    assert early["is_error"] is False
    assert plain_text(early).startswith("Saved. ")
    assert "It can stay as you wrote it." in plain_text(early)
    # All the rules at once made a model go over a good text again.
    assert DOCUMENTS.how_to not in plain_text(early)
    made = early["artifact"]
    assert isinstance(made, dict)
    assert whole(now(chat, str(made["id"]))) == PLAN
    assert later["is_error"] is False


def test_a_text_that_repeats_the_rules_does_not_pass_for_them(
    chat: ArtifactChat,
) -> None:
    made_by(chat, f"The rules say:\n\n`````\n{DOCUMENTS.how_to}\n`````")
    (found,) = chat.run(call("find_artifacts"), session="other")
    named = re.search(r"a-[0-9a-f]{12}", plain_text(found))
    assert named is not None
    read, early = chat.run(
        call("read_artifact", id=named[0]), lambda _: make(PLAN), session="other"
    )
    assert DOCUMENTS.how_to in plain_text(read)
    assert "It can stay as you wrote it." in plain_text(early)


def test_a_long_early_text_is_read_again_as_well(chat: ArtifactChat) -> None:
    long = "# Picnic\n\n" + "We eat outside. " * 50 + "Bring 52 cups."
    _, early = chat.run(call(PAGE.name), lambda _: make(long))
    said = plain_text(early)
    assert "Before you answer, read it once more" in said
    assert "were given: 52." in said and "It can stay as you wrote it." in said


def test_a_sheet_that_can_not_be_read_tells_its_rules_once(chat: ArtifactChat) -> None:
    sheet = call("make_artifact", type="sheet", title="Costs", text="no table")
    _, early = chat.run(call(PAGE.name), lambda _: sheet)
    assert early["is_error"] is True
    assert plain_text(early).count(FORMS["sheet"].how_to) == 1


def test_a_text_that_can_not_be_read_gets_the_rules_with_what_is_wrong(
    chat: ArtifactChat,
) -> None:
    _, early = chat.run(call(PAGE.name), lambda _: make(" "))
    assert early["is_error"] is True and "artifact" not in early
    assert plain_text(early).startswith("Nothing was made.")
    assert "You were not told yet how to write one." in plain_text(early)
    assert plain_text(early).endswith(DOCUMENTS.how_to)


def test_a_short_text_is_not_read_again(chat: ArtifactChat) -> None:
    (result,) = chat.run(make(PLAN))
    assert "read it once more" not in plain_text(result)


def test_who_reads_a_page_is_told_once_what_a_page_can_do(chat: ArtifactChat) -> None:
    parts = chat.loop.artifacts
    assert parts is not None
    pages = page_form(chat.world.library)
    forms: dict[ArtifactType, ArtifactForm] = {**FORMS, "page": pages}
    chat.loop.artifacts = replace(parts, forms=forms)
    chat.spec = artifact_run_spec(SPEC, forms)
    page = (
        "<html><head><title>Plan</title></head><body><p>Bring cups.</p></body></html>"
    )
    (made,) = chat.run(call("make_artifact", type="page", title="Plan", text=page))
    read = call("read_artifact", id=saved(made)[0])
    first, again = chat.run(read, read, session="other")
    assert pages.how_to in plain_text(first)
    assert pages.how_to not in plain_text(again)


# --- change


@pytest.mark.parametrize("tool", ["change_artifact", "read_artifact"])
def test_an_id_that_was_made_up_leads_to_no_other_artifact(
    chat: ArtifactChat, tool: str
) -> None:
    artifact_id = made_by(chat)
    edit: JsonObject = {"do": "add", "text": "Mine"}
    asked = call(tool, id="pending", version=1, changes=[edit])
    if tool == "read_artifact":
        asked = call(tool, id="pending")
    said = chat.one(asked)
    assert '"pending" is no id.' in said and "call make_artifact" in said
    assert "find_artifacts" not in said
    assert whole(now(chat, artifact_id)) == PLAN


def test_words_are_replaced_and_everything_else_stays(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    before = now(chat, artifact_id)
    (result,) = chat.run(
        change(artifact_id, 1, {"do": "replace", "old": "at noon", "new": "at one"})
    )
    after = now(chat, artifact_id)
    assert whole(after) == PLAN.replace("at noon", "at one")
    assert [p.part_id for p in after.parts] == [p.part_id for p in before.parts]
    assert result["artifact"] == {
        "id": artifact_id,
        "version": 2,
        "what": "changed",
        "type": "document",
    }
    versions = asyncio.run(chat.world.library.versions(artifact_id))
    assert not isinstance(versions, Failure)
    assert versions[0].line == "We meet at one."


def test_a_change_of_text_that_turns_the_line_round_is_saved(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    number = "\u202a+1 555 0100\u202c"
    chat.run(change(artifact_id, 1, {"do": "add", "after": "last", "text": number}))
    versions = asyncio.run(chat.world.library.versions(artifact_id))
    assert not isinstance(versions, Failure)
    assert (versions[0].version, versions[0].line) == (2, "+1 555 0100")
    assert number in whole(now(chat, artifact_id))


def test_the_answer_says_what_a_new_part_stands_after(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    soup = id_of(now(chat, artifact_id), "Soup")
    (result,) = chat.run(
        change(
            artifact_id,
            1,
            {"do": "add", "after": soup, "text": "- Cake\n- Tea"},
            {"do": "write", "part": soup, "text": "- Stew"},
        )
    )
    said = plain_text(result)
    # Only the first of the parts written together says it, and one that
    # stays where it was doesn't.
    assert "after" not in said
    (result,) = chat.run(
        change(artifact_id, 2, {"do": "add", "after": soup, "text": "- Salt"}),
        session="again",
    )
    assert ' list item: Salt, now after "Stew"' in plain_text(result)


def test_every_way_to_change_works_in_one_call(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    at = now(chat, artifact_id)
    food, bread, soup = (id_of(at, each) for each in ("Food", "Bread", "Soup"))
    meet = id_of(at, "We meet")
    (result,) = chat.run(
        change(
            artifact_id,
            1,
            {"do": "write", "part": meet, "text": "We meet at **two**."},
            {"do": "replace", "part": meet, "old": "two", "new": "three"},
            {"do": "remove", "part": bread},
            {"do": "add", "after": soup, "text": "- Cake"},
            {"do": "add", "after": food, "text": "Bring cups too."},
            {"do": "add", "before": food, "text": "## Rain\n\nThe hall."},
            {"do": "move", "part": food, "after": meet},
            title="Supper",
        )
    )
    assert result["is_error"] is False, result["text"]
    after = now(chat, artifact_id)
    assert whole(after) == (
        "# Picnic\n\nWe meet at **three**.\n\n## Food\n\n- Soup\n- Cake\n\n"
        "Bring cups too.\n\n## Rain\n\nThe hall."
    )
    assert (after.version, after.head.title) == (2, "Supper")
    assert id_of(after, "Food") == food


@pytest.mark.parametrize(
    ("asked", "says"),
    [
        (
            {"do": "replace", "old": "noon"},
            "replace needs old, the words in it now, and new",
        ),
        ({"do": "write", "part": "p-000000000000", "text": "x"}, "No part has the id"),
        ({"do": "write", "part": "Food", "text": "x"}, "no part's id"),
        ({"do": "write"}, "needs text"),
        ({"do": "add"}, "needs text"),
        ({"do": "add", "after": "last", "before": "first", "text": "x"}, "no part's"),
        ({"do": "move", "after": "last"}, "needs part"),
    ],
)
def test_a_change_that_can_not_be_made_changes_nothing(
    chat: ArtifactChat, asked: JsonObject, says: str
) -> None:
    artifact_id = made_by(chat)
    good: JsonObject = {"do": "replace", "old": "noon", "new": "one"}
    (result,) = chat.run(change(artifact_id, 1, good, asked))
    text = str(result["text"])
    assert text.startswith("Nothing was changed. Change 2: ") and says in text
    assert result["is_error"] is True and "artifact" not in result
    assert whole(now(chat, artifact_id)) == PLAN


def test_a_remove_that_names_nothing_is_told_and_the_rest_is_saved(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    good: JsonObject = {"do": "replace", "old": "noon", "new": "one"}
    (result,) = chat.run(change(artifact_id, 1, good, {"do": "remove"}))
    text = str(result["text"])
    assert "We meet at one." in text and "Change 2: remove needs part." in text


@pytest.mark.parametrize(
    ("wrong", "says"),
    [
        ({"old": "supper"}, 'The words "supper" aren\'t there.'),
        ({"old": "e"}, "times"),
    ],
)
def test_a_change_whose_words_are_not_found_is_the_only_one_to_make_again(
    chat: ArtifactChat, wrong: JsonObject, says: str
) -> None:
    artifact_id = made_by(chat)
    good: JsonObject = {"do": "replace", "old": "noon", "new": "one"}
    last: JsonObject = {"do": "add", "after": "last", "text": "Bring cups."}
    asked: JsonObject = {"do": "replace", "new": "x", **wrong}

    (result,) = chat.run(change(artifact_id, 1, good, asked, last))

    text = str(result["text"])
    assert text.startswith("Saved. ") and result["is_error"] is False
    told = text.split("All but this was changed. Make only this again:\n")[1]
    assert told.startswith("Change 2: ") and says in told.split("\n")[0]
    after = now(chat, artifact_id)
    assert after.version == 2
    assert whole(after) == PLAN.replace("noon", "one") + "\n\nBring cups."


def test_words_looked_for_in_the_wrong_part_are_told_with_the_part_they_are_in(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    at = now(chat, artifact_id)
    bread, meet = id_of(at, "Bread"), id_of(at, "We meet")
    wrong: JsonObject = {"do": "replace", "part": bread, "old": "noon", "new": "one"}

    (result,) = chat.run(change(artifact_id, 1, wrong))

    assert result["is_error"] is True
    assert result["text"] == (
        f'Nothing was changed. The words "noon" aren\'t in {bread}. They are in {meet}.'
    )
    assert whole(now(chat, artifact_id)) == PLAN


@pytest.mark.parametrize("earlier", ["remove", "write"])
def test_a_change_that_an_earlier_one_is_in_the_way_of_is_told_so(
    chat: ArtifactChat, earlier: str
) -> None:
    artifact_id = made_by(chat)
    food = id_of(now(chat, artifact_id), "Food")
    first: JsonObject = (
        {"do": "remove", "part": food}
        if earlier == "remove"
        else {"do": "write", "text": "# Picnic\n\nCome along."}
    )
    bread: JsonObject = {"do": "replace", "old": "Bread", "new": "Cake"}
    said = chat.one(change(artifact_id, 1, first, bread))
    assert "aren't there" in said and "It could be made alone" in said
    assert whole(now(chat, artifact_id)) == PLAN
    never: JsonObject = {"do": "replace", "old": "supper", "new": "x"}
    assert "made alone" not in chat.one(
        change(artifact_id, 1, first, never), session="again"
    )


def test_the_new_words_of_a_replace_may_be_given_as_text(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    chat.run(change(artifact_id, 1, {"do": "replace", "old": "noon", "text": "one"}))
    assert whole(now(chat, artifact_id)) == PLAN.replace("noon", "one")
    line: JsonObject = {"do": "replace", "old": "one", "text": "We meet at two."}
    assert "only the words in place of old" in chat.one(change(artifact_id, 2, line))
    both: JsonObject = {"do": "replace", "old": "one", "new": "two", "text": "ten"}
    chat.run(change(artifact_id, 2, both))
    assert whole(now(chat, artifact_id)) == PLAN.replace("noon", "two")


def test_a_replace_without_the_old_words_is_told_of_write(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    part = now(chat, artifact_id).parts[-1].part_id
    bare: JsonObject = {"do": "replace", "part": part, "text": "$750"}
    said = chat.one(change(artifact_id, 1, bare))
    assert "replace needs old" in said and "use write with part and text" in said
    assert whole(now(chat, artifact_id)) == PLAN


def test_a_change_never_leaves_an_artifact_with_no_part(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat, "Bring cups.")
    only = now(chat, artifact_id).parts[0].part_id
    out: JsonObject = {"do": "remove", "part": only}
    assert "takes out everything there is" in chat.one(change(artifact_id, 1, out))
    assert whole(now(chat, artifact_id)) == "Bring cups."
    more: JsonObject = {"do": "add", "after": only, "text": "Bring plates."}
    chat.run(change(artifact_id, 1, more, out))
    assert whole(now(chat, artifact_id)) == "Bring plates."


def test_a_model_that_names_a_place_loosely_is_understood(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    at = now(chat, artifact_id)
    bread, soup = id_of(at, "Bread"), id_of(at, "Soup")
    only_part = {"do": "add", "part": bread, "text": "- Pie"}
    both = {"do": "add", "after": soup, "before": bread, "text": "- Cake"}
    chat.run(change(artifact_id, 1, only_part, both))
    after = whole(now(chat, artifact_id))
    assert after.endswith("- Bread\n- Pie\n- Soup\n- Cake")
    (result,) = chat.run(change(artifact_id, 2, {"do": "move", "part": bread}))
    assert "Give after or before" in str(result["text"])


def test_a_part_can_not_go_inside_itself(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    at = now(chat, artifact_id)
    inside: JsonObject = {
        "do": "move",
        "part": id_of(at, "Food"),
        "after": id_of(at, "Soup"),
    }
    (result,) = chat.run(change(artifact_id, 1, inside))
    assert "inside itself" in str(result["text"])


def test_the_last_part_of_a_section_can_go_after_the_section(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat, f"{PLAN}\n\n## Rain")
    at = now(chat, artifact_id)
    for words, order in (("Soup", ["Bread", "Soup"]), ("Bread", ["Soup", "Bread"])):
        move = {"do": "move", "part": id_of(at, words), "after": id_of(at, "Food")}
        chat.run(change(artifact_id, now(chat, artifact_id).version, move))
        items = [p for p in now(chat, artifact_id).parts if p.kind == "item"]
        assert [DOCUMENTS.label(at, item.part_id) for item in items] == order


@pytest.mark.parametrize("text", ["  ", "[p-0123456789ab]"])
def test_text_that_says_nothing_never_empties_a_document(
    chat: ArtifactChat, text: str
) -> None:
    artifact_id = made_by(chat)
    for asked in (
        {"do": "write", "text": text},
        {"do": "add", "after": "last", "text": text},
    ):
        (result,) = chat.run(change(artifact_id, 1, asked))
        assert "says nothing" in str(result["text"])
    assert whole(now(chat, artifact_id)) == PLAN


@pytest.mark.parametrize(
    ("yours", "asked"),
    [
        (SetTitle("Picnic", "Our day"), {"title": "The day"}),
        (SetLook(1, replace(PLAIN, page="#ffeeee")), {"look": {"page": "#eeeeff"}}),
    ],
)
def test_a_title_and_a_color_you_changed_since_are_not_written_over(
    chat: ArtifactChat, yours: ArtifactEdit, asked: JsonObject
) -> None:
    artifact_id = made_by(chat)
    you_save(chat, artifact_id, yours)
    before = now(chat, artifact_id)
    (result,) = chat.run(change(artifact_id, 1, **asked))
    assert result["is_error"] is True and "since version 1" in str(result["text"])
    assert now(chat, artifact_id) == before
    # With what is there now read, what you ask for goes.
    (result,) = chat.run(change(artifact_id, 2, **asked))
    assert saved(result) == (artifact_id, 3)
    # What you left as it was can be changed at any time.
    (result,) = chat.run(change(artifact_id, 1, look={"text_size": 12}))
    assert saved(result) == (artifact_id, 4)


def test_an_item_put_before_another_is_as_deep_as_that_one(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat, "- Soup\n    - In a flask\n    - Hot\n- Cake")
    for number, (words, text) in enumerate((("Cake", "- Pie"), ("Hot", "- Red"))):
        there = id_of(now(chat, artifact_id), words)
        put = {"do": "add", "before": there, "text": text}
        chat.run(change(artifact_id, number + 1, put))
    after = whole(now(chat, artifact_id))
    assert after == "- Soup\n    - In a flask\n    - Red\n    - Hot\n- Pie\n- Cake"


def test_nothing_new_is_told_as_no_change(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    (result,) = chat.run(change(artifact_id, 1, title="Picnic"))
    assert result["text"] == "Nothing was changed. It already says that."
    assert now(chat, artifact_id).version == 1


def test_taking_off_a_color_a_row_does_not_have_says_how_it_stays_plain(
    chat: ArtifactChat,
) -> None:
    text = json.dumps(
        {
            "name": "Costs",
            "columns": [{"name": "What"}, {"name": "Amount", "type": "number"}],
            "rows": [{"What": "Rail", "Amount": 64}],
            "marks": [{"name": "High", "color": "red", "formula": "=[Amount]>50"}],
        }
    )
    (made,) = chat.run(call("make_artifact", type="sheet", title="Costs", text=text))
    artifact_id, _ = saved(made)
    row = next(p.part_id for p in now(chat, artifact_id).parts if p.kind == "row")
    plain: JsonObject = {"do": "write", "part": row, "text": '{"_mark": null}'}
    (result,) = chat.run(change(artifact_id, 1, plain))
    told = plain_text(result)
    assert told.startswith("Nothing was changed. It already says that.")
    assert '"_mark": "none" keeps the color of every mark off it.' in told
    (result,) = chat.run(change(artifact_id, 1, {**plain, "text": '{"_mark": "none"}'}))
    assert saved(result) == (artifact_id, 2)


def test_a_part_you_changed_since_is_not_written_over(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    at = now(chat, artifact_id)
    you_write(chat, artifact_id, "Soup", "Cold soup")
    food, soup = id_of(at, "Food"), id_of(at, "Soup")
    (result,) = chat.run(
        change(artifact_id, 1, {"do": "write", "part": food, "text": "## Food"})
    )
    text = str(result["text"])
    assert "Somebody changed this since version 1" in text and soup in text
    assert "Cold soup" in whole(now(chat, artifact_id))
    # Another part can still be changed, and the answer says what is new.
    meet = id_of(at, "We meet")
    (result,) = chat.run(
        change(artifact_id, 1, {"do": "write", "part": meet, "text": "At one."})
    )
    assert "Changed by somebody else since you read it:" in str(result["text"])
    assert "Cold soup" in str(result["text"])
    assert "At one." in whole(now(chat, artifact_id))


def test_a_section_you_took_a_part_out_of_is_not_written_over(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    at = now(chat, artifact_id)
    soup: JsonObject = {"do": "remove", "part": id_of(at, "Soup")}
    chat.run(change(artifact_id, 1, soup))
    food = {"do": "write", "part": id_of(at, "Food"), "text": "## Food\n\n- Soup"}
    (result,) = chat.run(change(artifact_id, 1, food))
    assert "Somebody changed this since version 1" in str(result["text"])
    assert "Soup" not in whole(now(chat, artifact_id))


def test_a_version_that_never_was_is_told(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    (result,) = chat.run(change(artifact_id, 7, title="Mine"))
    assert "There is no version 7. The newest is 1." in str(result["text"])


# --- what code finds wrong


def test_after_two_rounds_of_mending_the_model_is_told_to_stop(
    chat: ArtifactChat,
) -> None:
    broken = "```chart\ntype: pie\nSat, 3\n```"
    title = iter(["B", "C", "D"])

    def rename(told: str) -> Any:
        found = re.search(r"a-[0-9a-f]{12}.*version (\d+)", told)
        assert found is not None
        return change(found[0][:14], int(found[1]), title=next(title))

    results = chat.run(make(broken), rename, rename, rename)
    texts = [str(each["text"]) for each in results]
    assert all("can't be drawn" in text for text in texts)
    mend = ["Put these right with change_artifact." in text for text in texts]
    assert mend == [True, True, False, False]
    assert "Tell the user which of them are left." in texts[2]


# --- a kill between the save and its result


def killed_in(chat: ArtifactChat, asked: Any, meanwhile: Any = None) -> JsonObject:
    """Kill the process as the call has saved, start again, and give its result."""
    world = chat.world
    store: Any = DiesOnce(world.store)
    chat.loop.artifacts = ArtifactParts(
        store,
        world.library,
        world.comments,
        FORMS,
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    with pytest.raises(Killed):
        chat.run(asked)
    if meanwhile is not None:
        meanwhile()
    chat.loop.running.end(SESSION)
    chat.carry_on(asked)
    return chat.results()[-1]


def test_a_document_made_before_a_kill_is_made_once(chat: ArtifactChat) -> None:
    result = killed_in(chat, make(PLAN))
    heads = asyncio.run(chat.world.library.all(True))
    assert not isinstance(heads, Failure)
    assert [head.artifact_id for head in heads] == [saved(result)[0]]
    assert result["is_error"] is False


def test_a_change_saved_before_a_kill_is_told_as_saved(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    asked = change(
        artifact_id,
        1,
        {"do": "replace", "old": "at noon", "new": "at one"},
        {"do": "add", "after": "last", "text": "- Cake"},
        title="Supper",
    )
    result = killed_in(
        chat, asked, lambda: you_write(chat, artifact_id, "Soup", "Cold soup")
    )
    assert result["artifact"] == {
        "id": artifact_id,
        "version": 2,
        "what": "changed",
        "type": "document",
    }
    at = now(chat, artifact_id)
    assert at.version == 3
    assert whole(at).count("Cake") == 1 and "Cold soup" in whole(at)


# --- which runs have the tools


def test_the_schemas_use_only_what_the_argument_check_reads() -> None:
    for entry in artifact_entries(FORMS):
        assert unsupported(entry.spec.arguments_schema) == ()


def test_a_rehearsal_reads_and_finds_but_saves_nothing() -> None:
    listed = rehearsal_tools(artifact_entries(FORMS))
    assert [e.spec.name for e in listed] == ["find_artifacts", "read_artifact"]


def test_a_save_is_no_look_at_anything_for_a_job_s_check() -> None:
    assert {"make_artifact", "change_artifact"} <= LOOKS_NOTHING_UP
    assert "read_artifact" not in LOOKS_NOTHING_UP


def test_a_child_and_a_run_with_no_types_have_none(chat: ArtifactChat) -> None:
    assert child_spec(chat.spec, BRIEF).artifact_types == ()
    plain = replace(chat, spec=SPEC)
    (result,) = plain.run(make(PLAN))
    assert result["harness"] == "unknown_tool"


def test_the_config_id_follows_what_the_model_is_told(chat: ArtifactChat) -> None:
    assert chat.spec.config_id != SPEC.config_id
    assert chat.spec.portable_config_id == SPEC.portable_config_id


def test_a_tool_of_the_same_name_is_refused() -> None:
    entries = artifact_entries(FORMS)
    with pytest.raises(ValueError, match="rename the tool"):
        with_artifacts(entries[:1], entries)
