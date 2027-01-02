"""The built-in tools as one provider: their entries, and a name handed to its tool."""

import asyncio
from collections.abc import Callable, Sequence

from lamplighter.adapters.builtin_tools import (
    edit_file,
    load_skill,
    look_at_page,
    read_file,
    read_output,
    search_files,
    shell,
    web_fetch,
    web_search,
    write_file,
    zoom_image,
)
from lamplighter.adapters.builtin_tools.file_change import file_check
from lamplighter.adapters.builtin_tools.image_use import ImageUse
from lamplighter.adapters.builtin_tools.settings import ToolSettings
from lamplighter.adapters.builtin_tools.tree_copy import FolderCopies
from lamplighter.adapters.builtin_tools.work_paths import WorkFolder, path_target
from lamplighter.ports import (
    ActionClass,
    BlobStore,
    Clock,
    Executor,
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
    canonical_json,
)

_SOURCE = "ToolProvider/builtin"

type _Job = Callable[[], ToolResult | Failure]
type _JobMaker = Callable[..., _Job | ToolResult]

# The probe and the target of each change whose thread has not ended, by
# the work folder it changes. Every set of tools on one folder shares its
# list: a change one set left running, as a cut-off call does, still
# guards the folder when another set works there, as the private tools do
# once a session turns private. Only the event loop's thread reads it.
_AT_WORK: dict[str, list[tuple[str, str]]] = {}

# The argument each tool's target comes from. A tool not named here, such
# as a command, touches the work folder as a whole.
_TARGET_KEYS = {
    "read_file": "path",
    "search_files": "path",
    "write_file": "path",
    "edit_file": "path",
    "read_output": "id",
    "web_fetch": "url",
    "web_search": "query",
    load_skill.NAME: "name",
}


class BuiltinTools:
    """The tools that work in the work folder. Satisfies ToolProvider.

    Every file is reached from the handle on the work folder it is given,
    which its caller opened and closes, and its blocking work runs in a
    worker thread. A file change waits for its thread, even when it is
    cancelled, so it always answers with what the thread did. While that
    thread runs, a second change to the same file is refused. Searches and commands run
    through the Executor, behind its wall. `load_skill` is listed only when
    there is at least one skill to load. With `copies`, the work folder is
    copied before each command, so the command can be undone.
    """

    def __init__(
        self,
        settings: ToolSettings,
        blobs: BlobStore,
        executor: Executor,
        clock: Clock,
        web: web_fetch.WebAccess,
        skills: tuple[load_skill.LoadableSkill, ...] = (),
        *,
        work: WorkFolder,
        copies: FolderCopies | None,
        images: ImageUse | None,
        pdf_wall: tuple[str, ...],
        never_searched: tuple[str, ...] = (),
    ) -> None:
        """Work as the settings say. Keep old copies and read cut results in `blobs`.

        `work` is the handle on the settings' work folder. Raises ValueError
        when it is on another folder, as the wall would then guard a folder
        the tools do not work in. `copies` is None where a copy would not
        be whole, as in a trial, whose commands write outside the work
        folder in their container. `images` is None where no model can see
        one, and `zoom_image` and `look_at_page` are then not listed.
        `pdf_wall` goes before the command that opens a PDF, and is empty off a Mac.
        `never_searched` are shell patterns of names a search leaves out.
        """
        if work.root != settings.work_dir:
            raise ValueError(
                f"the tools' handle is on {work.root}, not on {settings.work_dir}"
            )
        self._settings = settings
        self._work = work
        self._blobs = blobs
        self._executor = executor
        self._clock = clock
        self._web = web
        self._skills = skills
        self._copies = copies
        self._images = images
        self._pdf_wall = pdf_wall
        self._never_searched = never_searched
        self._entries = builtin_entries(settings, skills, images is not None)

    def is_writing(self) -> bool:
        """Say whether a change's thread in the folder has not ended, by any tools."""
        return bool(self._at_work())

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give every entry, sorted by name."""
        return self._entries

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give a path's target, an address, query or id as is, or `.` for a command."""
        key = _TARGET_KEYS.get(name)
        if key is None:
            return "."
        value = arguments.get(key, ".")
        if not isinstance(value, str):
            return "."
        if key == "path":
            return path_target(value, self._work.root)
        return value

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run a read: a file in a worker thread, and the rest behind the wall."""
        if name == "read_output":
            return await read_output.read_output(self._blobs, arguments)
        if name == load_skill.NAME:
            return load_skill.load_skill(self._skills, arguments)
        if name == "read_file":
            cap = self._settings.output_cap_chars
            return await read_file.read_file(
                self._work, arguments, cap, self._images, self._pdf_wall
            )
        if name == zoom_image.NAME and self._images is not None:
            return await zoom_image.zoom_image(self._images, arguments)
        if name == look_at_page.NAME and self._images is not None:
            return await look_at_page.look_at_page(self._images, arguments)
        if name == "search_files":
            return await search_files.search_files(
                self._settings, self._executor, arguments, self._never_searched
            )
        if name == "web_fetch":
            return await web_fetch.web_fetch(
                self._settings, self._web, self._clock, arguments, self._pdf_wall
            )
        if name == "web_search":
            return await web_search.web_search(self._web.search, self._clock, arguments)
        if name == "read_only_shell":
            return await shell.run_read_only_shell(
                self._settings, self._executor, arguments
            )
        return _no_tool(name, "reads")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Say what a change will touch, saving a file's old bytes first."""
        if name == "shell":
            return await shell.plan_shell(arguments, self._copies)
        if name == "write_file":
            return await write_file.plan_write(self._work, self._blobs, arguments)
        if name == "edit_file":
            return await edit_file.plan_edit(self._work, self._blobs, arguments)
        return _no_tool(name, "changes something")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run a command, or carry out a file change in a worker thread."""
        if name == "shell":
            return await shell.run_shell(
                self._settings, self._executor, arguments, self._copies
            )
        makers: dict[str, _JobMaker] = {
            "write_file": write_file.write_job,
            "edit_file": edit_file.edit_job,
        }
        if name not in makers or plan.probe is None:
            return _no_tool(name, "changes something")
        if any(target == plan.target for _, target in self._at_work()):
            # Two writes of one file share the name of the unfinished file,
            # so the second must not start while the first may still rename.
            return ToolResult(
                f"An earlier change to {plan.target} is still being written."
                " Nothing was written. Read the file again and repeat the call.",
                True,
                "none",
            )
        job = makers[name](self._work, arguments, plan.probe)
        if isinstance(job, ToolResult):
            return job
        at_work = (canonical_json(plan.probe), plan.target)
        return await self._past_any_cancel(job, at_work)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether a file holds what the probe's change put there."""
        if any(key == canonical_json(probe) for key, _ in self._at_work()):
            return None
        return await asyncio.to_thread(file_check, self._work, probe)

    def _at_work(self) -> list[tuple[str, str]]:
        return _AT_WORK.get(self._work.root, [])

    async def _past_any_cancel(
        self, job: _Job, at_work: tuple[str, str]
    ) -> ToolResult | Failure:
        root = self._work.root
        _AT_WORK.setdefault(root, []).append(at_work)
        thread = asyncio.get_running_loop().run_in_executor(None, job)
        try:
            while True:
                # Python cannot stop a thread. Letting the cancel through
                # would let a check run while the thread may still rename
                # the file.
                try:
                    return await asyncio.shield(thread)
                except asyncio.CancelledError:
                    continue
        finally:
            # The wait above ends only with the thread, since a cancel is
            # the one thing ever thrown into it, so the change leaves the
            # list before the caller goes on and a check right after can
            # answer. A done callback is only queued: it could run after
            # the caller, or never if the loop stops first, and the change
            # would then stay listed, as when a test stops a process's loop.
            _ended(root, at_work)


