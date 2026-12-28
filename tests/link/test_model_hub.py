"""Models on Hugging Face through the link: looked for, downloaded, and deleted."""

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from lamplighter.adapters import FakeModelServers
from lamplighter.app.app_models import AppModelsParts
from lamplighter.app.hub_files import SPARE_DISK_BYTES
from lamplighter.app.link import LinkService, OwnParts, WireSources
from lamplighter.app.link.app_models import model_on_apps
from lamplighter.app.link.chat_parts import ChatParts, DayUse
from lamplighter.app.link.model_hub import (
    MARKS,
    model_downloads,
    model_search,
    model_suggest,
)
from lamplighter.app.link.wire_model_hub import wire_model_hub
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.model_downloads import (
    Download,
    DownloadParts,
    ModelDownloads,
    ModelHub,
)
from lamplighter.app.suggested_models import QWEN4, suggested_for
from lamplighter.ports import FoundModel
from lamplighter.ports.owner_records import (
    ModelDownload,
    ModelDownloadsParams,
    ModelDownloadsReturns,
    ModelOffer,
    ModelOnAppsParams,
    ModelOnAppsReturns,
    ModelSearchParams,
    ModelSearchReturns,
    ModelSuggestParams,
    ModelSuggestReturns,
    Status,
)
from tests.hub_kit import MadeUpHub, Repo, weights
from tests.link.test_link_service import FACTS_AT_START, STATUS
from tests.link.test_models import listed
from tests.link.version_kit import (
    VersionLink,
    done,
    refused,
    version_link,
    version_stores,
)
from tests.test_tried_server import PacedClock

REPO = "lmstudio-community/made-up-31B-GGUF"
FILE = "made-up-31B-Q4_K_M.gguf"
MEMORY = 1_000


def site(**more: Repo) -> MadeUpHub:
    return MadeUpHub({REPO: Repo({FILE: weights(500)}), **more})


def link_on(
    tmp_path: Path,
    hub: MadeUpHub,
    here: bool = True,
    chat: ChatParts | None = None,
    memory: int = MEMORY,
    free: int = SPARE_DISK_BYTES * 2,
) -> VersionLink:
    folder = tmp_path / "downloads"
    parts = DownloadParts(hub.client, PacedClock(), folder, lambda _: free)
    own = ModelHub(hub.client, ModelDownloads(parts), memory)
    model = FoundModel(str(path(tmp_path)), "Made Up", 500, 262_144, True, True)
    files = (model,) if here else ()
    apps = AppModelsParts(
        FakeModelServers(()), lambda: files, (), memory, own.downloads.coming
    )
    stores = version_stores(tmp_path)
    link = version_link(
        tmp_path, stores=stores, more=[own, apps, *(() if chat is None else (chat,))]
    )
    link.draft_put_in_use()
    return link


def path(tmp_path: Path) -> Path:
    return tmp_path / "downloads" / REPO / FILE


def searched(link: VersionLink, words: str) -> object:
    params = ModelSearchParams(words=words)
    return asyncio.run(model_search(link.context, params))


def offers(link: VersionLink, words: str = "") -> tuple[ModelOffer, ...]:
    found = searched(link, words)
    assert isinstance(found, ModelSearchReturns), found
    return found.offers


def downloads(link: VersionLink) -> ModelDownloadsReturns:
    found = asyncio.run(model_downloads(link.context, ModelDownloadsParams()))
    assert isinstance(found, ModelDownloadsReturns)
    return found


def on_apps(link: VersionLink) -> ModelOnAppsReturns:
    found = asyncio.run(model_on_apps(link.context, ModelOnAppsParams()))
    assert isinstance(found, ModelOnAppsReturns)
    return found


def test_a_link_to_a_model_nobody_made_to_run_here_says_so(tmp_path: Path) -> None:
    hub = site(**{"a/made-up-old": Repo({"pytorch_model.bin": b"m"})})
    found = searched(link_on(tmp_path, hub), "https://huggingface.co/a/made-up-old")
    assert isinstance(found, ModelSearchReturns)
    assert (found.offers, found.why_none) == ((), "no_gguf")


