"""What the tests of the built-in tools share: a provider on a temp folder."""

import asyncio
import socket
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from lamplighter.adapters import (
    FakeImagePreparer,
    FakePdfReader,
    FakeWebSearch,
    SystemClock,
)
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    FolderCopies,
    ImageUse,
    ToolSettings,
    WebAccess,
    WorkFolder,
    open_work_folder,
)
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core.kept_file import keep_page
from lamplighter.core.kept_image import keep_image, keep_image_part
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Clock,
    Executor,
    Failure,
    JsonObject,
    Plan,
    ToolResult,
)
from tests.closed_at_end import close_at_end
from tests.direct_executor import DirectExecutor

CAP = 30_000


class Counted(InMemoryBlobStore):
    """Blobs in memory, with each put noted, and a hook that runs at `exists`."""

    def __init__(self, limit: int = 16_000_000) -> None:
        super().__init__(limit)
        self.puts: list[bytes] = []
        self.on_exists: Callable[[], None] | None = None

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        self.puts.append(data)
        return await super().put(data, media_type)

    async def exists(self, handle: BlobHandle) -> bool | Failure:
        if self.on_exists is not None:
            self.on_exists()
        return await super().exists(handle)


def settings_for(work: Path, cap: int = CAP) -> ToolSettings:
    """Settings with `work` as the work folder, and a scratch folder beside it."""
    scratch = work.parent / f"{work.name}-scratch"
    return ToolSettings(
        work_dir=str(work),
        scratch_dir=str(scratch),
        shell_path="/usr/bin:/bin",
        shell_default_seconds=120,
        shell_max_seconds=600,
        output_cap_chars=cap,
        fetch_max_bytes=5_242_880,
        fetch_seconds=30,
    )


async def _no_name(host: str, port: int) -> tuple[str, ...]:
    raise socket.gaierror(socket.EAI_NONAME, "made-up: no network in tests")


def _no_answer(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("made-up: no network in tests", request=request)


# A network that finds no name, so no test reaches the real one by mistake.
NO_WEB = WebAccess(
    resolve=_no_name,
    transport=lambda: httpx.MockTransport(_no_answer),
    search=FakeWebSearch(),
)


# A made-up public address and name for a page the tests serve themselves.
PAGE_ADDRESS = "93.184.216.34"
PAGE_URL = "http://made-up-lamplighter.example/"
PAGE = (
    "<html><head><title>Made-up page</title></head><body>"
    "<p>The secret word on this page is periwinkle.</p></body></html>"
)


def served_page() -> WebAccess:
    """A network on which the made-up name leads to the page, and nothing else."""

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        assert host == httpx.URL(PAGE_URL).host
        return (PAGE_ADDRESS,)

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.host == PAGE_ADDRESS
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            stream=httpx.ByteStream(PAGE.encode()),
        )

    return WebAccess(resolve, lambda: httpx.MockTransport(answer), FakeWebSearch())


def tools_on(
    work: Path,
    cap: int = CAP,
    executor: Executor | None = None,
    clock: Clock | None = None,
    web: WebAccess = NO_WEB,
    blobs: BlobStore | None = None,
    copies: bool = False,
    sees: bool = True,
    never_searched: tuple[str, ...] = (),
) -> BuiltinTools:
    """The built-in tools on `work`, with blobs kept in memory.

    Commands run on the direct executor and time is the system's, unless
    others are given. With `copies`, the folder is copied before each
    command, as a chat's is. With `sees`, a model can see
    images. A search leaves the names
    `never_searched` out. Their handle on `work` closes as the test ends.
    """
    settings = settings_for(work, cap)
    kept = blobs or InMemoryBlobStore(16_000_000)
    folder = work_folder(settings.work_dir)
    return BuiltinTools(
        settings,
        kept,
        executor or DirectExecutor(work, SystemClock()),
        clock or SystemClock(),
        web,
        work=folder,
        copies=FolderCopies(folder, kept) if copies else None,
        pdf_wall=(),
        images=made_up_use(kept) if sees else None,
        never_searched=never_searched,
    )


def made_up_use(blobs: BlobStore) -> ImageUse:
    """What the tools do with images, on the fake preparer and these blobs."""
    preparer = FakeImagePreparer()
    return ImageUse(
        partial(keep_image, preparer, blobs),
        partial(keep_image_part, preparer, blobs),
        partial(keep_page, FakePdfReader(), blobs),
    )


def work_folder(path: str | Path) -> WorkFolder:
    """The handle on the folder at `path`, a resolved path, closed as the test ends."""
    folder = open_work_folder(str(path))
    close_at_end(folder.close)
    return folder


def planned(tools: BuiltinTools, name: str, **arguments: Any) -> Plan:
    """The plan of a change, which must be a plan."""
    given: JsonObject = dict(arguments)
    plan = asyncio.run(tools.plan(name, given))
    assert isinstance(plan, Plan), plan
    return plan


def refused(tools: BuiltinTools, name: str, **arguments: Any) -> ToolResult:
    """What `plan` gives for a change it will not make."""
    given: JsonObject = dict(arguments)
    result = asyncio.run(tools.plan(name, given))
    assert isinstance(result, ToolResult), result
    assert result.effect == "none"
    return result


def changed(
    tools: BuiltinTools, name: str, plan: Plan, **arguments: Any
) -> ToolResult | Failure:
    """What `apply` gives for a plan."""
    given: JsonObject = dict(arguments)
    return asyncio.run(tools.apply(name, given, plan))


def made(tools: BuiltinTools, name: str, **arguments: Any) -> ToolResult | Failure:
    """Plan a change and apply it."""
    return changed(tools, name, planned(tools, name, **arguments), **arguments)
