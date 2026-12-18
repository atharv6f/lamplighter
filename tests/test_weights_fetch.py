import asyncio
import dataclasses
import hashlib
import io
import json
from collections.abc import AsyncIterator, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from lamplighter.app.config import load_config
from lamplighter.app.main import main
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.weights_fetch import FetchParts, fetch, plan
from lamplighter.app.weights_hash import weights_hash
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock
from tests.settings_text import GOOD, with_local

REPO = "made-up/made-up-GGUF"
REVISION = "d" * 40
WEIGHTS = b"made-up weights " * 4096
TEMPLATE = b'{"made_up": "template"}'
FILES = {"Q4/made-up.gguf": WEIGHTS, "template.json": TEMPLATE}
FOLDER = "lamplighter-models/weights/made-up"


def go(work: Coroutine[object, object, int]) -> int:
    return asyncio.run(work)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def folder_hash(tmp_path: Path, files: dict[str, bytes]) -> str:
    folder = tmp_path / "expected"
    folder.mkdir()
    for path, data in files.items():
        (folder / path.rsplit("/", 1)[-1]).write_bytes(data)
    found = weights_hash(folder)
    assert not isinstance(found, Failure)
    return found


def entries(tmp_path: Path, weights_sha: str) -> tuple[ModelEntry, ...]:
    marker = 'server_dir = "~/lamplighter-models/llama"\n'
    source = (
        f'weights_dir = "~/{FOLDER}"\n'
        f'weights_from = {{ repo = "{REPO}", revision = "{REVISION}",'
        f' files = ["Q4/made-up.gguf", "template.json"] }}\n'
    )
    text = (
        with_local().replace(marker, marker + source, 1).replace("0" * 64, weights_sha)
    )
    path = tmp_path / "settings.toml"
    path.write_text(text)
    return load_config(path).models


class CutStream(httpx.AsyncByteStream):
    """The first `cut` bytes of the body, then a dropped connection."""

    def __init__(self, data: bytes, cut: int) -> None:
        self.data = data
        self.cut = cut

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.data[: self.cut]
        raise httpx.ReadError("made-up dropped connection")


@dataclass
class Hub:
    """A made-up Hugging Face: one repository at one revision."""

    files: dict[str, bytes] = field(default_factory=lambda: dict(FILES))
    lfs: dict[str, str] = field(
        default_factory=lambda: {"Q4/made-up.gguf": sha(WEIGHTS)}
    )
    cut: dict[str, int] = field(default_factory=dict[str, int])
    short: dict[str, int] = field(default_factory=dict[str, int])
    ignores_range: bool = False
    broken: set[str] = field(default_factory=set[str])
    info_text: str | None = None
    info_status: int = 200
    asked: list[httpx.Request] = field(default_factory=list[httpx.Request])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        info = f"/api/models/{REPO}/paths-info/{REVISION}"
        if request.method == "POST" and request.url.path == info:
            if self.info_text is not None:
                return httpx.Response(200, text=self.info_text)
            return httpx.Response(self.info_status, json=self.info(request))
        prefix = f"/{REPO}/resolve/{REVISION}/"
        path = request.url.path.removeprefix(prefix)
        if request.method != "GET" or path not in self.files:
            return httpx.Response(404)
        if path in self.broken:
            return httpx.Response(500)
        return self.body(request, path)

    def info(self, request: httpx.Request) -> list[object]:
        asked = parse_qs(request.content.decode())["paths"]
        found: list[object] = []
        for path in asked:
            if path not in self.files:
                continue
            item: dict[str, object] = {
                "type": "file",
                "path": path,
                "size": len(self.files[path]),
                "oid": "e" * 40,
            }
            if path in self.lfs:
                item["lfs"] = {"oid": self.lfs[path], "size": len(self.files[path])}
            found.append(item)
        return found

    def body(self, request: httpx.Request, path: str) -> httpx.Response:
        data = self.files[path][: self.short.get(path)]
        start = 0
        ranged = request.headers.get("Range")
        if ranged is not None and not self.ignores_range:
            start = int(ranged.removeprefix("bytes=").removesuffix("-"))
        status = 206 if start else 200
        if path in self.cut:
            cut = self.cut.pop(path)
            return httpx.Response(status, stream=CutStream(data[start:], cut))
        return httpx.Response(status, content=data[start:])


