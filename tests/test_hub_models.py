"""Tests for finding models to download, on a made-up Hugging Face."""

import asyncio

import httpx
import pytest

from lamplighter.app.hub_files import Stop
from lamplighter.app.hub_models import (
    HubModel,
    Linked,
    model_at,
    models_for,
    models_to_start_with,
)
from tests.hub_kit import COMMIT, MadeUpHub, Repo, weights

QWEN = "unsloth/Qwen4-35B-A3B-GGUF"
QWEN_PARTS = "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-0000{}-of-00002.gguf"
GEMMA = "lmstudio-community/made-up-31B-it-GGUF"
OURS = Repo(
    {
        "README.md": b"made up",
        "made-up-31B-it-Q8_0.gguf": weights(80),
        "made-up-31B-it-Q4_K_M.gguf": weights(40),
        "made-up-31B-it-Q3_K_L.gguf": weights(30),
        "mmproj-made-up-31B-it-BF16.gguf": weights(5),
    }
)


def found(hub: MadeUpHub, query: str) -> tuple[HubModel, ...]:
    linked = looked_for(hub, query)
    assert isinstance(linked, Linked), linked
    return linked.models


def stopped(hub: MadeUpHub, query: str) -> Stop:
    stop = looked_for(hub, query)
    assert isinstance(stop, Stop), stop
    return stop


def looked_for(hub: MadeUpHub, query: str) -> Linked | Stop:
    async def ask() -> Linked | Stop:
        async with hub.client() as client:
            return await models_for(client, query)

    return asyncio.run(ask())


def files(model: HubModel) -> list[str]:
    return [file.path for file in model.files]


def test_a_search_gives_each_model_in_one_size() -> None:
    hub = MadeUpHub({GEMMA: OURS, "someone/other-GGUF": Repo({"other.gguf": b"o"})})
    [model] = found(hub, "31b")
    assert model.repo == GEMMA
    assert model.label == "Made Up 31B IT"
    assert files(model) == ["made-up-31B-it-Q4_K_M.gguf"]
    # What it sees images with is downloaded too.
    assert model.projector is not None
    assert model.projector.path == "mmproj-made-up-31B-it-BF16.gguf"
    assert model.size_bytes == 45
    assert (model.window, model.tools, model.needs_account) == (262_144, True, False)
    [listed] = [request for request in hub.asked if request.url.path == "/api/models"]
    assert listed.url.params["sort"] == "downloads"


def started_with(hub: MadeUpHub) -> tuple[HubModel, ...] | Stop:
    async def ask() -> tuple[HubModel, ...] | Stop:
        async with hub.client() as client:
            return await models_to_start_with(client)

    return asyncio.run(ask())


def qwen() -> Repo:
    sizes = {1: 24, 2: 11}
    parts = {QWEN_PARTS.format(n): weights(size) for n, size in sizes.items()}
    return Repo({**parts, "mmproj-F16.gguf": weights(2)})


def test_qwen4_is_first_then_lm_studio_s_own_most_looked_at_first() -> None:
    other = {"someone/other-GGUF": Repo({"other.gguf": b"o"})}
    again = Repo({"Qwen4-35B-A3B-Q4_K_M.gguf": weights(36)})
    theirs = {GEMMA: OURS, "lmstudio-community/Qwen4-35B-A3B-GGUF": again}
    hub = MadeUpHub({**theirs, QWEN: qwen(), **other})
    models = started_with(hub)
    assert not isinstance(models, Stop)
    # Theirs of Qwen4 is the same model, and is left out.
    assert [model.repo for model in models] == [QWEN, GEMMA]
    [listed] = [request for request in hub.asked if request.url.path == "/api/models"]
    assert listed.url.params["sort"] == "trendingScore"


def test_the_popular_ones_are_given_when_qwen4_is_gone() -> None:
    models = started_with(MadeUpHub({GEMMA: OURS}))
    assert not isinstance(models, Stop)
    assert [model.repo for model in models] == [GEMMA]


def test_qwen4_s_table_is_known_to_stay_on_the_disk() -> None:
    copied = "someone/Qwen4-35B-A3B-GGUF"
    models = found(MadeUpHub({QWEN: qwen(), GEMMA: OURS}), "")
    assert [(m.size_bytes, m.table_bytes) for m in models] == [(37, 11), (45, 0)]
    # Anyone may give a file that name, with other weights in it.
    [copy] = found(MadeUpHub({copied: qwen()}), "")
    assert copy.table_bytes == 0


