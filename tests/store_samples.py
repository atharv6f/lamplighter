"""Made-up records for the store tests: actions, results and inbound messages."""

import dataclasses

from lamplighter.ports import (
    Action,
    AttachedFile,
    BlobHandle,
    EffectResult,
    ImagePart,
    Inbound,
    Outcome,
    PagePicture,
    PageStart,
    Sender,
    SentFile,
    effect_key,
)


def action(
    session_id: str = "sess-a",
    reply_seq: int = 41,
    call_index: int = 0,
    attempt: int = 0,
) -> Action:
    """A made-up write of a file, keyed by where its call sits."""
    return Action(
        session_id=session_id,
        reply_seq=reply_seq,
        call_index=call_index,
        attempt=attempt,
        tool="write_file",
        args={"path": "notes.txt", "text": "tea", "ratio": 0.5},
        action_class="reversible_write",
        target="file:notes.txt",
        effect_key=effect_key(session_id, reply_seq, call_index, attempt),
        action_hash="a" * 64,
        outward=False,
        seen_by_others=False,
    )


def other_args(made: Action) -> Action:
    return dataclasses.replace(made, args={"path": "notes.txt", "text": "coffee"})


PROBE = {"kind": "file_hash", "v": 1, "path": "notes.txt", "sha256": "b" * 64}
UNDO_BEFORE = {"kind": "restore_file", "v": 1, "blob": "c" * 64}
UNDO_AFTER = {"kind": "restore_file", "v": 1, "blob": "d" * 64}

DONE = EffectResult(outcome="done", output={"bytes": 3})
FAILED = EffectResult(outcome="failed", output={"error": "the folder is read-only"})
TIMED_OUT = EffectResult(outcome="unknown", output={"reason": "timed out after 30 s"})
DONE_WITH_UNDO = EffectResult(
    outcome="done", output={"bytes": 3}, undo=UNDO_AFTER, external_id="file-7"
)

HAPPENED = Outcome(happened=True, settled_by="probe", evidence={"sha256": "e" * 64})
DID_NOT_HAPPEN = Outcome(happened=False, settled_by="user", evidence={"answer": "no"})


PHOTO = ImagePart(BlobHandle("9" * 64, 1_204, "image/jpeg"), 1_120, 840)


REPORT = SentFile(
    AttachedFile(
        "tea.pdf",
        "pdf",
        BlobHandle("8" * 64, 9_100, "application/pdf"),
        BlobHandle("7" * 64, 21, "text/plain; charset=utf-8"),
        21,
        2,
        (PageStart(1, 0),),
        (PagePicture(2, PHOTO),),
    ),
    "[Page 1]\nGreen tea\n\n",
    1,
)


def with_photo(native_id: str = "8812") -> Inbound:
    """A made-up message with a photo and a PDF, asking about them."""
    return dataclasses.replace(
        inbound(native_id), text="What does this say?", images=(PHOTO,), files=(REPORT,)
    )


def inbound(native_id: str = "8812", channel: str = "telegram") -> Inbound:
    """A made-up message from a phone, asking about a list."""
    return Inbound(
        channel=channel,
        native_id=native_id,
        conversation="chat-1",
        sender=Sender(id="user-1", verified=True),
        kind="message",
        text="What is on my shopping list?",
        sent_at="2026-11-26T07:35:10.000Z",
        received_at="2026-11-26T07:35:12.345Z",
    )