@dataclass
class Made:
    parts: FetchParts
    out: io.StringIO
    clock: FakeClock

    def lines(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def last(self) -> dict[str, object]:
        return self.lines()[-1]


def made(
    tmp_path: Path, hub: Hub, free: int = 10**12, limit: int | Failure = 10**10
) -> Made:
    out = io.StringIO()
    clock = FakeClock()
    parts = FetchParts(
        http=lambda: httpx.AsyncClient(transport=httpx.MockTransport(hub.handle)),
        clock=clock,
        home=tmp_path / "home",
        free_bytes=lambda folder: free,
        memory_bytes=64 * 10**9,
        memory_limit=lambda: limit,
        out=out,
    )
    return Made(parts, out, clock)


def weights_folder(tmp_path: Path) -> Path:
    return tmp_path / "home" / FOLDER


def partial_folder(tmp_path: Path) -> Path:
    return tmp_path / "home" / (FOLDER + ".partial")


def test_the_weights_are_fetched_checked_and_put_in_their_folder(
    tmp_path: Path,
) -> None:
    hub = Hub()
    run = made(tmp_path, hub)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 0
    folder = weights_folder(tmp_path)
    assert run.last() == {"ok": True, "weights_dir": str(folder), "already": False}
    assert (folder / "made-up.gguf").read_bytes() == WEIGHTS
    assert (folder / "template.json").read_bytes() == TEMPLATE
    assert not partial_folder(tmp_path).exists()
    assert all("Range" not in r.headers for r in hub.asked)


def test_a_fetch_cut_part_way_is_carried_on_from_its_part(
    tmp_path: Path,
) -> None:
    hub = Hub(cut={"Q4/made-up.gguf": 10_000})
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    first = made(tmp_path, hub)
    assert go(fetch(first.parts, models, "local")) == 1
    assert first.last()["reason"] == "fetch_failed"
    part = partial_folder(tmp_path) / "made-up.gguf"
    assert part.read_bytes() == WEIGHTS[:10_000]
    hub.asked.clear()
    again = made(tmp_path, hub)
    assert go(fetch(again.parts, models, "local")) == 0
    (asked,) = [r for r in hub.asked if r.url.path.endswith("made-up.gguf")]
    assert asked.headers["Range"] == "bytes=10000-"
    assert (weights_folder(tmp_path) / "made-up.gguf").read_bytes() == WEIGHTS


def test_a_host_that_ignores_the_range_gives_the_file_from_its_start(
    tmp_path: Path,
) -> None:
    hub = Hub(cut={"Q4/made-up.gguf": 10_000})
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    go(fetch(made(tmp_path, hub).parts, models, "local"))
    hub.ignores_range = True
    assert go(fetch(made(tmp_path, hub).parts, models, "local")) == 0
    assert (weights_folder(tmp_path) / "made-up.gguf").read_bytes() == WEIGHTS


def test_a_file_whose_hash_is_not_the_sources_is_removed(tmp_path: Path) -> None:
    hub = Hub(lfs={"Q4/made-up.gguf": "f" * 64})
    run = made(tmp_path, hub)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "mismatch"
    assert not (partial_folder(tmp_path) / "made-up.gguf").exists()
    assert not weights_folder(tmp_path).exists()


def test_a_file_shorter_than_the_source_says_is_removed(tmp_path: Path) -> None:
    hub = Hub(short={"template.json": 5})
    run = made(tmp_path, hub)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last() == {
        "ok": False,
        "reason": "mismatch",
        "message": "template.json has 5 bytes, not 23.",
    }
    assert not (partial_folder(tmp_path) / "template.json").exists()


def test_weights_that_are_not_the_entrys_are_removed(tmp_path: Path) -> None:
    run = made(tmp_path, Hub())
    models = entries(tmp_path, "1" * 64)
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "mismatch"
    assert not partial_folder(tmp_path).exists()
    assert not weights_folder(tmp_path).exists()


def test_a_file_missing_at_the_source_is_refused_before_any_download(
    tmp_path: Path,
) -> None:
    hub = Hub(files={"Q4/made-up.gguf": WEIGHTS})
    run = made(tmp_path, hub)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "not_at_source"
    assert [r.method for r in hub.asked] == ["POST"]


def test_a_disk_without_room_is_refused_before_any_download(
    tmp_path: Path,
) -> None:
    hub = Hub()
    needed = len(WEIGHTS) + len(TEMPLATE) + 1_000_000_000
    run = made(tmp_path, hub, free=needed - 1)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "no_space"
    assert [r.method for r in hub.asked] == ["POST"]
    assert go(fetch(made(tmp_path, hub, free=needed).parts, models, "local")) == 0


def test_weights_already_there_are_kept_and_others_are_never_written_over(
    tmp_path: Path,
) -> None:
    hub = Hub()
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(made(tmp_path, hub).parts, models, "local")) == 0
    hub.asked.clear()
    again = made(tmp_path, hub)
    assert go(fetch(again.parts, models, "local")) == 0
    assert again.last()["already"] is True
    assert hub.asked == []
    other = made(tmp_path, hub)
    assert go(fetch(other.parts, entries(tmp_path, "1" * 64), "local")) == 1
    assert other.last()["reason"] == "folder_taken"
    assert (weights_folder(tmp_path) / "made-up.gguf").read_bytes() == WEIGHTS