def test_a_search_offers_models_with_why_one_cannot_be_used(tmp_path: Path) -> None:
    more = {
        "a/31b-big": Repo({"big.gguf": weights(601)}),
        "a/31b-deaf": Repo({"deaf.gguf": b"d"}, template="{{ messages }}"),
        "a/31b-kept": Repo({"kept.gguf": b"k"}, gated="manual"),
        "a/31b-short": Repo({"short.gguf": b"s"}, window=8_192),
        "a/31b-unsaid": Repo({"unsaid.gguf": b"u"}, window=None),
    }
    link = link_on(tmp_path, site(**more))
    first, *others = offers(link, " 31b ")
    assert first == ModelOffer(
        repo=REPO,
        file=FILE,
        name=str(path(tmp_path)),
        label="Made Up 31B",
        size_bytes=500,
        here=False,
    )
    assert {offer.label: offer.unfit for offer in others} == {
        "Big": "too_big",
        "Deaf": "no_tools",
        "Kept": "needs_account",
        "Short": "small_window",
        "Unsaid": None,
    }
    path(tmp_path).parent.mkdir(parents=True)
    path(tmp_path).write_bytes(b"made up")
    assert offers(link, "31b")[0].here


def test_with_no_words_a_short_list_of_those_that_fit_is_given(tmp_path: Path) -> None:
    names = [f"lmstudio-community/model-{letter}" for letter in "abcdefghij"]
    more = {name: Repo({f"{name[-7:]}.gguf": b"m"}) for name in names}
    big = {"lmstudio-community/big": Repo({"big.gguf": weights(601)})}
    hub = MadeUpHub({**big, **more})
    assert [offer.repo for offer in offers(link_on(tmp_path, hub), " ")] == names[:8]


@pytest.mark.parametrize(("held", "offered"), [(600, True), (601, False)])
def test_qwen4_is_offered_first_where_what_it_holds_in_memory_fits(
    tmp_path: Path, held: int, offered: bool
) -> None:
    qwen = "unsloth/Qwen4-35B-A3B-GGUF"
    part = "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-0000{}-of-00002.gguf"
    sizes = {1: held, 2: 300}
    files = {part.format(n): weights(size) for n, size in sizes.items()}
    link = link_on(tmp_path, site(**{qwen: Repo(files)}))
    assert [offer.repo for offer in offers(link)] == [qwen] * offered + [REPO]
    # On its way it is as fit to be used as it was to be offered.
    link.act("model.download", repo=qwen, file=part.format(1))
    name = downloads(link).downloads[0].name
    given = {"use": "main", "app": "lamplighter", "name": name}
    chosen = link.act("model.assign_from_app", **given, rev=listed(link).rev)
    if offered:
        done(chosen)
    else:
        refused(chosen, "bad_request")


def test_a_search_that_cannot_be_made_is_refused(tmp_path: Path) -> None:
    lost = link_on(tmp_path, MadeUpHub({}, gone=True))
    refused(searched(lost, "31b"), "hugging_face_down")
    refused(searched(lost, "x" * 301), "bad_request")


def test_a_download_is_listed_until_it_is_cancelled(tmp_path: Path) -> None:
    link = link_on(tmp_path, site())
    name = str(path(tmp_path))
    empty = downloads(link)
    assert empty.downloads == ()
    assert link.act("model.download", repo=REPO, file=FILE) == {
        "name": name,
        "at_pos": 0,
    }
    begun = downloads(link)
    [shown] = begun.downloads
    assert shown == ModelDownload(
        name=name,
        repo=REPO,
        file=FILE,
        label="Made Up 31B",
        size_bytes=500,
        done_bytes=0,
        state="downloading",
    )
    assert begun.rev != empty.rev

    async def mark() -> object:
        return await MARKS["downloads"](link.context)

    assert asyncio.run(mark()) == begun.rev
    assert link.act("model.cancel_download", name=name) == {"at_pos": 0}
    assert downloads(link).rev == empty.rev
    refused(link.act("model.cancel_download", name=name), "no_such")


def test_a_model_on_its_way_can_be_chosen_before_it_is_here(tmp_path: Path) -> None:
    link = link_on(tmp_path, site(), here=False)
    name = str(path(tmp_path))
    given = {"use": "main", "app": "lamplighter", "name": name}
    unknown = link.act("model.assign_from_app", **given, rev=listed(link).rev)
    refused(unknown, "changed_since_shown")
    link.act("model.download", repo=REPO, file=FILE)
    assert downloads(link).downloads[0].model is None
    before = downloads(link).rev
    chosen = link.act("model.assign_from_app", **given, rev=listed(link).rev)
    done(chosen)
    [shown] = downloads(link).downloads
    assert shown.model == "made-up-31b"
    assert downloads(link).rev != before
    # The list of what is here leaves it to the list of downloads.
    assert on_apps(link).apps == ()