def test_one_model_that_several_people_uploaded_is_given_once() -> None:
    names = ["first/made-up-31B-it-GGUF", GEMMA]
    hub = MadeUpHub(dict.fromkeys(names, OURS))
    assert [model.repo for model in found(hub, "31b")] == names[:1]


@pytest.mark.parametrize(
    ("sizes", "chosen"),
    [
        ({"Q8_0": 80, "Q4_K_S": 38, "Q4_0": 37, "Q2_K": 20}, "Q4_K_S"),
        ({"UD-Q4_K_M": 41, "UD-Q4_K_XL": 44}, "UD-Q4_K_M"),
        ({"BF16": 160, "MXFP4": 40}, "MXFP4"),
        ({"Q8_0": 80, "Q6_K": 60, "Q5_K_M": 50, "Q2_K": 20}, "Q5_K_M"),
        ({"Q8_0": 80, "Q2_K": 20}, "Q8_0"),
        ({"Q2_K": 20, "Q3_K_M": 30, "Q3_K_L": 32}, "Q3_K_L"),
        ({"F16": 160, "BF16": 161, "Q2_K": 20}, "Q2_K"),
        # The model that was made smaller was itself kept in BF16.
        ({"BF16.IQ1_S": 10, "BF16.Q4_K_M": 40}, "BF16.Q4_K_M"),
    ],
)
def test_the_size_chosen_is_the_nearest_to_q4_k_m(
    sizes: dict[str, int], chosen: str
) -> None:
    made = {f"made-up-{size}.gguf": weights(count) for size, count in sizes.items()}
    [model] = found(MadeUpHub({GEMMA: Repo(made)}), "31b")
    assert files(model) == [f"made-up-{chosen}.gguf"]


def test_a_model_in_parts_is_given_with_all_of_them_and_only_whole() -> None:
    parts = {f"Q4/big-Q4_K_M-0000{n}-of-00003.gguf": weights(n) for n in (3, 1, 2)}
    [model] = found(MadeUpHub({GEMMA: Repo(parts)}), "31b")
    assert files(model) == sorted(parts)
    assert model.size_bytes == 6
    del parts["Q4/big-Q4_K_M-00002-of-00003.gguf"]
    assert found(MadeUpHub({GEMMA: Repo(parts)}), "31b") == ()


def test_the_smallest_file_to_see_with_is_chosen() -> None:
    sizes = {"BF16": 9, "Q8_0": 5, "F16": 9}
    made = {f"mmproj-made-up-{size}.gguf": weights(n) for size, n in sizes.items()}
    helpers = {".mmproj-made-up.gguf": b"m", "mmproj-made-up.json": b"m"}
    repo = Repo({"UD-Q4/made-up-Q4_K_M.gguf": weights(40), **made, **helpers})
    [model] = found(MadeUpHub({GEMMA: repo}), "31b")
    assert model.projector is not None
    assert model.projector.path == "mmproj-made-up-Q8_0.gguf"
    [blind] = found(MadeUpHub({GEMMA: Repo({"made-up-Q4_K_M.gguf": b"m"})}), "31b")
    assert blind.projector is None


@pytest.mark.parametrize(
    "repo",
    [
        Repo({"made-up.gguf": b"m"}, template=None),
        Repo({"mmproj-made-up.gguf": b"m", "made-up.imatrix.gguf": b"m"}),
        Repo({"MTP/mtp-made-up-Q4_0.gguf": b"m", "dflash2-made-up-Q4_0.gguf": b"m"}),
        Repo({".made-up.gguf": b"m", "../made-up.gguf": b"m"}),
    ],
)
def test_a_repository_with_nothing_to_chat_with_is_left_out(repo: Repo) -> None:
    assert found(MadeUpHub({GEMMA: repo}), "31b") == ()


