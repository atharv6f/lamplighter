"""Checks the input of an inbox call, so every inbox refuses the same things."""

from lamplighter.ports.attached_file import (
    MOST_FILE_NAME,
    MOST_MESSAGE_FILES,
    AttachedFile,
)
from lamplighter.ports.blob_check import check_handle
from lamplighter.ports.blob_store import BlobHandle
from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.inbound import (
    HANDED_CHANNEL,
    JOBS_CHANNEL,
    MOST_MESSAGE_IMAGES,
    Inbound,
    SavedProof,
)
from lamplighter.ports.json_text import saved_size
from lamplighter.ports.sent_link import MOST_MESSAGE_LINKS
from lamplighter.ports.value_rules import (
    is_channel,
    is_id,
    is_native_text,
    is_time_text,
)


def check_accept(
    inbound: Inbound, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for a message no inbox may accept, or None."""
    problem = _inbound_problem(inbound) or _kind_problem(inbound)
    if problem is not None:
        return invalid(problem, source)
    files = (handle for sent in inbound.files for handle in _handles(sent.file))
    for handle in (*(image.handle for image in inbound.images), *files):
        refused = check_handle(handle, source)
        if refused is not None:
            return refused
    try:
        size = saved_size(inbound)
    except ValueError:
        return invalid("The message cannot be saved as JSON.", source)
    if size > max_record_bytes:
        return Failure(
            kind="too_large",
            effect="none",
            message=f"The message is over {max_record_bytes} bytes.",
            source=source,
        )
    return None


def check_mark_routed(session_id: str, seq: int, source: str) -> Failure | None:
    """Give the Failure for a routing no inbox may accept, or None."""
    if not is_id(session_id):
        return invalid("The session id breaks the id rule.", source)
    if seq < 1:
        return invalid("seq must be 1 or more.", source)
    return None


def unknown_inbox_row(inbox_id: int, source: str) -> Failure:
    """Build the failure for an inbox id the inbox never gave out."""
    return invalid(f"No inbox row has the id {inbox_id}.", source)


def _inbound_problem(inbound: Inbound) -> str | None:
    if not is_channel(inbound.channel):
        return "The channel breaks the channel rule."
    texts = (inbound.native_id, inbound.conversation, inbound.sender.id)
    if not all(is_native_text(text) for text in texts):
        return "native_id, conversation and the sender's id must be 1 to 256 long."
    if not (is_time_text(inbound.sent_at) and is_time_text(inbound.received_at)):
        return "sent_at and received_at must be times in the saved form."
    if inbound.reply_to is not None and not is_native_text(inbound.reply_to):
        return "reply_to must be 1 to 256 long."
    if inbound.repair is not None and (
        inbound.channel != JOBS_CHANNEL
        or inbound.repair.attempt < 1
        or inbound.repair.verdict_seq < 1
    ):
        return "Only a job's brief repairs, and its attempt and seq are 1 or more."
    if inbound.follow_up is not None and (
        inbound.channel != JOBS_CHANNEL
        or not inbound.follow_up.asks
        or min(inbound.follow_up.asks) < 1
    ):
        return "Only the jobs channel names changes put aside, by a seq of 1 or more."
    is_handed = inbound.channel == HANDED_CHANNEL and inbound.kind == "message"
    if is_handed != (inbound.handed is not None):
        return "A message on the handed channel, and only one, hands a call over."
    if inbound.v < 1:
        return "v must be 1 or more."
    return None


def _kind_problem(inbound: Inbound) -> str | None:
    is_command = inbound.kind == "command"
    if is_command != (inbound.command is not None):
        return "A command, and only a command, names its command."
    if inbound.command is not None and not is_native_text(inbound.command):
        return "A command's name must be 1 to 256 long."
    is_answer = inbound.kind == "approval_answer"
    has_both = inbound.approval_id is not None and inbound.answer is not None
    has_either = inbound.approval_id is not None or inbound.answer is not None
    if is_answer and not has_both:
        return "An approval answer has an approval id and an answer."
    if not is_answer and has_either:
        return "Only an approval answer has an approval id or an answer."
    if inbound.approval_id is not None and not is_native_text(inbound.approval_id):
        return "An approval id must be 1 to 256 long."
    return _answer_problem(inbound)


def _answer_problem(inbound: Inbound) -> str | None:
    if inbound.changes and inbound.answer != "yes":
        return "Only a yes to a question changes its calls."
    if inbound.unexpected and inbound.answer != "no":
        return "Only a no to a question says it was unexpected."
    if inbound.proof is not None and inbound.answer != "yes":
        return "Only a yes to a question carries a proof."
    if inbound.proof is not None and (problem := proof_problem(inbound.proof)):
        return problem
    return _message_problem(inbound)


def _message_problem(inbound: Inbound) -> str | None:
    if inbound.skill is not None and (
        inbound.kind != "message" or not is_native_text(inbound.skill)
    ):
        return "Only a message names a skill, 1 to 256 long."
    if inbound.about is not None and (
        inbound.kind != "message" or not is_native_text(inbound.about.id)
    ):
        return "Only a message is about a thing, whose id is 1 to 256 long."
    if inbound.on_this_mac and inbound.kind != "message":
        return "Only a message can ask to stay on this Mac."
    if inbound.replaces is not None and (
        inbound.kind != "message" or not is_native_text(inbound.replaces)
    ):
        return "Only a message replaces another, whose id is 1 to 256 long."
    if inbound.answers is not None and (
        inbound.kind != "message" or not is_native_text(inbound.answers)
    ):
        return "Only a message answers a choice, whose id is 1 to 256 long."
    if inbound.picked and inbound.answers is None:
        return "Only a message that answers a choice picks answers."
    if inbound.how is not None and inbound.kind != "message":
        return "Only a message says how it is answered."
    return _links_problem(inbound) or _images_problem(inbound)


def _links_problem(inbound: Inbound) -> str | None:
    if (inbound.links or inbound.newer) and inbound.kind != "message":
        return "Only a message links things."
    if len(inbound.links) > MOST_MESSAGE_LINKS:
        return f"A message links at most {MOST_MESSAGE_LINKS} things."
    return None


def _handles(file: AttachedFile) -> tuple[BlobHandle, ...]:
    pictures = (picture.image.handle for picture in file.pictures)
    return (file.original, file.text, *pictures)


def _images_problem(inbound: Inbound) -> str | None:
    if (inbound.images or inbound.files) and inbound.kind != "message":
        return "Only a message has images or files."
    if len(inbound.files) > MOST_MESSAGE_FILES:
        return f"A message has at most {MOST_MESSAGE_FILES} files."
    if any(not 1 <= len(sent.file.name) <= MOST_FILE_NAME for sent in inbound.files):
        return f"A file's name must be 1 to {MOST_FILE_NAME} long."
    pages = sum(sent.pictured for sent in inbound.files)
    if len(inbound.images) + pages > MOST_MESSAGE_IMAGES:
        return f"A message has at most {MOST_MESSAGE_IMAGES} images."
    if any(image.width < 1 or image.height < 1 for image in inbound.images):
        return "An image is at least 1 pixel wide and high."
    return None


# What macOS can ask for before a yes counts.
_PRESENCE_BY = ("touch_id", "mac_password")


def proof_problem(proof: SavedProof) -> str | None:
    """Give what is wrong with a saved proof, or None when it fits its kind."""
    signed = (proof.key, proof.signature, proof.signed_text)
    if proof.kind == "presence":
        if proof.by not in _PRESENCE_BY or signed != (None, None, None):
            return "A presence proof names what macOS asked for, and nothing else."
        return None
    if proof.kind == "signature":
        # Empty or missing parts could never be checked again; the record's
        # size limit bounds how long they are.
        if proof.by is not None or not all(signed):
            return "A signature proof names its key, the signature and the text signed."
        return None
    if proof.kind != "code" or proof.by is not None or signed != (None, None, None):
        return "A code proof carries nothing but its kind."
    return None