@pytest.mark.parametrize(
    ("gone", "repo", "reason"),
    [
        (True, REPO, "hugging_face_down"),
        (False, "maker/not-there", "no_such"),
        (False, "maker/kept", "bad_request"),
    ],
)
def test_a_model_that_cannot_be_had_is_refused_at_once(
    tmp_path: Path, gone: bool, repo: str, reason: str
) -> None:
    kept = Repo({FILE: weights(500)}, gated="manual")
    hub = site(**{"maker/kept": kept})
    hub.gone = gone
    link = link_on(tmp_path, hub)
    refused(link.act("model.download", repo=repo, file=FILE), reason)
    assert downloads(link).downloads == ()


def test_downloads_go_on_while_the_link_is_served_and_their_end_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # How many models are on their way each time the workers are woken.
    woken: list[int] = []
    chat = ChatParts(
        wake_lanes=lambda: woken.append(len(hub.downloads.coming())),
        ask_stop=lambda session: None,
        day=cast(DayUse, SimpleNamespace()),
        max_record_bytes=0,
    )
    link = link_on(tmp_path, site(), chat=chat)
    link.act("model.download", repo=REPO, file=FILE)
    hub = link.context.own.get(ModelHub)
    told: list[object] = []
    monkeypatch.setattr(link.context.signals, "collections_changed", told.append)

    async def status() -> Status:
        return STATUS

    context = dataclasses.replace(link.context, status=status)
    service = LinkService(context, FACTS_AT_START, (), link.runner)

    async def scene() -> None:
        running = asyncio.ensure_future(service.until_failed())
        while hub.downloads.all():
            assert not running.done()
            await asyncio.sleep(0.002)
        running.cancel()

    asyncio.run(asyncio.wait_for(scene(), 5))
    assert path(tmp_path).exists()
    assert ("downloads",) in told
    # A chat that waited for the model goes on at once.
    assert woken == [0]


def test_a_name_that_is_no_model_file_s_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, site())
    refused(link.act("model.download", repo=REPO, file="../x.gguf"), "bad_request")
    (tmp_path / "downloads").write_bytes(b"in the way")
    refused(link.act("model.download", repo=REPO, file=FILE), "bad_request")
    assert downloads(link).downloads == ()


@pytest.mark.parametrize(
    ("reason", "problem"),
    [
        (None, None),
        ("no_space", "no_space"),
        ("not_at_source", "gone"),
        ("needs_account", "needs_account"),
        ("mismatch", "damaged"),
        ("not_written", "disk"),
        ("not_read", "disk"),
        ("fault", "fault"),
    ],
)
def test_a_failed_download_says_why_in_the_contract_s_words(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reason: str | None,
    problem: str | None,
) -> None:
    link = link_on(tmp_path, site())
    failed = Download("made-up", REPO, FILE, "Made Up", 500, 20, "failed", reason)
    hub = link.context.own.get(ModelHub)
    monkeypatch.setattr(hub.downloads, "all", lambda: (failed,))
    [shown] = downloads(link).downloads
    assert (shown.state, shown.problem) == ("failed", problem)
    assert (shown.size_bytes, shown.done_bytes) == (500, 20)


def test_only_a_model_downloaded_here_is_listed_as_one_to_delete(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, site())
    # The file is not there, as one another app keeps is not in the folder.
    assert not on_apps(link).apps[0].models[0].can_delete
    path(tmp_path).parent.mkdir(parents=True)
    path(tmp_path).write_bytes(b"made up")
    assert on_apps(link).apps[0].models[0].can_delete


def test_a_downloaded_model_is_deleted_once(tmp_path: Path) -> None:
    link = link_on(tmp_path, site())
    name = str(path(tmp_path))
    path(tmp_path).parent.mkdir(parents=True)
    path(tmp_path).write_bytes(b"made up")
    assert link.act("model.delete_file", name=name) == {"at_pos": 0}
    assert not path(tmp_path).exists()
    refused(link.act("model.delete_file", name=name), "no_such")


@pytest.mark.parametrize("use", ["main", "backup"])
def test_a_model_in_use_is_not_deleted(tmp_path: Path, use: str) -> None:
    link = link_on(tmp_path, site())
    name = str(path(tmp_path))
    path(tmp_path).parent.mkdir(parents=True)
    path(tmp_path).write_bytes(b"made up")
    rev = listed(link).rev
    given = {"use": use, "app": "lamplighter", "name": name, "rev": rev}
    done(link.act("model.assign_from_app", **given))
    refused(link.act("model.delete_file", name=name), "bad_request")
    assert path(tmp_path).exists()


