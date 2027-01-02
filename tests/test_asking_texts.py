"""The sentences a model reads about asking you and handing over, word for word.

Change one only together with its text here: the words were tried on a local
model, and a changed one needs a new try.
"""

from typing import cast

from lamplighter.core import asking, asking_checks, asking_tools
from lamplighter.core import harness_texts as texts
from lamplighter.ports import ToolSpec


def test_the_rule_and_the_two_tools_are_pinned() -> None:
    assert texts.ASKING_RULE == (
        "Do what the user asks, with your tools, and nothing beside it. Look up the"
        " details you need. Don't ask for what you can look up, nor for a small thing"
        " the user can change later, such as a title or a length: pick one. If a"
        " detail is still missing, only the user knows it, and a wrong guess would"
        " matter, do the part that's certain and ask for that one thing with ask_you."
        " When others will see it, a wrong guess about what it says, when it is, or"
        " which person or channel gets it always matters: if they named nobody and no"
        " channel, ask which, also when you found a likely one. If their words fit"
        " two jobs, skills or other things of theirs, ask which one, also when one"
        " seems likelier. Never ask whether you should do something: a change that"
        " needs the user's yes asks for it by itself. Only the user pays, buys,"
        " orders, signs, signs in, types a password or closes an account. For those"
        " ask nothing: call hand_over at once with what you know. When the user only"
        " asks something, answer it, with no offer after it. Before you say you don't"
        " know, look in your memory, their jobs, the files, their mail and their"
        " apps. After a change, end with one or two short sentences that say only"
        " what the tools' answers say has happened."
    )
    assert asking.ASK_YOU_SPEC.description == (
        "Ask the user one question, with two or three ready answers to press. They"
        " can also type their own. Only for a thing that only they know, that you"
        " can't look up, and where a wrong guess would matter. Your turn ends with"
        " it, so do the part that's certain first."
    )
    assert asking.HAND_OVER_SPEC.description == (
        "Give the user something that only they can finish, such as a payment, an"
        " order or a form to sign. They get a button that opens the right page."
    )


def test_what_decides_their_fields_is_pinned() -> None:
    assert _said_of(asking.ASK_YOU_SPEC, "after_the_answer") == (
        "you_do_it: you go on with your tools. user_pays_signs_or_signs_in: what"
        " is left is a payment, an order, a signature or a sign-in."
    )
    assert _said_of(asking.HAND_OVER_SPEC, "address") == (
        "The whole https address, only one the user typed or a page or a search"
        " gave you. Never make one up."
    )
    assert _said_of(asking.HAND_OVER_SPEC, "search") == (
        "Words for a web search, when you have no such address."
    )


def _said_of(tool: ToolSpec, field: str) -> object:
    fields = cast(dict[str, dict[str, object]], tool.arguments_schema["properties"])
    return fields[field]["description"]


def test_what_turns_a_call_or_a_reply_back_is_pinned() -> None:
    assert texts.after_question("wait") == (
        "wait was not run: your question to the user came first, and your"
        " turn ended with it."
    )
    assert texts.wrong_day("wait", "Made up.") == (
        "wait was not run: Made up. Make the call again with the right day."
        " If the day is right as it is, send the same call again."
    )
    assert texts.wrong_day_said("Made up.") == (
        "It names a day that looks wrong. Made up."
    )
    assert asking_checks.ASKS_LEAVE == (
        "It asks for leave. Do what the user asked with your tools: a"
        " change that needs their yes asks for it by itself."
    )
    assert asking_checks.THEY_FINISH_IT == (
        "If only the user can finish this, call hand_over with what you know,"
        " and leave out what you don't. If you can do it once you have the"
        " answer, ask again."
    )
    assert asking_checks.STILL_THEIRS == (
        "If this is about what only the user can finish, they choose it there:"
        " call hand_over now with the words you have. If it's about something"
        " else, ask again."
    )
    assert asking_checks.SEARCH_FIRST == (
        "A web search may find the page. Call web_search with what they said, and"
        " ask only if more than one of what it finds could be meant, or none."
    )
    assert asking_checks.FIRST_VERSION == (
        "The user can change all of it later. Make a first version with what you"
        " know, and say what you assumed. If it would be no use without the"
        " answer, ask again."
    )
    assert asking_checks.NO_ADDRESS == "Give an address, or words for a search."
    assert asking_checks.NOT_A_GIVEN_ADDRESS == (
        "The address must start with https:// and be one the user typed,"
        " or one that a page or a search gave you, letter by letter. Send"
        " it again with words for a web search in search, and no address."
    )
    assert asking_checks.JUMPING_SEARCH == (
        "A backslash, and a word that starts or ends with !, make the search"
        " site open another page. Send the search again without them."
    )
    assert asking_checks.PRIVATE_SEARCH == (
        "The search words hold a private detail, and the search site would"
        " get it. Send it again without that detail."
    )
    assert asking_tools.ASKED_NOTED == (
        "Asked. Your turn ends here, and their answer is their next message."
    )
    assert asking_tools.HANDED_NOTED == (
        "The user has it, with a button that opens it. It isn't done: only"
        " they can finish it. Say so in your closing words."
    )
    assert asking_tools.NOT_ASKED == ("Not asked.")
