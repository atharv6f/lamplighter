"""The git remote's sign-in, failures and refs.

Most tests run a stand-in git, which writes its arguments and
environment to a log. When asked
to reach the remote, it runs the credential helper git was given, through
a shell as git does, and logs what the helper answered. Its exit code and
error text are set by a file beside it.
"""

import asyncio
import json
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.file_lock import held
from lamplighter.adapters.git_remote import GitRemote
from lamplighter.adapters.stage import make_root, stage_lock
from lamplighter.ports import Failure, NotOnRemote, PullHeads, Secret, SecretStore
from tests.contract.remotes import FORK, OWN, made_up_remote
from tests.contract.workspaces import GIT, MADE_UP

TOKEN = "made-up-token"
COMMIT = "c" * 40
ONE, TWO = "w" + "1" * 16, "w" + "2" * 16
URL = "https://github.com/example/shop.git"

STAND_IN = """\
import json, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
record = {"args": args, "env": dict(os.environ)}
helpers = [a for a in args if a.startswith("credential.helper=!")]
if helpers:
    done = subprocess.run(
        ["sh", "-c", helpers[-1].removeprefix("credential.helper=!") + " get"],
        input=b"protocol=https\\nhost=github.com\\n\\n",
        capture_output=True,
        close_fds=False,
    )
    record["helper_said"] = done.stdout.decode()
with open(os.path.join(here, "log"), "a") as log:
    log.write(json.dumps(record) + "\\n")
command = [a for a in args if not a.startswith("-") and "=" not in a][0]
plan = json.load(open(os.path.join(here, "plan.json"))).get(command, {})
sys.stdout.write(plan.get("out", ""))
sys.stderr.write(plan.get("err", ""))
sys.exit(plan.get("code", 0))
"""


@dataclass(frozen=True)
class Call:
    args: list[str]
    env: dict[str, str]
    helper_said: str | None


class StandIn:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.program = folder / "git"
        self.program.write_text(f"#!{sys.executable}\n{STAND_IN}")
        self.program.chmod(0o755)
        self.plan({})

    def plan(self, plan: Mapping[str, Mapping[str, object]]) -> None:
        (self.folder / "plan.json").write_text(json.dumps(plan))

    def calls(self) -> list[Call]:
        log = self.folder / "log"
        if not log.exists():
            return []
        return [
            Call(each["args"], each["env"], each.get("helper_said"))
            for each in map(json.loads, log.read_text().splitlines())
        ]


@pytest.fixture
def stand_in(tmp_path: Path) -> StandIn:
    folder = tmp_path / "bin"
    folder.mkdir()
    return StandIn(folder)


class UnreachableSecrets:
    """A store that cannot be reached at all."""

    def get(self, name: str) -> Secret | Failure:
        return UNREACHABLE

    def put(self, name: str, value: Secret) -> None | Failure:
        return UNREACHABLE

    def remove(self, name: str) -> None | Failure:
        return UNREACHABLE


UNREACHABLE = Failure(
    kind="unavailable", effect="none", message="The store is not there.", source="test"
)


def remote(
    tmp_path: Path,
    stand_in: StandIn,
    values: dict[str, str],
    heard: list[Secret],
    secrets: SecretStore | None = None,
) -> GitRemote:
    return GitRemote(
        str(tmp_path / "copies"),
        {"shop": URL},
        str(stand_in.program),
        "/usr/bin:/bin",
        sys.executable,
        FakeSecrets(values) if secrets is None else secrets,
        heard.append,
    )


def stage_made(tmp_path: Path) -> None:
    (tmp_path / "copies" / "repos" / "shop.git").mkdir(parents=True)