def test_progress_is_told_at_most_once_a_second(tmp_path: Path) -> None:
    run = made(tmp_path, Hub())
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    go(fetch(run.parts, models, "local"))
    told = [line for line in run.lines() if "progress" in line]
    assert len(told) == 1


def test_the_plan_gives_the_files_and_whether_they_fit_and_fetches_nothing(
    tmp_path: Path,
) -> None:
    hub = Hub()
    total = len(WEIGHTS) + len(TEMPLATE)
    run = made(tmp_path, hub, free=5, limit=total)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(plan(run.parts, models, "local")) == 0
    assert run.last() == {
        "ok": True,
        "name": "local",
        "repo": REPO,
        "revision": REVISION,
        "files": [
            {"path": "Q4/made-up.gguf", "bytes": len(WEIGHTS)},
            {"path": "template.json", "bytes": len(TEMPLATE)},
        ],
        "bytes": total,
        "free_bytes": 5,
        "memory_bytes": 64 * 10**9,
        "enough": True,
    }
    assert [r.method for r in hub.asked] == ["POST"]
    over = made(tmp_path, hub, limit=total - 1)
    go(plan(over.parts, models, "local"))
    assert over.last()["enough"] is False


def test_the_plan_without_the_rule_says_so(tmp_path: Path) -> None:
    refusal = Failure("invalid_input", "none", "made-up rule problem", "bakeoff")
    run = made(tmp_path, Hub(), limit=refusal)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(plan(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "no_rule"


@pytest.mark.parametrize(
    ("name", "reason"),
    [("other", "no_such_model"), ("frontier", "not_local")],
)
def test_an_entry_that_cannot_be_fetched_is_refused(
    tmp_path: Path, name: str, reason: str
) -> None:
    hub = Hub()
    run = made(tmp_path, hub)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, name)) == 1
    assert run.last()["reason"] == reason
    assert hub.asked == []


def test_an_entry_with_no_source_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(with_local())
    run = made(tmp_path, Hub())
    assert go(fetch(run.parts, load_config(path).models, "local")) == 1
    assert run.last()["reason"] == "no_source"


def test_a_part_longer_than_the_file_is_fetched_again_whole(tmp_path: Path) -> None:
    partial_folder(tmp_path).mkdir(parents=True)
    (partial_folder(tmp_path) / "template.json").write_bytes(TEMPLATE + b"made-up")
    hub = Hub()
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(made(tmp_path, hub).parts, models, "local")) == 0
    asked = [r for r in hub.asked if r.url.path.endswith("template.json")]
    assert [r.headers.get("Range") for r in asked] == [None]
    assert (weights_folder(tmp_path) / "template.json").read_bytes() == TEMPLATE


def test_a_file_the_host_will_not_give_stops_the_fetch(tmp_path: Path) -> None:
    run = made(tmp_path, Hub(broken={"template.json"}))
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "fetch_failed"
    assert "500" in str(run.last()["message"])
    assert not weights_folder(tmp_path).exists()


def test_a_source_that_does_not_answer_with_a_list_is_refused(tmp_path: Path) -> None:
    run = made(tmp_path, Hub(info_text="made-up page"))
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "not_at_source"


def test_a_source_that_refuses_the_list_is_refused(tmp_path: Path) -> None:
    # A private or gated repository answers 401, with a body of its own.
    run = made(tmp_path, Hub(info_status=401))
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "not_at_source"
    assert "answered 401" in str(run.last()["message"])


def test_a_file_that_cannot_be_written_stops_the_fetch(tmp_path: Path) -> None:
    (partial_folder(tmp_path) / "made-up.gguf").mkdir(parents=True)
    run = made(tmp_path, Hub())
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(fetch(run.parts, models, "local")) == 1
    assert run.last()["reason"] == "not_written"


def test_the_plan_with_no_name_takes_the_one_model_on_this_mac(tmp_path: Path) -> None:
    run = made(tmp_path, Hub())
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    assert go(plan(run.parts, models, None)) == 0
    assert run.last()["name"] == "local"


def test_with_no_name_and_no_model_on_this_mac_nothing_is_fetched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(GOOD)
    assert main(["models", "fetch", "--plan", "--settings", str(path)]) == 1
    last = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert last["reason"] == "no_local_model"


def test_with_no_name_and_several_models_on_this_mac_one_must_be_named(
    tmp_path: Path,
) -> None:
    hub = Hub()
    run = made(tmp_path, hub)
    models = entries(tmp_path, folder_hash(tmp_path, FILES))
    local = next(e for e in models if e.local is not None)
    two = (*models, dataclasses.replace(local, name="local-two"))
    assert go(fetch(run.parts, two, None)) == 1
    assert run.last()["reason"] == "several_local_models"
    assert hub.asked == []