def test_a_small_file_that_only_speeds_the_model_up_is_not_taken_for_it() -> None:
    # As in real repositories: only the helper comes in the size looked for
    # first, and nothing in its name says what it is.
    held = {"made-up-MTP-Q4_K_M.gguf": b"h" * 10, "made-up-Q8_0.gguf": b"m" * 100}
    hub = MadeUpHub({GEMMA: Repo(held, numbers=100)})
    [model] = found(hub, "31b")
    assert files(model) == ["made-up-Q8_0.gguf"]
    # A link to the helper leads to the model too.
    link = f"https://huggingface.co/{GEMMA}/blob/main/made-up-MTP-Q4_K_M.gguf"
    [linked] = found(hub, link)
    assert files(linked) == ["made-up-Q8_0.gguf"]


@pytest.mark.parametrize("architecture", ["dflash", "eagle3", "made-assistant"])
def test_a_repository_of_helpers_alone_is_left_out(architecture: str) -> None:
    for name in ("Draft-Q4_K_M", "LiLiCorr"):
        held = {f"Made-Up-31B-{name}.gguf": b"h" * 50}
        helpers = Repo(held, architecture=architecture, numbers=100)
        assert found(MadeUpHub({GEMMA: helpers}), "31b") == ()


def test_a_model_is_given_though_the_site_read_the_helper_beside_it() -> None:
    # 80 bits for each number of the helper, so this file is not the helper.
    beside = Repo(
        {"Made-Up-31B-DFlash-Q4_K_M.gguf": b"m" * 1000},
        architecture="dflash",
        numbers=100,
    )
    # A small model whose size could be a helper's, and that is not named one.
    small = Repo({"Tiny-31b.gguf": b"m" * 100}, architecture="dflash", numbers=100)
    models = found(MadeUpHub({"a/31b-one": beside, "a/31b-two": small}), "31b")
    assert [model.repo for model in models] == ["a/31b-one", "a/31b-two"]


def test_a_model_without_tools_or_behind_an_account_is_given_as_such() -> None:
    plain = Repo({"plain.gguf": b"p"}, template="{{ messages }}", window=None)
    kept = Repo({"kept.gguf": b"k"}, gated="manual")
    first, second = found(MadeUpHub({"a/31b-one": plain, "a/31b-two": kept}), "31b")
    assert (first.tools, first.window, first.needs_account) == (False, None, False)
    assert (second.tools, second.needs_account) == (True, True)


@pytest.mark.parametrize(
    ("name", "job"),
    [
        ("a/made-up-one", "feature-extraction"),
        ("a/made-up-one", "text-ranking"),
        ("a/made-up-one", "text-to-image"),
        ("a/made-up-one", "automatic-speech-recognition"),
        ("a/Made-Up-Embedding-GGUF", "text-generation"),
        ("a/made-up-reranker", "text-generation"),
    ],
)
def test_a_model_that_does_not_chat_is_given_as_one_without_tools(
    name: str, job: str
) -> None:
    [model] = found(MadeUpHub({name: Repo({"m.gguf": b"m"}, job=job)}), "made-up")
    assert not model.tools


@pytest.mark.parametrize(
    "link",
    [
        GEMMA,
        f"https://huggingface.co/{GEMMA}",
        f"huggingface.co/{GEMMA}/tree/main",
        f"https://hf.co/{GEMMA}?library=llama.cpp",
        f"{GEMMA}:Q4_K_M",
    ],
)
def test_a_link_gives_that_model_alone(link: str) -> None:
    hub = MadeUpHub({"first/made-up-31B-it-GGUF": OURS, GEMMA: OURS})
    [model] = found(hub, link)
    assert (model.repo, model.revision) == (GEMMA, COMMIT)
    assert "/api/models" not in hub.paths()


def test_a_link_to_a_file_takes_that_file() -> None:
    hub = MadeUpHub({GEMMA: OURS})
    name = "made-up-31B-it-Q8_0.gguf"
    link = f"https://huggingface.co/{GEMMA}/blob/main/{name}?download=true"
    [model] = found(hub, link)
    assert files(model) == [name]


def test_a_link_to_a_model_in_another_form_searches_for_its_name() -> None:
    maker = Repo({"model.safetensors": b"m"})
    hub = MadeUpHub({"maker/made-up-31B-it": maker, GEMMA: OURS})
    assert [model.repo for model in found(hub, "maker/made-up-31B-it")] == [GEMMA]
    assert found(hub, "nobody/nothing") == ()


