"""The config ids: one hash over the thirteen parts of a run, and one without its place.

Each pinned value was checked by running sha256sum on the saved JSON text.
"""

import dataclasses
from dataclasses import dataclass

from lamplighter.core import (
    CLAIMS_REF,
    ContextSettings,
    MemorySettings,
    NamedModel,
    PolicySettings,
    Prices,
    Route,
    Rule,
    RunSettings,
    config_id,
    portable_config_id,
)
from lamplighter.ports import CheckRef, JsonObject, ModelProfile, ToolEntry, ToolSpec


@dataclass(frozen=True, slots=True)
class LocalEntry:
    """A made-up entry for a model on this Mac, with fields the core never reads."""

    name: str
    profile: ModelProfile
    weights_sha256: str
    server: str


MODEL = ModelProfile(
    adapter="anthropic",
    model="made-up-1",
    max_output=2_000,
    tool_calls=True,
    cache_hints=4,
    count_error_permille=50,
    window=200_000,
    concurrent_requests=4,
    stays_on_mac=False,
)
PRICES = Prices(
    input_uncached=4_000_000, cache_read=200_000, cache_write=5_000_000, output=1
)
LOCAL = LocalEntry(
    name="local",
    profile=dataclasses.replace(
        MODEL,
        adapter="openai_chat",
        model="local",
        cache_hints=0,
        window=65_536,
        stays_on_mac=True,
    ),
    weights_sha256="0" * 64,
    server="llama.cpp b12826",
)
MODELS: tuple[object, ...] = (NamedModel("frontier", MODEL, PRICES), LOCAL)
ROUTES = (
    Route("private", "private", ("local",)),
    Route("default", "always", ("local", "frontier")),
)
RUN = RunSettings(
    system="You are a made-up helper.",
    max_steps=40,
    max_seconds=1_200,
    max_tokens=1_000_000,
    max_micro_dollars=1_000_000,
    model_max_output=1_000,
    model_deadline_ms=600_000,
    model_retries=2,
    cancel_bound_ms=800,
)
WAIT = ToolSpec(
    name="wait",
    description="Wait.",
    arguments_schema={
        "type": "object",
        "properties": {"seconds": {"type": "number", "maximum": 0.5}},
    },
)
ENTRY = ToolEntry(
    spec=WAIT,
    action_class="read",
    output_cap=30_000,
    taints=False,
    outward=False,
    outside=False,
)
TOOL_SETTINGS: JsonObject = {
    "work_dir": "/made-up/work",
    "scratch_dir": "/made-up/scratch",
    "shell_path": "/usr/bin:/bin",
    "shell_default_seconds": 120,
    "shell_max_seconds": 600,
    "output_cap_chars": 30_000,
    "fetch_max_bytes": 5_242_880,
    "fetch_seconds": 30,
}
WALL: JsonObject = {"adapter": "seatbelt", "profile_sha256": "a" * 64}
CONTEXT = ContextSettings(
    own_dir="/made-up/own",
    max_prompt_tokens=100_000,
    keep_recent_permille=250,
    after_reduction_permille=500,
    result_permille=250,
    pinned_user_permille=125,
    summary_max_output=8_000,
    estimate_bytes_per_token=2,
    max_instructions_tokens=4_000,
    max_skills_index_tokens=2_000,
)
OWN_FILES = (
    ("AGENTS.md", "1" * 64),
    ("skills/made-up/SKILL.md", "2" * 64),
    ("skills/made-up/references/notes.md", "3" * 64),
)
POLICY = PolicySettings(
    approval_minutes=30,
    rules=(
        Rule(id="reads", decision="allow", action_class="read"),
        Rule(id="tests", decision="allow", tool="shell", command=("uv", "run", "*")),
    ),
)
MEMORY = MemorySettings(
    enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
)
# Worked out once from the saved JSON text of the thirteen, checked by running
# sha256sum on that text, and pinned here, so a change to how the id is
# made shows up as a change to this value.
PINNED = "7f1f2bc5d8c8e17ff3a37e1ac7a23ef017645bf69f8166273ab3f22513df9f40"
# The portable id of the same nine, without the wall, the three settings
# of where it runs and the path of your own folder, worked out and checked
# the same way.
PORTABLE_PINNED = "05b4a57b3c148ae73fa94545babd53db933962cf463071acbedfdc74bb6031b1"


