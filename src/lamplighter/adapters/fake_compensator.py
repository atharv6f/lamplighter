"""A log of undo calls and the answer a test gave. A Compensator for tests."""

from collections.abc import Mapping, Sequence

from lamplighter.ports import Compensated, Failure, JsonObject

_SOURCE = "Compensator/fake"


class FakeCompensator:
    """Answers every recipe of an approved tool with `answer`. Satisfies Compensator.

    `approved` names the tools of each server that may be called. A recipe
    of any other is refused before anything is logged, as a server no
    longer approved is. `calls` holds each recipe that was sent, in order:
    one answered by a failure that says nothing was sent is not in it.
    """

    def __init__(
        self,
        approved: Mapping[str, Sequence[str]],
        answer: Compensated | Failure | None = None,
    ) -> None:
        """Approve these tools, and answer each call with `answer`, or a plain yes."""
        self._approved = {
            server: frozenset(tools) for server, tools in approved.items()
        }
        self.answer = answer or Compensated(is_error=False, text="Made up: put back.")
        self.calls: list[JsonObject] = []

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Log the recipe of an approved tool and give the answer, or refuse it."""
        server, tool = recipe.get("server"), recipe.get("tool")
        if (
            recipe.get("kind") != "compensate"
            or not isinstance(server, str)
            or not isinstance(tool, str)
            or not isinstance(recipe.get("arguments"), dict)
        ):
            raise ValueError("not a compensate recipe")
        if tool not in self._approved.get(server, ()):
            return Failure(
                "denied",
                "none",
                f"The undo needs {server} {tool}, which is no longer approved.",
                _SOURCE,
            )
        if not (isinstance(self.answer, Failure) and self.answer.effect == "none"):
            self.calls.append(recipe)
        return self.answer
