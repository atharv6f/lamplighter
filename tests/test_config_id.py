"""The config ids: one hash over the parts of a run, and one without its place.

Each pinned value was checked by running sha256sum on the saved JSON text.
"""

import dataclasses
from dataclasses import dataclass

from lamplighter.core import (
    CLAIMS_REF,
    ContextSettings,
    GrantedSet,
    MemorySettings,
    PolicySettings,
    Prices,
    Route,
    Rule,
    RunSettings,
    SubRunSettings,
    config_id,
)
from lamplighter.ports import (
    CheckRef,
    JsonObject,
    LookUp,
    ModelProfile,
    SendRule,
    ToolEntry,
    ToolSpec,
)


@dataclass(frozen=True, slots=True)
class HostedEntry:
    """A hosted model's entry of the settings, as the id is made from it."""

    name: str
    profile: ModelProfile
    prices: Prices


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
MODELS: tuple[object, ...] = (HostedEntry("frontier", MODEL, PRICES), LOCAL)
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
    ladder_share_permille=500,
)
WAIT = ToolSpec(
    name="wait",
    description="Wait.",
    arguments_schema={
        "type": "object",
        "properties": {"seconds": {"type": "number", "maximum": 0.5}},
    },
)
SENDS = SendRule("channel", ("text",), LookUp("club__find", "query", "Name:", "ID:"))
OTHER_PLACE = dataclasses.replace(SENDS, to="thread")
ENTRY = ToolEntry(
    spec=WAIT,
    action_class="read",
    output_cap=30_000,
    taints=False,
    outward=False,
    outside=False,
    seen_by_others=False,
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
SUB_RUNS = SubRunSettings(offered=True)
OFFERED = ("explore",)
# The texts the code puts in every front, made up.
FIXED = ("Made-up order of authority.", "Made-up facts.")
# Worked out once from the saved JSON text of the parts, with no browser
# and no connector sets, checked by running sha256sum on that text, and
# pinned here, so a change to how the id is made shows up as a change to
# this value.
PINNED = "33e068d1df013e5807df371c9e83dd15f32883cfd90ea213dd3c383693df0abb"


def made(
    models: tuple[object, ...] = MODELS,
    routes: tuple[Route, ...] = ROUTES,
    run: RunSettings = RUN,
    tools: tuple[ToolEntry, ...] = (ENTRY,),
    tool_settings: JsonObject = TOOL_SETTINGS,
    wall: JsonObject = WALL,
    kept_here: bool = False,
    context: ContextSettings = CONTEXT,
    own_files: tuple[tuple[str, str], ...] = OWN_FILES,
    policy: PolicySettings = POLICY,
    memory: MemorySettings = MEMORY,
    sub_runs: SubRunSettings = SUB_RUNS,
    offered: tuple[str, ...] = OFFERED,
    browser: JsonObject | None = None,
    connector_sets: tuple[GrantedSet, ...] = (),
    preloaded_sets: tuple[str, ...] = (),
    check: CheckRef = CLAIMS_REF,
    max_repairs: int = 0,
    fixed_texts: tuple[str, ...] = FIXED,
) -> str:
    return config_id(
        models,
        routes,
        run,
        tools,
        tool_settings,
        wall,
        kept_here,
        context,
        own_files,
        policy,
        memory,
        sub_runs,
        offered,
        browser,
        connector_sets,
        preloaded_sets,
        check,
        max_repairs,
        fixed_texts,
    )


def models_changed() -> list[tuple[object, ...]]:
    """Give the made-up models with one thing changed in each."""
    frontier = HostedEntry("frontier", MODEL, PRICES)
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
    kept_here, default = ROUTES
    return [
        (kept_here, dataclasses.replace(default, models=("frontier", "local"))),
        (kept_here, dataclasses.replace(default, id="ordinary")),
        (dataclasses.replace(kept_here, id="secret"), default),
        (default,),
    ]


def test_the_id_of_known_settings_is_the_pinned_value() -> None:
    # With no browser, the id is that of the same parts before there was one.
    assert made() == PINNED


def memories_changed() -> list[MemorySettings]:
    """Give the made-up memory settings with one thing changed in each."""
    return [
        dataclasses.replace(MEMORY, enabled=False),
        dataclasses.replace(MEMORY, max_index_tokens=2_001),
        dataclasses.replace(MEMORY, recall_max=11),
        dataclasses.replace(MEMORY, max_per_run=9),
    ]


NOTES = GrantedSet("notes", "Tools of notes.", ("notes__add", "notes__find"))


def sets_changed() -> list[tuple[GrantedSet, ...]]:
    """Give made-up connector sets, each a change from the one before or from none.

    No sets gives the pinned id, since a run with none leaves the part out.
    """
    find = GrantedSet("notes.find", "Find notes.", ("notes__find",))
    return [
        (NOTES,),
        (dataclasses.replace(NOTES, about="Made-up notes."),),
        (dataclasses.replace(NOTES, tools=("notes__find",)),),
        (dataclasses.replace(NOTES, tools=("notes__add",)), find),
    ]


def test_a_change_to_any_part_gives_another_id() -> None:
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
        made(tools=(dataclasses.replace(ENTRY, seen_by_others=True),)),
        made(tools=(dataclasses.replace(ENTRY, saves_first=True),)),
        made(tools=(dataclasses.replace(ENTRY, checked_first=True),)),
        made(tools=(dataclasses.replace(ENTRY, sends=SENDS),)),
        made(tools=(dataclasses.replace(ENTRY, sends=OTHER_PLACE),)),
        made(tool_settings={**TOOL_SETTINGS, "work_dir": "/made-up/moved"}),
        made(wall={**WALL, "os_version": "26.5.1"}),
        made(wall={**WALL, "profile_sha256": "b" * 64}),
        made(kept_here=True),
        made(context=dataclasses.replace(CONTEXT, result_permille=200)),
        made(context=dataclasses.replace(CONTEXT, own_dir="/made-up/other")),
        *(made(own_files=files) for files in own_files_changed()),
        *(made(policy=policy) for policy in policies_changed()),
        *(made(memory=memory) for memory in memories_changed()),
        made(sub_runs=SubRunSettings(offered=False)),
        made(offered=()),
        made(offered=("explore", "read_pages")),
        made(browser={"image": "made-up/browser@sha256:" + "a" * 64}),
        made(browser={"image": "made-up/browser@sha256:" + "b" * 64}),
        *(made(connector_sets=sets) for sets in sets_changed()),
        made(connector_sets=(NOTES,), preloaded_sets=("notes",)),
        made(check=CheckRef("notes-tidy", "a" * 64)),
        made(check=CheckRef("notes-tidy", "b" * 64)),
        made(check=CheckRef("csv-total", "a" * 64)),
        made(max_repairs=2),
        made(fixed_texts=("Made-up order of authority.", "Other made-up facts.")),
        made(fixed_texts=("Made-up order of authority.",)),
    ]
    assert made() not in changed
    assert len(set(changed)) == len(changed)


def test_a_tool_that_may_run_beside_others_gives_the_same_id() -> None:
    assert made(tools=(dataclasses.replace(ENTRY, beside_others=True),)) == made()


def test_the_same_settings_always_give_the_same_id() -> None:
    again = RunSettings(**dataclasses.asdict(RUN))
    assert made(run=again) == made()


def test_what_always_asks_in_an_account_is_part_of_the_id() -> None:
    plain = GrantedSet("notes", "Notes.", ("notes__add",))
    asks = dataclasses.replace(plain, always_ask=("notes__add",))
    assert made(connector_sets=(plain,)) != made(connector_sets=(asks,))