def test_the_token_reaches_the_helper_and_no_argument_or_variable(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stand_in.plan({"ls-remote": {"out": f"{COMMIT}\trefs/heads/main\n"}})
    heard: list[Secret] = []
    signed_in = remote(tmp_path, stand_in, {"github_git": TOKEN}, heard)
    assert asyncio.run(signed_in.branches("shop")) == {"main": COMMIT}
    [call] = stand_in.calls()
    assert call.helper_said == f"username=x-access-token\npassword={TOKEN}\n"
    assert TOKEN not in json.dumps(call.args)
    assert TOKEN not in json.dumps(call.env)
    assert [secret.name for secret in heard] == ["github_git"]


def test_every_call_to_the_remote_allows_https_and_one_helper_alone(
    tmp_path: Path, stand_in: StandIn
) -> None:
    signed_out = remote(tmp_path, stand_in, {}, [])
    asyncio.run(signed_out.branches("shop"))
    [call] = stand_in.calls()
    args = call.args
    helpers = [a for a in args if a.startswith("credential.helper")]
    assert helpers[0] == "credential.helper="
    assert len(helpers) == 2
    assert "protocol.https.allow=always" in args
    # Signed out, the helper reads an empty pipe and gives nothing.
    assert call.helper_said == ""


def test_a_push_with_no_token_never_runs_git_push(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stage_made(tmp_path)
    signed_out = remote(tmp_path, stand_in, {}, [])
    pushed = asyncio.run(signed_out.push("shop", COMMIT, ONE))
    assert isinstance(pushed, Failure) and pushed.kind == "needs_user"
    # The store's own word on why there is no token is kept.
    assert "There is no secret named github_git" in pushed.message
    assert all("push" not in call.args for call in stand_in.calls())


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("fatal: Authentication failed for 'https://github.com/x/y/'", "needs_user"),
        ("fatal: could not read Username: terminal prompts disabled", "needs_user"),
        ("fatal: could not read Password for 'https://x@github.com'", "needs_user"),
        ("remote: Permission to example/shop.git denied to someone.", "needs_user"),
        ("fatal: The requested URL returned error: 403", "needs_user"),
        ("remote: Repository not found.\nfatal: repository not found", "needs_user"),
        ("fatal: couldn't find remote ref refs/pull/9/head", "invalid_input"),
        ("fatal: unable to access: Could not resolve host: github.com", "unavailable"),
    ],
)
def test_what_git_says_names_the_failure(
    tmp_path: Path, stand_in: StandIn, said: str, kind: str
) -> None:
    stage_made(tmp_path)
    stand_in.plan({"fetch": {"code": 128, "err": said}})
    signed_in = remote(tmp_path, stand_in, {"github_git": TOKEN}, [])
    fetched = asyncio.run(signed_in.fetch_branches("shop"))
    assert isinstance(fetched, Failure)
    assert (fetched.kind, fetched.effect) == (kind, "none")