def _ended(root: str, at_work: tuple[str, str]) -> None:
    left = _AT_WORK[root]
    left.remove(at_work)
    if not left:
        del _AT_WORK[root]


def builtin_entries(
    settings: ToolSettings,
    skills: Sequence[load_skill.LoadableSkill],
    sees_images: bool,
) -> tuple[ToolEntry, ...]:
    """Give the entry of every built-in tool these settings and skills give, by name.

    The flags are `taints`, `outward` and `outside`, in that order. A tool
    that shows a file, a search or a command's output taints, since any of
    them can show text you did not type. Only a fetch and a search send
    something off this machine, and only what they give, or a saved cut of
    it, comes from off it. What a built-in tool sends off this machine can be seen by
    others, as a page's owner sees a fetch's address and a search service
    its query, so `seen_by_others` is `outward` for each of them.
    `load_skill` is one of them with no skill too: the tools stand first in every
    request, so one that came with the first skill would make a model read
    each chat again from its start. It reads text from your own folder, so it
    has no flag, unless a skill there holds words
    written after text from outside was read. Then it taints, and says of each
    other skill that it is clean.
    `zoom_image` and `look_at_page` are two, and `read_file` says it reads
    images, only when a model `sees_images`.
    """
    reads = read_file.SPEC_WITH_IMAGES if sees_images else read_file.SPEC
    kinds: list[tuple[ToolSpec, ActionClass, bool, bool, bool]] = [
        (reads, "read", True, False, False),
        (read_output.SPEC, "read", True, False, True),
        (search_files.SPEC, "read", True, False, False),
        (write_file.SPEC, "reversible_write", False, False, False),
        (edit_file.SPEC, "reversible_write", False, False, False),
        (shell.shell_spec(settings), "irreversible", True, False, False),
        (shell.read_only_shell_spec(settings), "read", True, False, False),
        (web_fetch.SPEC, "read", True, True, True),
        (web_search.SPEC, "read", True, True, True),
    ]
    taints = any(skill.outside for skill in skills)
    kinds.append((load_skill.SPEC, "read", taints, False, False))
    if sees_images:
        kinds.append((zoom_image.SPEC, "read", True, False, False))
        kinds.append((look_at_page.SPEC, "read", True, False, False))
    cap = settings.output_cap_chars
    entries = (
        ToolEntry(
            spec=spec,
            action_class=action_class,
            output_cap=cap,
            taints=taints,
            outward=outward,
            outside=outside,
            seen_by_others=outward,
            # What is outward here is a page's fetch or a search. Each has a
            # connection of its own and waits on a site.
            beside_others=outward,
            # The three tools here that change something are a command and
            # the two that write a file.
            in_work_folder=action_class != "read",
        )
        for spec, action_class, taints, outward, outside in kinds
    )
    return tuple(sorted(entries, key=lambda entry: entry.spec.name))


def _no_tool(name: str, what: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"There is no built-in tool named {name} that {what}.",
        source=_SOURCE,
    )
