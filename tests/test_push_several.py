"""push_branch in a copy of several repositories: one a call, to its own remote."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters.coding_tools import (
    PUSH_BRANCH,
    CodingTools,
    Pushing,
    PushPlace,
)
from lamplighter.adapters.coding_tools.push_branch import NO_CHANGE_IN, PUSHED
from lamplighter.adapters.in_memory import InMemoryTestRunner
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    TestReport,
    ToolResult,
    WorkspaceHandle,
    repos_in,
)
from tests.contract.several import BOTH, CATALOGUE, SEVERAL_KINDS, SITE, Several
from tests.contract.test_several_repos import AUTHOR, ONE, copied, saved


class Pair:
    """A copy of both made-up repositories on git, with its coding tools."""

    def __init__(self, root: Path) -> None:
        self.several: Several = SEVERAL_KINDS["git"](root)
        self.handle: WorkspaceHandle = copied(self.several)
        places = tuple(
            PushPlace(repo, shown(repo), ONE, self.handle.base, AUTHOR)
            for repo in repos_in(BOTH)
        )
        rules = self.several.rules
        pushing = Pushing(
            self.several.workspace, self.several.remote, rules, BOTH, places
        )
        runner = InMemoryTestRunner(lambda _: TestReport("exited", 0, "", None, 1))
        self.tools = CodingTools(
            self.several.workspace, runner, ONE, rules, 30_000, pushing
        )

    def plan(self, arguments: JsonObject) -> Plan | ToolResult | Failure:
        return asyncio.run(self.tools.plan(PUSH_BRANCH, arguments))

    def branches(self, repo: str) -> set[str]:
        tips = asyncio.run(self.several.remote.branches(repo))
        assert not isinstance(tips, Failure), tips
        return set(tips)


def shown(repo: str) -> str:
    """Give a made-up URL, which reaches nothing: the remote is a folder."""
    return f"https://github.com/{repo}.git"


@pytest.fixture
def pair(tmp_path: Path) -> Pair:
    return Pair(tmp_path)


def push_of(repo: str) -> JsonObject:
    return {"message": "Add B", "repository": repo}


def test_the_model_names_which_repository_it_pushes(pair: Pair) -> None:
    (push,) = pair.tools.list_tools()
    properties = push.spec.arguments_schema["properties"]
    assert isinstance(properties, dict)
    assert properties["repository"] == {
        "type": "string",
        "enum": [CATALOGUE, SITE],
        "description": "The repository to push.",
    }
    assert push.spec.arguments_schema["required"] == ["message", "repository"]


def test_a_push_goes_to_the_repository_it_names_and_to_no_other(pair: Pair) -> None:
    saved(pair.several, pair.handle, site__new="B = 2\n", catalogue__new="C = 3\n")
    plan = pair.plan(push_of(SITE))
    assert isinstance(plan, Plan) and plan.probe is not None, plan
    assert plan.target == f"{shown(SITE)} lamplighter/{ONE}"
    assert pair.tools.target(PUSH_BRANCH, push_of(SITE)) == plan.target
    assert pair.branches(SITE) == {"trunk"}

    result = asyncio.run(pair.tools.apply(PUSH_BRANCH, push_of(SITE), plan))

    assert isinstance(result, ToolResult), result
    assert result.text == PUSHED.format(
        commit=plan.probe["commit"],
        branch=f"lamplighter/{ONE}",
        remote=shown(SITE),
    )
    assert pair.branches(SITE) == {"trunk", f"lamplighter/{ONE}"}
    assert pair.branches(CATALOGUE) == {"main"}
    assert asyncio.run(pair.tools.check(plan.probe)) is True
    # The other one is a push of its own, asked about on its own.
    other = pair.plan(push_of(CATALOGUE))
    assert isinstance(other, Plan) and other.probe is not None, other
    assert asyncio.run(pair.tools.check(other.probe)) is False


def test_a_repository_with_no_change_has_nothing_to_push(pair: Pair) -> None:
    saved(pair.several, pair.handle, site__new="B = 2\n")
    refused = pair.plan(push_of(CATALOGUE))
    assert isinstance(refused, ToolResult) and refused.is_error
    assert refused.text == NO_CHANGE_IN.format(folder="catalogue")


@pytest.mark.parametrize("arguments", [{"message": "Add B"}, push_of("made-up/garden")])
def test_a_push_that_names_none_of_them_is_refused(
    pair: Pair, arguments: JsonObject
) -> None:
    saved(pair.several, pair.handle, site__new="B = 2\n")
    refused = pair.plan(arguments)
    assert isinstance(refused, ToolResult) and refused.is_error
    assert refused.text == (
        f"push_branch needs repository, one of: {CATALOGUE}, {SITE}."
    )
    assert pair.tools.target(PUSH_BRANCH, arguments) == f"workspace:{ONE}"