def made(
    models: tuple[object, ...] = MODELS,
    routes: tuple[Route, ...] = ROUTES,
    run: RunSettings = RUN,
    tools: tuple[ToolEntry, ...] = (ENTRY,),
    tool_settings: JsonObject = TOOL_SETTINGS,
    wall: JsonObject = WALL,
    private: bool = False,
    context: ContextSettings = CONTEXT,
    own_files: tuple[tuple[str, str], ...] = OWN_FILES,
    policy: PolicySettings = POLICY,
    memory: MemorySettings = MEMORY,
    check: CheckRef = CLAIMS_REF,
    max_repairs: int = 0,
) -> str:
    return config_id(
        models,
        routes,
        run,
        tools,
        tool_settings,
        wall,
        private,
        context,
        own_files,
        policy,
        memory,
        check,
        max_repairs,
    )


def models_changed() -> list[tuple[object, ...]]:
    """Give the made-up models with one thing changed in each."""
    frontier = NamedModel("frontier", MODEL, PRICES)
    return [
        (
            dataclasses.replace(
                frontier, profile=dataclasses.replace(MODEL, max_output=2_001)
            ),
            LOCAL,
        ),
        (
            dataclasses.replace(frontier, prices=dataclasses.replace(PRICES, output=2)),
            LOCAL,
        ),
        (frontier, dataclasses.replace(LOCAL, weights_sha256="1" * 64)),
        (frontier, dataclasses.replace(LOCAL, server="llama.cpp b12827")),
        (
            frontier,
            dataclasses.replace(
                LOCAL, profile=dataclasses.replace(LOCAL.profile, window=32_768)
            ),
        ),
        (
            frontier,
            dataclasses.replace(
                LOCAL, profile=dataclasses.replace(LOCAL.profile, stays_on_mac=False)
            ),
        ),
        (LOCAL, frontier),
    ]


def policies_changed() -> list[PolicySettings]:
    """Give the made-up policy with one thing changed in each."""
    reads, tests = POLICY.rules
    return [
        dataclasses.replace(POLICY, approval_minutes=31),
        dataclasses.replace(POLICY, rules=(tests, reads)),
        dataclasses.replace(POLICY, rules=(reads,)),
        dataclasses.replace(
            POLICY, rules=(dataclasses.replace(reads, id="read"), tests)
        ),
        dataclasses.replace(
            POLICY, rules=(dataclasses.replace(reads, decision="ask"), tests)
        ),
        dataclasses.replace(
            POLICY, rules=(dataclasses.replace(reads, tool="x"), tests)
        ),
        dataclasses.replace(
            POLICY, rules=(reads, dataclasses.replace(tests, command=("uv", "*")))
        ),
        dataclasses.replace(
            POLICY, rules=(reads, dataclasses.replace(tests, action_class="read"))
        ),
    ]


def own_files_changed() -> list[tuple[tuple[str, str], ...]]:
    """Give the made-up files of your own folder with one thing changed in each.

    The last one moves a file from one skill to another with its bytes the
    same, which only the path tells apart.
    """
    instructions, skill, reference = OWN_FILES
    return [
        (("AGENTS.md", "4" * 64), skill, reference),
        (skill, reference),
        (instructions, skill),
        (instructions, skill, ("skills/other/references/notes.md", "3" * 64)),
    ]


def routes_changed() -> list[tuple[Route, ...]]:
    """Give the made-up routes with one thing changed in each."""
    private, default = ROUTES
    return [
        (private, dataclasses.replace(default, models=("frontier", "local"))),
        (private, dataclasses.replace(default, id="ordinary")),
        (dataclasses.replace(private, id="secret"), default),
        (default,),
    ]


def test_the_id_of_known_settings_is_the_pinned_value() -> None:
    assert made() == PINNED


def memories_changed() -> list[MemorySettings]:
    """Give the made-up memory settings with one thing changed in each."""
    return [
        dataclasses.replace(MEMORY, enabled=False),
        dataclasses.replace(MEMORY, max_index_tokens=2_001),
        dataclasses.replace(MEMORY, recall_max=11),
        dataclasses.replace(MEMORY, max_per_run=9),
    ]