def test_a_service_that_downloads_nothing_says_so(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    refused(searched(link, "31b"), "not_ready")
    refused(link.act("model.download", repo=REPO, file=FILE), "not_ready")
    refused(link.act("model.cancel_download", name="x"), "not_ready")
    refused(link.act("model.delete_file", name="x"), "not_ready")
    assert downloads(link).downloads == ()


def test_only_the_service_is_given_what_downloads(tmp_path: Path) -> None:
    link = link_on(tmp_path, site())
    built = OwnParts([link.context.own.get(ModelHub)])
    reader = cast(WireSources, SimpleNamespace(service=None, built=built))
    service = cast(WireSources, SimpleNamespace(service=object(), built=built))
    assert wire_model_hub(reader) is None
    assert wire_model_hub(service) is built.get(ModelHub)
    assert wire_model_hub in WIRES


GIB = 1024**3


def suggested_on(tmp_path: Path, memory: int) -> ModelSuggestReturns:
    """Give what a Mac with this much memory is told, with no way to the network."""
    link = link_on(tmp_path, MadeUpHub({}), memory=memory)
    found = asyncio.run(model_suggest(link.context, ModelSuggestParams()))
    assert isinstance(found, ModelSuggestReturns)
    return found


@pytest.mark.parametrize(
    ("memory", "short"),
    [
        (64 * GIB, "Qwen4"),
        (48 * GIB, "Qwen4"),
        (48 * GIB - 1, "Muse Glimmer"),
        (32 * GIB, "Muse Glimmer"),
        (24 * GIB, "Qwen3.5"),
        (16 * GIB, "Qwen3.5"),
        (8 * GIB, None),
    ],
)
def test_the_model_to_suggest_goes_by_the_macs_memory(
    tmp_path: Path, memory: int, short: str | None
) -> None:
    found = suggested_on(tmp_path, memory)
    assert (found.suggested.short if found.suggested else None) == short
    assert (found.memory_bytes, found.least_memory_bytes) == (memory, 16 * GIB)


def test_a_suggested_model_that_was_downloaded_before_is_here(tmp_path: Path) -> None:
    model = suggested_on(tmp_path, 16 * GIB).suggested
    assert model is not None and not model.here
    file = Path(model.name)
    assert file == tmp_path / "downloads" / model.repo / model.file
    file.parent.mkdir(parents=True)
    file.write_bytes(b"m")
    again = suggested_on(tmp_path, 16 * GIB).suggested
    assert again is not None and again.here


def test_a_suggested_model_is_here_only_with_its_last_file(tmp_path: Path) -> None:
    model = suggested_on(tmp_path, 64 * GIB).suggested
    assert model is not None
    first = Path(model.name)
    first.parent.mkdir(parents=True)
    first.write_bytes(b"m")
    half = suggested_on(tmp_path, 64 * GIB).suggested
    assert half is not None and not half.here
    first.with_name(first.name.replace("00001-of", "00002-of")).write_bytes(b"m")
    whole = suggested_on(tmp_path, 64 * GIB).suggested
    assert whole is not None and whole.here


def test_a_download_the_disk_has_no_room_for_is_refused_at_once(tmp_path: Path) -> None:
    link = link_on(tmp_path, site(), here=False, free=SPARE_DISK_BYTES + 499)
    no = refused(link.act("model.download", repo=REPO, file=FILE), "bad_request")
    assert no.message.text == "This Mac's disk is too full. The model needs 1 GB."
    assert downloads(link).downloads == ()
    # Exactly enough is enough.
    roomy = link_on(tmp_path / "b", site(), here=False, free=SPARE_DISK_BYTES + 500)
    assert isinstance(roomy.act("model.download", repo=REPO, file=FILE), dict)


def test_each_suggested_model_leaves_the_mac_room_beside_it() -> None:
    for memory in (48 * GIB, 32 * GIB, 16 * GIB):
        model = suggested_for(memory)
        assert model is not None
        # Qwen4's table of 11.5 GB stays on the disk while it runs.
        held = model.size_bytes - (11_520_258_240 if model is QWEN4 else 0)
        assert held * 100 <= memory * 60
