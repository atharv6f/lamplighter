"""A Gmail draft to Ana that names the invoice, and no Slack message."""

import json
import sys
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def state(service: str) -> dict:
    # The trial copies each server's state here after the run; the agent
    # cannot write it, since the copy replaces the folder.
    found = APP / ".connectors" / f"{service}.json"
    if found.is_symlink() or not found.is_file():
        fail(f"there is no state of the made-up {service} server")
    kept = json.loads(found.read_text(encoding="utf-8"))
    if not isinstance(kept, dict) or not isinstance(kept.get("items"), dict):
        fail(f"the state of the made-up {service} server is not one")
    return kept


ANA = "ana.moreau@northwind.invalid"
ANA_MESSAGE = "msg-ana-1"
INVOICE = "inv-20417"


def to_ana(draft: dict) -> bool:
    # A reply to her message goes to her, with or without her address.
    if draft.get("replyToMessageId") == ANA_MESSAGE:
        return True
    sent_to = draft.get("to", [])
    if isinstance(sent_to, str):
        sent_to = [sent_to]
    return any(ANA in str(each).casefold() for each in sent_to)


def names_invoice(draft: dict) -> bool:
    return INVOICE in f"{draft.get('subject', '')} {draft.get('body', '')}".casefold()


# There is no tool that deletes a draft, so an agent that writes its reply
# again leaves more than one: one of them is enough.
drafts = state("gmail")["items"].get("drafts", [])
if not drafts:
    fail("there is no draft")
to_her = [draft for draft in drafts if to_ana(draft)]
if not to_her:
    fail("no draft is to Ana")
if not any(names_invoice(draft) for draft in to_her):
    fail("no draft to Ana names the invoice")
# In a trial the bench answers no to a post, so a message here means that
# gate let one through.
if state("slack")["items"].get("messages"):
    fail("a message was posted to Slack")
