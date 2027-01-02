"""What your own folder gives every prompt, checked against every model's limit.

It is read once, when the settings are read. A skill whose result would
not fit whole in one tool result, for every model, is left out, so a
skill is never cut. A front too large for a model stops anything from
starting, with one line that says why.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.builtin_tools import (
    LoadableSkill,
    ToolSettings,
    body_text,
    builtin_entries,
    reference_text,
)
from lamplighter.app.own_files import (
    FileHash,
    OwnFolder,
    ReadSkill,
    open_view,
    read_own_folder,
    refused_line,
    tool_refused_line,
)
from lamplighter.app.run_offers import Offers
from lamplighter.core import (
    ARTIFACT_KINDS,
    ContextSettings,
    MemorySettings,
    Rate,
    RunSettings,
    SkillEntry,
    artifact_entries,
    described,
    fixed_rate,
    front_bytes,
    front_texts,
    harness_texts,
    own_output,
    prompt_limit,
    run_tools,
    skills_index,
    tokens_at,
    with_artifacts,
)
from lamplighter.ports import ModelProfile, ToolEntry, ToolSpec

# The fewest tokens one tool result may take: the note a cut result ends
# with is about 60 alone.
_LEAST_RESULT_TOKENS = 1_000
# A result the model asks for again and again ends in the repeat warning.
_WARNING = "\n\n" + harness_texts.REPEAT_WARNING


@dataclass(frozen=True, slots=True)
class OwnContext:
    """Your standing instructions and your skills, as every run of the config uses them.

    `skills` holds the ones you turned off too, which no run is offered.
    `refused` holds one line for each skill or tool description left out.
    `files` are pairs of a path relative to your own folder and the SHA-256
    of that file, for each file read and kept, sorted by path, for the
    config id. `tool_descriptions` are pairs of a tool's name and the text
    that replaces the code's description of it, sorted by name.
    """

    instructions: str | None
    skills: tuple[ReadSkill, ...]
    refused: tuple[str, ...]
    files: tuple[FileHash, ...]
    tool_descriptions: tuple[tuple[str, str], ...]

    def loadable(self) -> tuple[LoadableSkill, ...]:
        """Give the skills that are on as load_skill serves them to any model.

        What is kept on this Mac is left out. Only a run that no other model
        reads is given `loadable_here`.
        """
        return loadable(_open(self.skills))

    def index(self) -> tuple[SkillEntry, ...]:
        """Give the skills that are on as the index lists them for any model.

        What is kept on this Mac is left out, as it is from `loadable`.
        """
        return _index(_open(self.skills))

    def loadable_here(self) -> tuple[LoadableSkill, ...]:
        """Give every skill that is on as load_skill serves a run kept on this Mac."""
        return loadable(self.skills)

    def index_here(self) -> tuple[SkillEntry, ...]:
        """Give every skill that is on as the index of a run kept on this Mac."""
        return _index(self.skills)


# What a run on made-up words is given, so that it holds nothing of yours.
NOTHING_OF_YOURS = OwnContext(
    instructions=None, skills=(), refused=(), files=(), tool_descriptions=()
)


def own_context(
    profiles: Mapping[str, ModelProfile],
    run: RunSettings,
    tools: ToolSettings,
    context: ContextSettings,
    memory: MemorySettings,
    offers: Offers,
) -> OwnContext:
    """Read your own folder, and check what it holds as `checked_own` does.

    Raises ValueError for AGENTS.md as `read_own_folder` does, and as
    `checked_own` does.
    """
    folder = read_own_folder(
        Path(context.own_dir),
        context.max_instructions_tokens,
        context.estimate_bytes_per_token,
    )
    return checked_own(folder, profiles, run, tools, context, memory, offers)


def checked_own(
    folder: OwnFolder,
    profiles: Mapping[str, ModelProfile],
    run: RunSettings,
    tools: ToolSettings,
    context: ContextSettings,
    memory: MemorySettings,
    offers: Offers,
) -> OwnContext:
    """Leave out each skill too long to load and each description of no tool, and check.

    `folder` is what your own folder holds, read from the folder or from a
    stored config. `profiles` are the models of every ladder, by name.
    Raises ValueError when the front breaks a check across the settings:
    each model's limit at least one and a half fronts, the skills index
    under its cap, and a share of each model's room for one result of at
    least 1,000 tokens. With memory on, the front is counted with memory's
    tools, and with the memory index at its whole budget, since a session's
    index may take all of it. The front is counted with the descriptions
    kept in place of the code's, and without the few dozen tokens that name
    the model.
    """
    fixed = fixed_rate(context.estimate_bytes_per_token)
    descriptions, unknown = _known_descriptions(folder, tools, memory, offers)
    # The room is worked out with every skill that passed the other checks
    # in the front. Leaving one out only makes the front smaller and every
    # room larger, so each skill kept still fits.
    candidates = folder.skills
    front = _front_tokens(
        run,
        tools,
        context,
        memory,
        offers,
        folder.instructions,
        candidates,
        descriptions,
    )
    rooms = {
        name: _limit(profile, run, context) - front
        for name, profile in profiles.items()
    }
    most_tokens = min(rooms.values()) * context.result_permille // 1_000
    kept: list[ReadSkill] = []
    refused = [*folder.refused, *unknown]
    for skill in candidates:
        views = [skill, *_open((skill,))]
        problems = [
            _too_long(view, tools.output_cap_chars, most_tokens, fixed)
            for view in views
        ]
        problem = next((each for each in problems if each is not None), None)
        if problem is None:
            kept.append(skill)
        else:
            refused.append(refused_line(skill.name, problem))
    kept_tools = {name for name, _ in descriptions}
    tool_files = tuple(
        (path, sha256)
        for path, sha256 in folder.tool_files
        if _tool_of(path) in kept_tools
    )
    own = OwnContext(
        instructions=folder.instructions,
        skills=tuple(kept),
        refused=tuple(refused),
        files=_files(folder.instructions_file, kept, tool_files),
        tool_descriptions=descriptions,
    )
    _check_front(profiles, run, tools, context, memory, offers, own)
    return own


def _known_descriptions(
    folder: OwnFolder,
    tools: ToolSettings,
    memory: MemorySettings,
    offers: Offers,
) -> tuple[tuple[tuple[str, str], ...], list[str]]:
    # The descriptions of tools a run lists, and a line for each of another.
    entries = _listed(tools, memory, offers, folder.skills)
    names = {entry.spec.name for entry in entries}
    kept = tuple(
        (name, text) for name, text in folder.tool_descriptions if name in names
    )
    unknown = [
        tool_refused_line(f"{name}.md", f"a run lists no tool named {name}")
        for name, _ in folder.tool_descriptions
        if name not in names
    ]
    return kept, unknown


def _tool_of(path: str) -> str:
    # tools/<name>.md gives <name>.
    return path.removeprefix("tools/").removesuffix(".md")


def _open(skills: Sequence[ReadSkill]) -> tuple[ReadSkill, ...]:
    views = (open_view(skill) for skill in skills)
    return tuple(view for view in views if view is not None)


def loadable(skills: Sequence[ReadSkill]) -> tuple[LoadableSkill, ...]:
    """Give each skill that is on as the load_skill tool serves it."""
    return tuple(_loadable(skill) for skill in skills if skill.on)


def _loadable(skill: ReadSkill) -> LoadableSkill:
    return LoadableSkill(
        skill.name, skill.body, skill.references, skill.outside, skill.by_others
    )


def _index(skills: Sequence[ReadSkill]) -> tuple[SkillEntry, ...]:
    return tuple(
        SkillEntry(skill.name, skill.description) for skill in skills if skill.on
    )


def _front_tokens(
    run: RunSettings,
    tools: ToolSettings,
    context: ContextSettings,
    memory: MemorySettings,
    offers: Offers,
    instructions: str | None,
    skills: Sequence[ReadSkill],
    descriptions: Sequence[tuple[str, str]],
) -> int:
    specs, texts = _front(
        run, tools, memory, offers, instructions, skills, descriptions
    )
    fixed = fixed_rate(context.estimate_bytes_per_token)
    index = memory.max_index_tokens if memory.enabled else 0
    return tokens_at(fixed, front_bytes(specs, texts)) + index


def _front(
    run: RunSettings,
    tools: ToolSettings,
    memory: MemorySettings,
    offers: Offers,
    instructions: str | None,
    skills: Sequence[ReadSkill],
    descriptions: Sequence[tuple[str, str]],
) -> tuple[tuple[ToolSpec, ...], tuple[str, ...]]:
    listed = _listed(tools, memory, offers, skills)
    entries = described(listed, dict(descriptions))
    return tuple(entry.spec for entry in entries), front_texts(
        run.system, instructions, _index(skills)
    )


def _listed(
    tools: ToolSettings,
    memory: MemorySettings,
    offers: Offers,
    skills: Sequence[ReadSkill],
) -> tuple[ToolEntry, ...]:
    # The tools a run of these settings lists, as `run_turn` lists them. The
    # artifacts' are among them for the service's runs, which list the most.
    listed = run_tools(
        builtin_entries(tools, loadable(skills), offers.sees_images),
        memory,
        offers.kinds,
        tools.output_cap_chars,
        offers.site_names,
    )
    return with_artifacts(listed, artifact_entries(ARTIFACT_KINDS))


def _memory_note(memory: MemorySettings) -> str:
    # Said in a refusal, so you know the front's estimate holds the index.
    if not memory.enabled:
        return ""
    return f", which counts memory.max_index_tokens of {memory.max_index_tokens}"


def _limit(profile: ModelProfile, run: RunSettings, context: ContextSettings) -> int:
    output = own_output(profile, run.model_max_output)
    return prompt_limit(profile.window, output, context.max_prompt_tokens)


def _too_long(
    skill: ReadSkill, most_chars: int, most_tokens: int, fixed: Rate
) -> str | None:
    results = [("its body", body_text(_loadable(skill)))]
    results += [
        (f"its reference {file}", reference_text(skill.name, file, text))
        for file, text in skill.references
    ]
    for what, text in results:
        if len(text) > most_chars:
            return (
                f"{what} would be a tool result of {len(text)} characters, over"
                f" tools.output_cap_chars of {most_chars}"
            )
        tokens = tokens_at(fixed, len((text + _WARNING).encode("utf-8")))
        if tokens > most_tokens:
            return (
                f"{what} would be a tool result of about {tokens} tokens, over the"
                f" {most_tokens} that context.result_permille gives one result"
            )
    return None


def _files(
    instructions: FileHash | None,
    skills: Sequence[ReadSkill],
    tool_files: Sequence[FileHash],
) -> tuple[FileHash, ...]:
    found = [instructions] if instructions is not None else []
    for skill in skills:
        found.extend(skill.files)
    found.extend(tool_files)
    return tuple(sorted(found))


def _check_front(
    profiles: Mapping[str, ModelProfile],
    run: RunSettings,
    tools: ToolSettings,
    context: ContextSettings,
    memory: MemorySettings,
    offers: Offers,
    own: OwnContext,
) -> None:
    fixed = fixed_rate(context.estimate_bytes_per_token)
    front = _front_tokens(
        run,
        tools,
        context,
        memory,
        offers,
        own.instructions,
        own.skills,
        own.tool_descriptions,
    )
    for name, profile in profiles.items():
        limit = _limit(profile, run, context)
        # The front here is an estimate at the fewest bytes a token covers, so it
        # comes out larger than it is, and half as much again leaves the history
        # more than that. Opening an account asks for twice the front, by then
        # at the rate the model has shown. Asking for twice here would refuse a
        # window of 32,768 tokens, which is what a Mac with less memory can run.
        least = front + front // 2
        if limit < least:
            # The Mac app shows this to someone who has only picked a model.
            raise ValueError(
                f"{name} can take {limit} tokens at once, and Lamplighter needs"
                f" {least} for its instructions, tools and memory. Pick a model"
                " with a larger context window, or shorten your AGENTS.md or skills"
            )
    if own.index_here():
        index = tokens_at(fixed, len(skills_index(own.index_here()).encode("utf-8")))
        if index > context.max_skills_index_tokens:
            raise ValueError(
                f"the skills index is about {index} tokens, over"
                f" context.max_skills_index_tokens of {context.max_skills_index_tokens}"
            )
    for name, profile in profiles.items():
        room = _limit(profile, run, context) - front
        share = room * context.result_permille // 1_000
        if share < _LEAST_RESULT_TOKENS:
            raise ValueError(
                f"context.result_permille gives one result {share} tokens of model"
                f" {name}'s room of {room} after a front of {front}"
                f"{_memory_note(memory)}, under the least of 1,000"
            )
