"""The words of the comments: what their helpers read, and what code answers for them.

A test pins each one, so a change to a sentence is a change someone meant.
"""

from collections.abc import Sequence

CHANGE = "change"
CHANGE_DESCRIPTION = "Puts a new text in place of the part the comment is on."
CHANGE_TEXT = "The whole new text of the part. An empty text takes the part out."
KEPT = "Kept."
# Measured with a model on this Mac: it raised all prices, then sent one more text for
# one row, and told of both.
KEPT_INSTEAD = (
    "Kept, in place of the text you sent before. Only this one is put in, so it has to"
    " hold all that you change."
)
ALREADY_SO = (
    "Nothing is changed: that is how it reads already. An empty text takes the part"
    " out."
)
PART_OUT = "Kept. That part is taken out."

NO_MODEL = "No model can answer now. Reply to try again."
TOO_LONG = (
    "This is too long to change in one go. Comment on one part of it, or ask in"
    " the chat."
)
CANNOT_CHANGE = "I can't work on this kind of thing yet."
NOTHING_THERE = "There is nothing in it to change yet."
PART_GONE = "That part is gone."
PART_TAKEN_OUT = "That part is gone. Undo brings it back."
KEPT_CHANGING = "This part kept changing while I worked on it. Reply to try again."
NOT_TAKEN = "This change couldn't be put in. Reply to try again."
NOTHING_TO_CHANGE = "Nothing to change."
NOTHING_WAS_CHANGED = "Nothing was changed. Reply to try again."


def comment_system(kind: str) -> str:
    """Tell a helper what it works on and how. `kind` is a type of artifact."""
    return (
        f"You work on a {kind} together with one person. They left a comment on it,"
        " mostly on one part. Other comments may be worked on at the same time by"
        " others, so stay with yours. If they want a change, call change with the"
        " whole new text of that part, then say in one short line what you did. If"
        " they only ask something, answer it in one or two sentences and change"
        " nothing. When it isn't clear what they want, make a good guess: they can"
        " undo a change with one press. Only when you need a fact that you don't"
        " have, ask for it and change nothing. You can't look anything up. If a"
        " comment needs that, say so and change nothing."
    )


def shown_whole(kind: str, title: str, text: str) -> str:
    """Give a whole artifact as a helper is shown it."""
    return f'The {kind} "{title}":\n\n{text}'


def shown_near(kind: str, title: str, text: str) -> str:
    """Give the parts around a comment's, of an artifact too long to show whole."""
    return f'A piece of the {kind} "{title}", which is longer:\n\n{text}'


def on_part(label: str, text: str) -> str:
    """Say which part the comment is on. `label` names it, such as its heading."""
    under = f' ("{label}")' if label else ""
    return f"The comment is on this part of it{under}:\n\n{text}"


ON_ALL = "The comment is on all of it."


def on_words(words: str) -> str:
    """Say which words of the part the person marked."""
    return f'They marked these words in it: "{words}"'


def on_thing(at: str, words: str) -> str:
    """Say which one thing in a page the person pressed.

    `at` is where it stands, as a CSS selector, and `words` what it says.
    """
    says = f'It says: "{words}"' if words else "It has no words."
    return (
        f"They mean one thing in it, the one at `{at}`. {says}\n"
        "A change is still the whole page written anew, and not this thing alone."
    )


COMMENT_NEXT = "Their comment:"
REPLY_NEXT = "Their reply to you:"
AGAIN_NEXT = (
    "The part was changed while you worked, so your change was not put in. Above is"
    " how it reads now. Work on the comment again:"
)


# A model that wants a part gone guesses at how, and each guess is another wait.
HOW_IT_GOES = "Only if they asked for this part to go, send an empty text."


def problems_text(problems: Sequence[str]) -> str:
    """Tell a helper why its text can't be put in."""
    return "\n".join(("That can't be put in.", *problems))


# More would fill the answer to a whole table.
MOST_LOST_NAMED = 20


def others_lost(names: str, more: int) -> str:
    """Tell a helper that its text leaves out parts the comment isn't on.

    `names` lists them, and `more` is how many there are besides those.
    """
    rest = [f"And {more} more."] if more else []
    return "\n".join(
        (
            "Nothing is changed yet. With your text these would be gone, or have"
            " other words:",
            names,
            *rest,
            "The text has to hold everything that stays, as it was, and not only what"
            " is new. Call change again with all of it. Only if they asked for this,"
            " send the same text again.",
        )
    )


def kept_with_faults(faults: Sequence[str]) -> str:
    """Tell a helper what its change would leave wrong."""
    return "\n".join(
        ("Kept, but this is wrong now. Call change again to put it right.", *faults)
    )


def kept_with_remarks(kept: str, remarks: Sequence[str]) -> str:
    """Tell a helper what its change leaves open on a board.

    `kept` is what it is told when nothing is open.
    Measured with a model on this Mac: told to put it right, it wrote answers on
    arrows, or added boxes, that nobody had asked for.
    """
    return "\n".join(
        (
            f"{kept} This is open now:",
            *remarks,
            "If your own change forgot it, call change again. If it needs something"
            " they didn't say, leave it and tell them.",
        )
    )


# A reply that comes with no change goes back once with this, since a small model
# may say that it made one, or write the new text to the person instead.
NOTHING_CHANGED_YET = (
    "Nothing is changed yet. If they want a change, call change now, with the whole"
    " new text in the call and not in your reply. If they only asked something, if you"
    " need a fact from them, or if it can't be done, change nothing."
)


def changed_a(word: str | None) -> str:
    """Say that a part was changed, by its plain word, such as `paragraph`."""
    if word is None:
        return "Changed it."
    article = "an" if word[0] in "aeiou" else "a"
    return f"Changed {article} {word}."
