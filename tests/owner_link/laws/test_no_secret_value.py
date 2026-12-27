"""No call's params, result or stream message has a field that could hold a secret."""

import types
from typing import get_args, get_origin, get_type_hints

from lamplighter.ports import owner_records
from tests.owner_link.laws.test_marked_text import records_in

# Words a field holding a secret would be named by.
SECRET_WORDS = ("secret", "token", "password", "credential", "key", "value")
# The text fields so named that hold nothing secret, each read: an id of
# an enrolled key, a public key, or a count. Any other is a fault, so a
# new field named like a secret needs a look, and a line here.
NOT_SECRET = {
    "SignatureProof.key": "the enrolled key's id",
    "Question.answered_key": "the id of the key that signed",
    "SigningKey.public_key": "the public half, in base64",
    "Enrolment.key": "the id of the key it is for",
    "KeyOfferParams.public_key": "the public half the app made, in base64",
    "OfferedConnector.keys_of": "the ids of accounts whose client may be used",
    "ModelProvider.key_page": "the web page where a key is made",
}


def every_record() -> set[type]:
    """Give every record a client sends or reads, and every record within them."""
    todo: list[type] = [row.params for row in owner_records.CALLS.values()]
    todo += [row.returns for row in owner_records.CALLS.values()]
    todo += owner_records.MESSAGES.values()
    seen: set[type] = set()
    while todo:
        record = todo.pop()
        if record not in seen:
            seen.add(record)
            todo += [
                r for hint in get_type_hints(record).values() for r in records_in(hint)
            ]
    return seen


def _bare(hint: object) -> object:
    # The type within an option or a list.
    while get_origin(hint) in (types.UnionType, tuple):
        hint = get_args(hint)[0]
    return hint


def text_fields_named_like_a_secret() -> set[str]:
    """Give each text field, as `Record.field`, whose name holds a secret's word."""
    return {
        f"{record.__name__}.{name}"
        for record in every_record()
        for name, hint in get_type_hints(record).items()
        if _bare(hint) is str and any(word in name for word in SECRET_WORDS)
    }


def test_no_text_field_is_named_like_a_secret_but_the_public_ones() -> None:
    assert text_fields_named_like_a_secret() == set(NOT_SECRET)


def test_a_secret_is_its_name_and_what_is_known_of_it() -> None:
    fields = get_type_hints(owner_records.Secret)
    assert list(fields) == ["name", "set", "works", "checked_at"]


def test_the_secrets_calls_take_and_give_no_value() -> None:
    calls = [row for row in owner_records.CALLS.values() if row.capability == "secrets"]
    assert {row.name for row in calls} == {"secret.list", "secret.took", "secret.scan"}
    for row in calls:
        params = set(get_type_hints(row.params)) - {"request_id", "confirm"}
        assert params <= {"name"}, row.name