def test_a_change_to_any_of_the_thirteen_gives_another_id() -> None:
    changed = [
        *(made(models=models) for models in models_changed()),
        *(made(routes=routes) for routes in routes_changed()),
        made(run=dataclasses.replace(RUN, max_steps=41)),
        made(run=dataclasses.replace(RUN, system="Hi.")),
        made(tools=()),
        made(
            tools=(
                dataclasses.replace(
                    ENTRY, spec=dataclasses.replace(WAIT, name="pause")
                ),
            )
        ),
        made(tools=(dataclasses.replace(ENTRY, action_class="irreversible"),)),
        made(tools=(dataclasses.replace(ENTRY, output_cap=26_000),)),
        made(tools=(dataclasses.replace(ENTRY, taints=True),)),
        made(tools=(dataclasses.replace(ENTRY, outward=True),)),
        made(tools=(dataclasses.replace(ENTRY, outside=True),)),
        made(tools=(dataclasses.replace(ENTRY, standing=True),)),
        made(tool_settings={**TOOL_SETTINGS, "work_dir": "/made-up/moved"}),
        made(wall={**WALL, "os_version": "26.5.1"}),
        made(wall={**WALL, "profile_sha256": "b" * 64}),
        made(private=True),
        made(context=dataclasses.replace(CONTEXT, result_permille=200)),
        made(context=dataclasses.replace(CONTEXT, own_dir="/made-up/other")),
        *(made(own_files=files) for files in own_files_changed()),
        *(made(policy=policy) for policy in policies_changed()),
        *(made(memory=memory) for memory in memories_changed()),
        made(check=CheckRef("notes-tidy", "a" * 64)),
        made(check=CheckRef("notes-tidy", "b" * 64)),
        made(check=CheckRef("csv-total", "a" * 64)),
        made(max_repairs=2),
    ]
    assert made() not in changed
    assert len(set(changed)) == len(changed)


def test_the_same_settings_always_give_the_same_id() -> None:
    again = RunSettings(**dataclasses.asdict(RUN))
    assert made(run=again) == made()


def portable(
    models: tuple[object, ...] = MODELS,
    routes: tuple[Route, ...] = ROUTES,
    run: RunSettings = RUN,
    tools: tuple[ToolEntry, ...] = (ENTRY,),
    tool_settings: JsonObject = TOOL_SETTINGS,
    context: ContextSettings = CONTEXT,
    own_files: tuple[tuple[str, str], ...] = OWN_FILES,
    policy: PolicySettings = POLICY,
    memory: MemorySettings = MEMORY,
) -> str:
    return portable_config_id(
        models, routes, run, tools, tool_settings, context, own_files, policy, memory
    )


def test_the_portable_id_of_known_settings_is_the_pinned_value() -> None:
    assert portable() == PORTABLE_PINNED


def test_one_settings_file_on_two_folders_gives_one_portable_id_and_two_full_ids() -> (
    None
):
    elsewhere: JsonObject = {
        **TOOL_SETTINGS,
        "work_dir": "/made-up/trial-2/box/work",
        "scratch_dir": "/made-up/trial-2/box/scratch",
    }
    container: JsonObject = {"adapter": "container", "network": "none"}
    assert portable(tool_settings=elsewhere) == portable()
    assert made(tool_settings=elsewhere, wall=container) != made()
    assert len(portable()) == 64 and portable() != made()


def test_the_folders_the_path_and_the_wall_are_not_in_the_portable_id() -> None:
    for key, value in (
        ("work_dir", "/made-up/moved"),
        ("scratch_dir", "/made-up/elsewhere"),
        ("shell_path", "/usr/local/bin:/usr/bin:/bin"),
    ):
        assert portable(tool_settings={**TOOL_SETTINGS, key: value}) == portable()
    moved = dataclasses.replace(CONTEXT, own_dir="/var/empty")
    assert portable(context=moved) == portable()


def test_a_change_to_any_of_the_nine_gives_another_portable_id() -> None:
    changed = [
        *(portable(models=models) for models in models_changed()),
        *(portable(routes=routes) for routes in routes_changed()),
        portable(run=dataclasses.replace(RUN, max_steps=1)),
        portable(run=dataclasses.replace(RUN, system="Hi.")),
        portable(tools=()),
        portable(tools=(dataclasses.replace(ENTRY, taints=True),)),
        portable(tools=(dataclasses.replace(ENTRY, outward=True),)),
        portable(tools=(dataclasses.replace(ENTRY, outside=True),)),
        portable(tools=(dataclasses.replace(ENTRY, standing=True),)),
        portable(tool_settings={**TOOL_SETTINGS, "shell_default_seconds": 60}),
        portable(tool_settings={**TOOL_SETTINGS, "fetch_seconds": 31}),
        portable(context=dataclasses.replace(CONTEXT, max_prompt_tokens=12_000)),
        *(portable(own_files=files) for files in own_files_changed()),
        *(portable(policy=policy) for policy in policies_changed()),
        *(portable(memory=memory) for memory in memories_changed()),
    ]
    assert portable() not in changed
    assert len(set(changed)) == len(changed)