def test_a_push_the_network_broke_may_have_happened(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stage_made(tmp_path)
    stand_in.plan({"push": {"code": 128, "err": "fatal: the remote end hung up"}})
    signed_in = remote(tmp_path, stand_in, {"github_git": TOKEN}, [])
    pushed = asyncio.run(signed_in.push("shop", COMMIT, ONE))
    assert isinstance(pushed, Failure)
    assert (pushed.kind, pushed.effect) == ("unavailable", "unknown")


def real_remote(tmp_path: Path) -> tuple[GitRemote, Path, Path]:
    origin = tmp_path / "remote.git"
    made_up_remote(tmp_path / "work", origin)
    copies = tmp_path / "copies"
    git_remote = GitRemote(
        str(copies),
        {"shop": origin.as_uri()},
        GIT,
        MADE_UP["PATH"],
        sys.executable,
        FakeSecrets({"github_git": TOKEN}),
        lambda _: None,
    )
    return git_remote, origin, copies / "repos" / "shop.git"


def refs_of(git_dir: Path) -> dict[str, str]:
    listed = subprocess.run(
        [
            GIT,
            f"--git-dir={git_dir}",
            "for-each-ref",
            "--format=%(refname) %(objectname)",
        ],
        capture_output=True,
        check=True,
        env=MADE_UP,
    )
    return dict(line.split(" ") for line in listed.stdout.decode().splitlines())


def test_a_fetched_pull_writes_the_workspace_s_two_refs_alone(tmp_path: Path) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    workspace_id = "w" + "1" * 16
    heads = asyncio.run(git_remote.fetch_pull("shop", FORK, "main", workspace_id))
    assert not isinstance(heads, Failure), heads
    assert refs_of(stage) == {
        f"refs/lamplighter/pulls/{workspace_id}": heads.head,
        f"refs/lamplighter/remote/{workspace_id}": heads.base,
    }


def test_a_branch_gone_from_the_remote_leaves_the_cache(tmp_path: Path) -> None:
    git_remote, origin, _ = real_remote(tmp_path)
    first = asyncio.run(git_remote.fetch_branches("shop"))
    assert not isinstance(first, Failure) and "discount" in first
    subprocess.run(
        [GIT, f"--git-dir={origin}", "update-ref", "-d", "refs/heads/discount"],
        check=True,
        env=MADE_UP,
    )
    second = asyncio.run(git_remote.fetch_branches("shop"))
    assert not isinstance(second, Failure)
    assert set(second) == {"main"}


def test_the_cache_holds_the_remote_s_branches_and_no_tag(tmp_path: Path) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    fetched = asyncio.run(git_remote.fetch_branches("shop"))
    assert not isinstance(fetched, Failure), fetched
    cache = {f"refs/lamplighter/heads/{name}": tip for name, tip in fetched.items()}
    assert refs_of(stage) == cache


def test_a_store_that_fails_is_never_taken_for_no_token(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stage_made(tmp_path)
    broken = remote(tmp_path, stand_in, {}, [], UnreachableSecrets())
    outcomes = [
        asyncio.run(broken.fetch_pull("shop", 4, "main", ONE)),
        asyncio.run(broken.fetch_branches("shop")),
        asyncio.run(broken.branches("shop")),
        asyncio.run(broken.push("shop", COMMIT, ONE)),
    ]
    assert outcomes == [UNREACHABLE] * 4
    reached = ("fetch", "ls-remote", "push")
    assert not [call for call in stand_in.calls() if set(reached) & set(call.args)]


def test_a_refusal_with_no_token_says_why_none_was_read(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stage_made(tmp_path)
    stand_in.plan({"fetch": {"code": 128, "err": "fatal: Authentication failed"}})
    signed_out = remote(tmp_path, stand_in, {}, [])
    fetched = asyncio.run(signed_out.fetch_branches("shop"))
    assert isinstance(fetched, Failure) and fetched.kind == "needs_user"
    assert "There is no secret named github_git" in fetched.message
    assert fetched.cause is not None and fetched.cause.kind == "needs_user"


def test_a_token_too_long_to_be_one_is_never_written(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stage_made(tmp_path)
    too_long = remote(tmp_path, stand_in, {"github_git": "t" * 5000}, [])
    asyncio.run(too_long.branches("shop"))
    pushed = asyncio.run(too_long.push("shop", COMMIT, ONE))
    assert isinstance(pushed, Failure) and pushed.kind == "needs_user"
    assert "not a GitHub token" in pushed.message
    # The listing went on with an empty pipe, as with no token, and the
    # push never ran.
    assert [
        call.helper_said for call in stand_in.calls() if call.helper_said is not None
    ] == [""]
    assert all("push" not in call.args for call in stand_in.calls())


WORKFLOW = (
    "[remote rejected] (refusing to allow a Personal Access Token to create "
    "or update workflow `.github/workflows/ci.yml` without `workflow` scope)"
)


@pytest.mark.parametrize(
    ("summary", "kind"),
    [
        (WORKFLOW, "needs_user"),
        ("[remote rejected] (protected branch hook declined)", "denied"),
    ],
)
def test_a_push_the_remote_refused_surely_did_not_happen(
    tmp_path: Path, stand_in: StandIn, summary: str, kind: str
) -> None:
    stage_made(tmp_path)
    status = f"!\t{COMMIT}:refs/heads/lamplighter/{ONE}\t{summary}"
    out = f"To {URL}\n{status}\nDone\n"
    plan = {"code": 1, "out": out, "err": "error: failed to push some refs\n"}
    stand_in.plan({"push": plan})
    signed_in = remote(tmp_path, stand_in, {"github_git": TOKEN}, [])
    pushed = asyncio.run(signed_in.push("shop", COMMIT, ONE))
    assert isinstance(pushed, Failure)
    assert (pushed.kind, pushed.effect) == (kind, "none")
    assert summary in pushed.message


def test_a_push_a_real_remote_refused_says_why(tmp_path: Path) -> None:
    git_remote, origin, _ = real_remote(tmp_path)
    own = asyncio.run(git_remote.fetch_pull("shop", OWN, "main", ONE))
    fork = asyncio.run(git_remote.fetch_pull("shop", FORK, "main", TWO))
    assert isinstance(own, PullHeads) and isinstance(fork, PullHeads)
    assert asyncio.run(git_remote.push("shop", own.head, ONE)) == own.head
    # A rule of the remote: no branch may be moved off its own history,
    # which the fork's head, beside the discount branch, would do.
    subprocess.run(
        [GIT, f"--git-dir={origin}", "config", "receive.denyNonFastForwards", "true"],
        check=True,
        env=MADE_UP,
    )
    pushed = asyncio.run(git_remote.push("shop", fork.head, ONE))
    assert isinstance(pushed, Failure)
    assert (pushed.kind, pushed.effect) == ("denied", "none")
    assert "non-fast-forward" in pushed.message


def test_a_push_git_heard_nothing_about_may_have_happened(
    tmp_path: Path, stand_in: StandIn
) -> None:
    stage_made(tmp_path)
    status = (
        f"!\t{COMMIT}:refs/heads/lamplighter/{ONE}"
        "\t[remote failure] (remote failed to report status)"
    )
    stand_in.plan({"push": {"code": 1, "out": f"To {URL}\n{status}\nDone\n"}})
    signed_in = remote(tmp_path, stand_in, {"github_git": TOKEN}, [])
    pushed = asyncio.run(signed_in.push("shop", COMMIT, ONE))
    assert isinstance(pushed, Failure)
    assert (pushed.kind, pushed.effect) == ("unavailable", "unknown")


def test_a_workspace_id_git_would_not_take_is_refused(tmp_path: Path) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    heads = asyncio.run(git_remote.fetch_pull("shop", OWN, "main", ONE))
    assert not isinstance(heads, Failure), heads
    for bad in ("a:b", "a..b", "*"):
        fetched = asyncio.run(git_remote.fetch_pull("shop", OWN, "main", bad))
        pushed = asyncio.run(git_remote.push("shop", heads.head, bad))
        for outcome in (fetched, pushed):
            assert isinstance(outcome, Failure) and outcome.kind == "invalid_input"
    assert len(refs_of(stage)) == 2


@pytest.mark.parametrize("call", ["fetch_pull", "fetch_branches"])
def test_a_fetch_waits_for_the_stage_s_lock(tmp_path: Path, call: str) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    root = str(tmp_path / "copies")

    async def fetch() -> object:
        if call == "fetch_pull":
            return await git_remote.fetch_pull("shop", OWN, "main", ONE)
        return await git_remote.fetch_branches("shop")

    async def held_while_fetching() -> object:
        make_root(root)
        async with held(stage_lock(root, "shop")):
            fetching = asyncio.create_task(fetch())
            await asyncio.sleep(1)
            assert not fetching.done()
            assert not stage.exists()
        return await fetching

    fetched = asyncio.run(held_while_fetching())
    assert not isinstance(fetched, Failure), fetched
    assert refs_of(stage)


def test_the_remote_s_reason_is_cut(tmp_path: Path, stand_in: StandIn) -> None:
    stage_made(tmp_path)
    summary = "[remote rejected] (" + "the remote says a great deal " * 100 + ")"
    status = f"!\t{COMMIT}:refs/heads/lamplighter/{ONE}\t{summary}"
    stand_in.plan({"push": {"code": 1, "out": f"To {URL}\n{status}\nDone\n"}})
    signed_in = remote(tmp_path, stand_in, {"github_git": TOKEN}, [])
    pushed = asyncio.run(signed_in.push("shop", COMMIT, ONE))
    assert isinstance(pushed, Failure) and pushed.kind == "denied"
    assert summary[:300] in pushed.message
    assert len(pushed.message) < 400


AUTHOR = "A Made-up Coder <coder@example.com>"


def stage_git(stage: Path, *args: str, stdin: bytes = b"", **env: str) -> str:
    """Run git on the stage and give what it printed, with no end of line."""
    ran = subprocess.run(
        [GIT, f"--git-dir={stage}", *args],
        input=stdin,
        capture_output=True,
        check=True,
        env={**MADE_UP, **env},
    )
    return ran.stdout.decode().strip()


def test_the_commit_made_for_a_push_is_the_snapshot_s_with_your_message(
    tmp_path: Path,
) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    heads = asyncio.run(git_remote.fetch_pull("shop", OWN, "main", ONE))
    assert not isinstance(heads, Failure), heads
    # A snapshot of the pull's files on main, saved where the clock is
    # five and a half hours ahead of UTC.
    tree = stage_git(stage, "show", "-s", "--format=%T", heads.head)
    snapshot = stage_git(
        stage,
        "commit-tree",
        tree,
        "-p",
        heads.base,
        "-m",
        "snapshot",
        GIT_COMMITTER_DATE="1700000000 +0530",
    )
    before = refs_of(stage)
    message = "Round the tax\n\nTo the cent."
    made = asyncio.run(
        git_remote.commit_for_push("shop", ONE, snapshot, message, AUTHOR)
    )
    assert isinstance(made, str), made
    shown = "%T %P%n%an <%ae> %ad%n%cn <%ce> %cd"
    lines = stage_git(stage, "show", "-s", "--date=raw", f"--format={shown}", made)
    assert lines.splitlines() == [
        f"{tree} {heads.base}",
        f"{AUTHOR} 1700000000 +0000",
        f"{AUTHOR} 1700000000 +0000",
    ]
    assert stage_git(stage, "show", "-s", "--format=%B", made) == message
    assert refs_of(stage) == {**before, f"refs/lamplighter/push/{ONE}": made}


def test_a_branch_with_a_slash_in_its_name_is_on_the_remote(tmp_path: Path) -> None:
    git_remote, origin, _ = real_remote(tmp_path)
    discount = stage_git(origin, "rev-parse", "refs/heads/discount")
    stage_git(origin, "update-ref", "refs/heads/release/v1", discount)
    stage_git(origin, "update-ref", "-d", "refs/heads/discount")
    fetched = asyncio.run(git_remote.fetch_branches("shop"))
    assert not isinstance(fetched, Failure), fetched
    assert fetched["release/v1"] == discount
    assert asyncio.run(git_remote.not_on_remote("shop", discount)) is None


def test_the_commit_to_push_is_worked_out_with_nothing_written(
    tmp_path: Path,
) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    heads = asyncio.run(git_remote.fetch_pull("shop", OWN, "main", ONE))
    assert not isinstance(heads, Failure), heads
    before = refs_of(stage)
    known = asyncio.run(git_remote.push_commit("shop", heads.head, "Tax\n", AUTHOR))
    assert isinstance(known, str), known
    assert refs_of(stage) == before
    found = subprocess.run(
        [GIT, f"--git-dir={stage}", "cat-file", "-e", known], env=MADE_UP
    )
    assert found.returncode != 0
    # A message that ends with its newline makes the same commit as one
    # without, as `git commit` leaves both.
    made = git_remote.commit_for_push("shop", ONE, heads.head, "Tax", AUTHOR)
    assert asyncio.run(made) == known


def test_a_snapshot_with_no_one_parent_makes_no_commit_to_push(
    tmp_path: Path,
) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    fetched = asyncio.run(git_remote.fetch_branches("shop"))
    assert not isinstance(fetched, Failure), fetched
    # Main's one commit has no parent, so it is no snapshot of a base.
    before = refs_of(stage)
    made = git_remote.commit_for_push("shop", ONE, fetched["main"], "Tax", AUTHOR)
    outcome = asyncio.run(made)
    assert isinstance(outcome, Failure) and outcome.kind == "invalid_input"
    assert refs_of(stage) == before


def test_commits_only_another_remote_of_your_source_has_are_counted(
    tmp_path: Path,
) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    fetched = asyncio.run(git_remote.fetch_branches("shop"))
    assert not isinstance(fetched, Failure), fetched
    # Two commits on main, as a base from a source with unpushed work holds.
    tree = stage_git(stage, "show", "-s", "--format=%T", fetched["main"])
    tip = fetched["main"]
    for subject, name in (("Add a till", "First Coder"), ("Fix the till", "Last")):
        tip = stage_git(
            stage,
            "commit-tree",
            tree,
            "-p",
            tip,
            "-m",
            subject,
            GIT_AUTHOR_NAME=name,
        )
    beyond = asyncio.run(git_remote.not_on_remote("shop", tip))
    assert beyond == NotOnRemote(2, "Fix the till", "Last")


def test_a_commit_for_a_push_waits_for_the_stage_s_lock(tmp_path: Path) -> None:
    git_remote, _, stage = real_remote(tmp_path)
    heads = asyncio.run(git_remote.fetch_pull("shop", OWN, "main", ONE))
    assert not isinstance(heads, Failure), heads
    root = str(tmp_path / "copies")

    async def held_while_making() -> object:
        async with held(stage_lock(root, "shop")):
            making = asyncio.create_task(
                git_remote.commit_for_push("shop", ONE, heads.head, "Tax", AUTHOR)
            )
            await asyncio.sleep(1)
            assert not making.done()
            assert f"refs/lamplighter/push/{ONE}" not in refs_of(stage)
        return await making

    made = asyncio.run(held_while_making())
    assert isinstance(made, str), made
