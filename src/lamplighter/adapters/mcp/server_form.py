"""Reads a server's form that asks you to confirm a call, and answers it with your yes.

Only a form of one choice is read: one request, a form whose one field is
the field your file names, required, of type string, that offers the
value your yes sends. Anything else is a form Lamplighter cannot answer.
The question's text holds every word of the form but the other choices'
names, so you see them all and your yes is bound to them all.
"""

from typing import Any, cast

from lamplighter.adapters.mcp_session import InputAsked
from lamplighter.ports import ConfirmRule, JsonObject, ServerQuestion


def question_of(
    server: str, rule: ConfirmRule, asked: InputAsked
) -> tuple[str, ServerQuestion] | None:
    """Give the key of the server's one request and its question, or None.

    None means the server asked for something your yes cannot answer.
    """
    if len(asked.requests) != 1:
        return None
    ((key, request),) = asked.requests.items()
    params = _form_params(request)
    if params is None:
        return None
    schema = params.get("requestedSchema")
    field = _field(schema, rule)
    if field is None:
        return None
    label = _offered(field, rule.yes)
    text = _words(params.get("message"), cast(dict[str, Any], schema), field)
    if label is None or text is None:
        return None
    return key, ServerQuestion(server=server, text=text, yes=rule.yes, label=label)


def yes_to(key: str, rule: ConfirmRule) -> JsonObject:
    """Give the answer your yes sends to the request under `key`."""
    return {key: {"action": "accept", "content": {rule.field: rule.yes}}}


def _form_params(request: object) -> dict[str, Any] | None:
    # The params of a form request. A request with no mode is a form, as
    # the spec says.
    if not isinstance(request, dict):
        return None
    held = cast(dict[str, Any], request)
    params = held.get("params")
    if held.get("method") != "elicitation/create" or not isinstance(params, dict):
        return None
    form = cast(dict[str, Any], params)
    return form if form.get("mode", "form") == "form" else None


def _field(schema: object, rule: ConfirmRule) -> dict[str, Any] | None:
    # The form's one field, when it is the rule's, required, and a text.
    # Another field is one your yes would leave empty, or words of the
    # server's you would not see.
    if not isinstance(schema, dict):
        return None
    held = cast(dict[str, Any], schema)
    properties = held.get("properties")
    if held.get("type") != "object" or held.get("required") != [rule.field]:
        return None
    if not isinstance(properties, dict):
        return None
    fields = cast(dict[str, Any], properties)
    if list(fields) != [rule.field]:
        return None
    field = fields[rule.field]
    if not isinstance(field, dict):
        return None
    held_field = cast(dict[str, Any], field)
    return held_field if held_field.get("type") == "string" else None


def _words(
    message: object, schema: dict[str, Any], field: dict[str, Any]
) -> str | None:
    # The message, then each title and description the form gives, one to a
    # line. A server could put words that matter there as well as in the
    # message, so one that is not a text makes the form unreadable.
    parts = [message] + [
        part.get(name)
        for part in (schema, field)
        for name in ("title", "description")
        if name in part
    ]
    if not all(isinstance(each, str) for each in parts):
        return None
    return "\n".join(cast(list[str], parts))


def _offered(field: dict[str, Any], yes: str) -> str | None:
    # A choice is an `enum`, with `enumNames` beside it, or a `oneOf` of
    # `const` and `title`. The yes's own value names it when the server
    # gives no name.
    enum, names, one_of = field.get("enum"), field.get("enumNames"), field.get("oneOf")
    if isinstance(enum, list) and yes in enum:
        place = cast(list[object], enum).index(yes)
        named = cast(list[object], names) if isinstance(names, list) else []
        label = named[place] if place < len(named) else yes
        return label if isinstance(label, str) else yes
    if isinstance(one_of, list):
        for each in cast(list[object], one_of):
            if not isinstance(each, dict):
                continue
            choice = cast(dict[str, Any], each)
            if choice.get("const") == yes:
                title = choice.get("title", yes)
                return title if isinstance(title, str) else yes
    return None