def test_a_link_gives_the_files_made_from_that_model_before_a_search() -> None:
    maker = Repo({"model.safetensors": b"m"})
    named_else = Repo({"another-name-Q4_K_M.gguf": b"g"}, made_from="maker/made-up-31B")
    repos = {"maker/made-up-31B": maker, "other/renamed": named_else, GEMMA: OURS}
    models = found(MadeUpHub(repos), "https://huggingface.co/maker/made-up-31B")
    assert [model.repo for model in models] == ["other/renamed"]


@pytest.mark.parametrize(
    ("repo", "why"),
    [
        (Repo({"pytorch_model.bin": b"m"}), "no_gguf"),
        (Repo({"mmproj-made-up.gguf": b"m"}), "no_gguf"),
        (Repo({"speech.nemo": b"m"}, job="automatic-speech-recognition"), "not_chat"),
        (Repo({"reads.gguf": b"m"}, template=None), "not_chat"),
        (None, "no_such"),
    ],
)
def test_a_link_that_leads_to_nothing_says_why(repo: Repo | None, why: str) -> None:
    hub = MadeUpHub({} if repo is None else {"maker/made-up-1B": repo})
    assert looked_for(hub, "maker/made-up-1B") == Linked((), why_none=why)  # type: ignore[arg-type]


def test_words_that_lead_to_nothing_give_no_why() -> None:
    assert looked_for(MadeUpHub({}), "made up") == Linked(())


@pytest.mark.parametrize("more", ["", "/", "/models", "?sort=likes"])
def test_a_link_to_someone_s_page_gives_their_models(more: str) -> None:
    hub = MadeUpHub({"maker/first": OURS, "other/maker-of-none": OURS})
    models = found(hub, f"https://huggingface.co/maker{more}")
    assert [model.repo for model in models] == ["maker/first"]


@pytest.mark.parametrize("lost", ["", "/tree/"])
def test_a_link_the_site_did_not_answer_for_is_a_stop(lost: str) -> None:
    hub = MadeUpHub({GEMMA: OURS}, status={f"/api/models/{GEMMA}{lost}": 503})
    assert stopped(hub, GEMMA).passing


def test_a_link_is_not_said_to_lead_to_nothing_when_no_search_was_answered() -> None:
    repo = Repo({"model.bin": b"m"})
    hub = MadeUpHub({"maker/made-up-1B": repo}, busy_lists=True)
    assert stopped(hub, "maker/made-up-1B").passing


def test_a_site_that_does_not_answer_is_a_stop_that_passes() -> None:
    lost = stopped(MadeUpHub({}, gone=True), "31b")
    assert lost.passing and "made-up lost network" in lost.message
    assert stopped(MadeUpHub({}, gone=True), GEMMA).passing
    busy = MadeUpHub({GEMMA: OURS}, status={"/api/models": 429})
    assert stopped(busy, "31b").passing
    assert not stopped(MadeUpHub({}, status={"/api/models": 400}), "31b").passing
    # A link is not looked for by its name while its own page is only busy.
    busy = MadeUpHub({GEMMA: OURS}, status={f"/api/models/{GEMMA}": 503})
    assert stopped(busy, GEMMA).passing


def test_a_model_that_is_not_answered_for_is_left_out_of_a_list() -> None:
    hub = MadeUpHub({"a/31b-one": OURS, GEMMA: OURS})
    hub.status[f"/api/models/{GEMMA}"] = 500
    assert [model.repo for model in found(hub, "31b")] == ["a/31b-one"]


@pytest.mark.parametrize("body", [b"<html>", b"{}", b'"text"'])
def test_an_answer_in_another_form_is_a_stop(body: bytes) -> None:
    async def ask() -> object:
        answer = httpx.MockTransport(lambda _: httpx.Response(200, content=body))
        async with httpx.AsyncClient(transport=answer) as client:
            return await models_for(client, "31b")

    assert isinstance(asyncio.run(ask()), Stop)


def test_a_file_that_is_not_in_the_repository_is_a_stop() -> None:
    async def ask() -> object:
        async with MadeUpHub({GEMMA: OURS}).client() as client:
            return await model_at(client, GEMMA, "other.gguf")

    gone = asyncio.run(ask())
    assert isinstance(gone, Stop) and not gone.passing


def test_a_model_whose_numbers_the_site_did_not_count_is_given() -> None:
    uncounted = Repo({"made-up-31b-Q4_K_M.gguf": b"m"}, numbers=0)
    assert len(found(MadeUpHub({GEMMA: uncounted}), "31b")) == 1
