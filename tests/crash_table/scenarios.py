"""The crash table's scenarios: one tool call of each class it has a tool for.

Every such class is allowed, asked and answered yes, and asked and never
answered. A change also lies once: it acts, then says it cannot tell
whether it did. A read has no lie, since a read never applies.
"""

from lamplighter.ports import ActionClass, JsonObject
from tests.crash_table.world import ClassScenario

# The made-up tool of each class, with its arguments.
TOOLS: dict[ActionClass, tuple[str, JsonObject]] = {
    "read": ("note", {"n": 1}),
    "reversible_write": ("put", {"name": "tea", "text": "mint"}),
    "irreversible": ("launch", {"what": "rocket"}),
}
# The made-up world has no tool of these classes yet. Each leaves the
# table when its tool comes, and the reached check holds the rest to it.
NO_TOOL_YET: frozenset[ActionClass] = frozenset({"compensable", "external_message"})
VARIANTS = ("allowed", "asked, yes", "asked, no answer", "lies")

SCENARIOS: tuple[ClassScenario, ...] = tuple(
    ClassScenario(action_class, tool, arguments, variant)
    for action_class, (tool, arguments) in TOOLS.items()
    for variant in VARIANTS
    if not (action_class == "read" and variant == "lies")
)
