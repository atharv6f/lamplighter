"""The crash table's scenarios: one tool call of each class, under each variant.

Every class is allowed, but for what others will see, asked and answered
yes, asked and never answered, and asked and answered yes after the question
closed. A change also lies once: it acts, then says it cannot tell whether it
did. A read has no lie, since a read never applies, and a lie others will see
is told after your yes. A booking is also undone after, by the one call its
result named, as a connector's change is. One change is first only claimed,
so the reply goes back to the model, which then makes it.
"""

from lamplighter.ports import ActionClass, JsonObject
from tests.crash_table.world import ClassScenario

# The made-up tool of each class, with its arguments.
TOOLS: dict[ActionClass, tuple[str, JsonObject]] = {
    "read": ("note", {"n": 1}),
    "reversible_write": ("put", {"name": "tea", "text": "mint"}),
    "compensable": ("book", {"slot": "noon"}),
    "irreversible": ("launch", {"what": "rocket"}),
    "external_message": ("post", {"to": "ana", "text": "Hi."}),
}
VARIANTS = ("allowed", "asked, yes", "asked, no answer", "asked, late yes", "lies")

SCENARIOS: tuple[ClassScenario, ...] = tuple(
    ClassScenario(action_class, tool, arguments, variant)
    for action_class, (tool, arguments) in TOOLS.items()
    for variant in VARIANTS
    if (action_class, variant)
    not in (("read", "lies"), ("external_message", "allowed"))
) + (
    ClassScenario("compensable", "book", TOOLS["compensable"][1], "undone after"),
    ClassScenario(
        "reversible_write", "put", TOOLS["reversible_write"][1], "claimed first"
    ),
)
