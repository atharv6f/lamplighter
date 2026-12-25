"""Tests for the downloads of models, on a made-up Hugging Face."""

import asyncio
import dataclasses
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.app.hub_files import SPARE_DISK_BYTES, Stop
from lamplighter.app.model_downloads import Download, DownloadParts, ModelDownloads
from lamplighter.ports import FoundModel
from tests.fake_clock import FakeClock
from tests.hub_kit import MadeUpHub, Repo, model_of, weights

REPO = "maker/made-up-31B-GGUF"
FILE = "made-up-31B-Q4_K_M.gguf"
SIZE = 5_000
WAIT_S = 20.0


class HeldClock(FakeClock):
    """A clock whose sleeps last until the test lets them end."""

    def __init__(self) -> None:
        super().__init__()
        self.held = True

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(0)
        while self.held:
            await asyncio.sleep(0.001)


class Place:
    """A made-up site, a folder, and the downloads under test."""

    def __init__(self, tmp_path: Path, files: dict[str, bytes] | None = None) -> None:
        made = {FILE: weights(SIZE)} if files is None else files
        self.files = made
        self.hub = MadeUpHub({REPO: Repo(made)})
        self.folder = tmp_path / "downloads"
        self.free = SPARE_DISK_BYTES + SIZE
        self.free_bytes: Callable[[Path], int] = lambda folder: self.free
        self.clock = HeldClock()
        self.told = 0
        self.arrived: list[str] = []
        self.coming_at_ends: list[int] = []
        self.downloads = self.new()

    def new(self) -> ModelDownloads:
        """Start the service anew."""
        self.downloads = self.new_downloads()
        return self.downloads

    def new_downloads(self) -> ModelDownloads:
        """Give the downloads of a service that starts now."""
        parts = DownloadParts(
            self.hub.client,
            self.clock,
            self.folder,
            lambda folder: self.free_bytes(folder),
        )
        return ModelDownloads(parts)

    def arrives(self, name: str) -> None:
        # The file is whole, and its note still there: a kill now says it again.
        assert Path(name).exists()
        assert name in [each.name for each in self.new_downloads().all()]
        self.arrived.append(name)

    def ends(self) -> None:
        self.coming_at_ends.append(len(self.downloads.coming()))

    def begin(self, file: str = FILE) -> Stop | None:
        return self.downloads.begin(model_of(REPO, self.files, file))

    def path(self, file: str = FILE) -> Path:
        return self.folder / REPO / file

    def left(self) -> list[str]:
        """Give the names of all that is in the folder."""
        return sorted(str(p.relative_to(self.folder)) for p in self.folder.rglob("*"))

    def served(self, test: Callable[[], Awaitable[None]]) -> None:
        """Run the test beside the downloads, as the service runs them."""

        def tell() -> None:
            self.told += 1

        async def run() -> None:
            running = asyncio.ensure_future(
                self.downloads.run(tell, self.arrives, self.ends)
            )
            await asyncio.sleep(0)
            try:
                await test()
            finally:
                running.cancel()
                await asyncio.wait({running})

        asyncio.run(asyncio.wait_for(run(), WAIT_S))

    async def until(self, holds: Callable[[tuple[Download, ...]], bool]) -> None:
        while not holds(self.downloads.all()):
            await asyncio.sleep(0.002)

    async def done(self) -> None:
        self.clock.held = False
        await self.until(lambda all_: all_ == ())
        self.clock.held = True


def test_a_model_is_fetched_whole_and_the_note_is_gone(tmp_path: Path) -> None:
    place = Place(tmp_path)

    async def test() -> None:
        assert place.begin() is None
        [begun] = place.downloads.all()
        assert begun == Download(
            str(place.path()), REPO, FILE, "Made Up 31B", SIZE, 0, "downloading", None
        )
        await place.done()

    place.served(test)
    assert place.path().read_bytes() == weights(SIZE)
    assert place.left() == ["maker", REPO, f"{REPO}/{FILE}"]
    assert place.told >= 2
    assert place.arrived == [str(place.path())]


def test_a_lost_connection_waits_and_goes_on_from_where_it_stopped(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path)
    place.hub.cuts[FILE] = [1_000, 500]

    async def test() -> None:
        place.begin()
        await place.until(lambda all_: all_[0].state == "waiting")
        [waiting] = place.downloads.all()
        assert (waiting.done_bytes, waiting.size_bytes) == (1_000, SIZE)
        assert waiting.reason is None
        await place.done()

    place.served(test)
    assert place.path().read_bytes() == weights(SIZE)
    ranges = [r.headers["Range"] for r in place.hub.asked if "Range" in r.headers]
    assert ranges == ["bytes=1000-", "bytes=1500-"]
    # The pause is long enough not to press a site that is down.
    assert place.clock.slept == [15.0, 15.0]


def test_with_no_network_at_all_it_waits_for_it(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.hub.gone = True

    async def test() -> None:
        place.begin()
        await place.until(lambda all_: all_[0].state == "waiting")
        told, place.clock.held = place.told, False
        await place.until(lambda _: len(place.clock.slept) > 3)
        assert place.told == told
        place.hub.gone = False
        await place.done()

    place.served(test)
    assert place.path().is_file()


def test_the_next_service_goes_on_with_what_the_last_one_left(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.hub.cuts[FILE] = [1_000]

    async def cut() -> None:
        place.begin()
        await place.until(lambda all_: all_[0].done_bytes == 1_000)

    async def on() -> None:
        [again] = place.downloads.all()
        assert (again.size_bytes, again.done_bytes) == (SIZE, 1_000)
        await place.done()

    place.served(cut)
    assert not place.path().exists()
    place.hub.asked.clear()
    place.new()
    place.served(on)
    assert place.path().read_bytes() == weights(SIZE)
    # The commit it began with is the one it goes on with.
    assert len(place.hub.asked) == 1


def test_a_model_on_its_way_is_given_as_it_will_be_found(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.hub.cuts[FILE] = [1_000]
    found = FoundModel(
        str(place.path()), "Made Up 31B", SIZE, 262_144, True, True, False
    )

    async def cut() -> None:
        assert place.downloads.coming() == ()
        place.begin()
        assert place.downloads.coming() == (found,)
        await place.until(lambda all_: all_[0].state == "waiting")
        assert place.downloads.coming() == (found,)

    async def fails() -> None:
        await place.until(lambda all_: all_[0].state == "failed")
        assert place.downloads.coming() == ()

    place.served(cut)
    # The next service knows of it before its downloads go on.
    assert place.new().coming() == (found,)
    place.hub.damaged = True
    place.served(fails)


def test_what_waits_for_a_model_is_told_once_it_is_no_longer_on_its_way(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path)
    place.hub.cuts[FILE] = [1_000]

    async def cancelled_then_here() -> None:
        place.begin()
        await place.until(lambda all_: all_[0].state == "waiting")
        assert place.coming_at_ends == []
        place.downloads.cancel(str(place.path()))
        assert place.coming_at_ends == [0]
        place.begin()
        await place.done()
        assert place.coming_at_ends == [0, 0]

    async def failed() -> None:
        place.begin()
        await place.until(lambda all_: all_[0].state == "failed")

    place.served(cancelled_then_here)
    place.path().unlink()
    place.hub.damaged = True
    place.served(failed)
    assert place.coming_at_ends == [0, 0, 0]


def test_one_asked_for_before_the_service_is_up_starts_with_it(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.begin()
    assert place.hub.asked == []
    place.served(place.done)
    assert place.path().is_file()


def test_a_model_in_parts_is_whole_only_when_each_part_is(tmp_path: Path) -> None:
    names = [f"big-Q4_K_M-0000{n}-of-00002.gguf" for n in (1, 2)]
    place = Place(tmp_path, {f"Q4/{name}": weights(2_000, name) for name in names})
    place.hub.cuts[f"Q4/{names[1]}"] = [300]

    async def test() -> None:
        place.begin(f"Q4/{names[0]}")
        await place.until(lambda all_: all_[0].state == "waiting")
        assert place.path(names[0]).is_file() and not place.path(names[1]).exists()
        assert place.downloads.all()[0].done_bytes == 2_300
        await place.done()

    place.served(test)
    assert [place.path(name).read_bytes() for name in names] == [
        weights(2_000, name) for name in names
    ]
    # The whole part was not fetched twice.
    assert sum(path.endswith(names[0]) for path in place.hub.paths()) == 1


@pytest.mark.parametrize(
    ("why", "reason"),
    [
        ("gone", "not_at_source"),
        ("account", "needs_account"),
        ("space", "no_space"),
        ("damaged", "mismatch"),
        ("no folder", "not_written"),
        ("bug", "fault"),
    ],
)
def test_what_waiting_cannot_mend_is_a_failure_until_it_is_asked_for_again(
    tmp_path: Path, why: str, reason: str
) -> None:
    place = Place(tmp_path)
    repo = place.hub.repos[REPO]

    def broken(folder: Path) -> int:
        del folder
        if why == "bug":
            raise RuntimeError("made-up bug")
        if why == "no folder":
            raise PermissionError(13, "made-up refusal")
        return place.free - (why == "space")

    place.hub.damaged = why == "damaged"
    repo.gated = why == "account" and "auto"
    if why == "gone":
        repo.files = {}
    place.free_bytes = broken

    async def test() -> None:
        place.begin()
        await place.until(lambda all_: all_[0].state == "failed")
        assert place.downloads.all()[0].reason == reason
        assert place.clock.slept == []
        assert not place.path().exists()
        # Mended, and asked for again.
        place.hub.damaged, repo.gated = False, False
        repo.files = place.files
        place.free_bytes = lambda folder: place.free
        assert place.begin() is None
        assert place.downloads.all()[0].state == "downloading"
        assert place.downloads.all()[0].reason is None
        await place.done()

    place.served(test)
    assert place.path().read_bytes() == weights(SIZE)


def test_a_cancel_stops_the_download_and_leaves_nothing_of_it(tmp_path: Path) -> None:
    names = [f"big-Q4_K_M-0000{n}-of-00002.gguf" for n in (1, 2)]
    place = Place(tmp_path, {name: weights(2_000, name) for name in names})
    place.hub.cuts[names[1]] = [300]

    async def test() -> None:
        place.begin(names[0])
        await place.until(lambda all_: all_[0].state == "waiting")
        told = place.told
        assert place.downloads.cancel(str(place.path(names[0])))
        assert place.told == told + 1
        assert (place.downloads.all(), place.left()) == ((), [])
        calls = len(place.hub.asked)
        await asyncio.sleep(0.05)
        assert len(place.hub.asked) == calls
        assert not place.downloads.cancel(str(place.path(names[0])))

    place.served(test)
    assert place.arrived == []


def test_a_download_ends_with_the_service(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.hub.cuts[FILE] = [1_000]

    async def ends() -> None:
        running = asyncio.ensure_future(place.downloads.run(lambda: None))
        place.begin()
        await place.until(lambda all_: all_[0].state == "waiting")
        running.cancel()
        await asyncio.wait({running})
        place.clock.held = False
        await asyncio.sleep(0.05)

    asyncio.run(asyncio.wait_for(ends(), WAIT_S))
    assert len(place.hub.asked) == 1


def test_those_who_watch_are_told_at_most_once_a_second(tmp_path: Path) -> None:
    names = [f"big-Q4_K_M-0000{n}-of-00005.gguf" for n in range(1, 6)]
    place = Place(tmp_path, {name: weights(100, name) for name in names})

    async def test() -> None:
        place.begin(names[0])
        await place.done()

    place.served(test)
    # That it began, that some of it is here, and that all of it is.
    assert place.told == 3


def test_a_cancel_leaves_another_size_of_the_model_alone(tmp_path: Path) -> None:
    big = "made-up-31B-Q8_0.gguf"
    place = Place(tmp_path, {FILE: weights(SIZE), big: weights(SIZE)})
    place.hub.cuts[big] = [300]

    async def test() -> None:
        place.begin()
        await place.done()
        place.begin(big)
        await place.until(lambda all_: all_[0].state == "waiting")
        place.downloads.cancel(str(place.path(big)))

    place.served(test)
    assert place.left() == ["maker", REPO, f"{REPO}/{FILE}"]


def test_one_asked_for_twice_is_fetched_once(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.hub.cuts[FILE] = [1_000]

    async def test() -> None:
        assert place.begin() is None
        await place.until(lambda all_: all_[0].state == "waiting")
        assert place.begin() is None
        await asyncio.sleep(0.02)
        assert len(place.downloads.all()) == len(place.hub.asked) == 1
        await place.done()
        calls = len(place.hub.asked)
        assert place.begin() is None
        assert place.downloads.all() == ()
        assert len(place.hub.asked) == calls

    place.served(test)


@pytest.mark.parametrize(
    ("repo", "file"),
    [
        ("../made-up", FILE),
        ("maker", FILE),
        (f"{REPO}/more", FILE),
        (REPO, "../made-up.gguf"),
        (REPO, ".made-up.gguf"),
        (REPO, "made-up.zip"),
        (REPO, "big-00002-of-00002.gguf"),
    ],
)
def test_a_name_that_is_no_model_file_s_is_refused(
    tmp_path: Path, repo: str, file: str
) -> None:
    place = Place(tmp_path)
    model = model_of(repo, {file: b"made up"}, file)
    refused = place.downloads.begin(model)
    assert isinstance(refused, Stop) and refused.reason == "not_at_source"
    assert (place.downloads.all(), place.folder.exists()) == ((), False)


def test_a_folder_that_cannot_be_written_is_said_at_once(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.folder.write_bytes(b"in the way")
    refused = place.begin()
    assert isinstance(refused, Stop) and refused.reason == "not_written"
    assert place.downloads.all() == ()


def test_what_a_model_sees_with_comes_before_it_and_goes_with_it(
    tmp_path: Path,
) -> None:
    eyes, big = "mmproj-made-up-31B-F16.gguf", "made-up-31B-Q8_0.gguf"
    made = {name: weights(SIZE) for name in (FILE, big, eyes)}
    place = Place(tmp_path, made)
    place.free = SPARE_DISK_BYTES + 2 * SIZE
    place.hub.cuts[FILE] = [1_000]

    def begin(file: str) -> None:
        model = model_of(REPO, made, file)
        seen_with = model_of(REPO, made, eyes).files[0]
        seeing = dataclasses.replace(model, projector=seen_with)
        assert place.downloads.begin(seeing) is None

    async def cut() -> None:
        begin(FILE)
        assert [each.images for each in place.downloads.coming()] == [True]
        await place.until(lambda all_: all_[0].state == "waiting")
        [half] = place.downloads.all()
        assert (half.size_bytes, half.done_bytes) == (2 * SIZE, SIZE + 1_000)
        assert place.path(eyes).is_file() and not place.path().exists()

    async def rest() -> None:
        # The next service reads from its note that there was such a file.
        assert [each.images for each in place.downloads.coming()] == [True]
        await place.done()
        begin(big)
        # Another size on its way will see with it too.
        assert place.downloads.delete(str(place.path()))
        assert place.path(eyes).is_file()
        await place.done()

    place.served(cut)
    place.new()
    place.served(rest)
    assert place.left() == ["maker", REPO, f"{REPO}/{big}", f"{REPO}/{eyes}"]
    # Another size that is here sees with it as well.
    place.path().write_bytes(b"made up")
    assert place.downloads.delete(str(place.path()))
    assert place.path(eyes).is_file()
    assert place.downloads.delete(str(place.path(big)))
    assert place.left() == []


def test_two_sizes_at_once_fetch_what_they_see_with_once(tmp_path: Path) -> None:
    eyes, big = "mmproj-made-up-31B-F16.gguf", "made-up-31B-Q8_0.gguf"
    made = {name: weights(SIZE) for name in (FILE, big, eyes)}
    place = Place(tmp_path, made)
    place.free = SPARE_DISK_BYTES + 3 * SIZE

    async def test() -> None:
        seen_with = model_of(REPO, made, eyes).files[0]
        for file in (FILE, big):
            model = model_of(REPO, made, file)
            place.downloads.begin(dataclasses.replace(model, projector=seen_with))
        await place.done()

    place.served(test)
    asked = [request.url.path for request in place.hub.asked]
    assert sum(path.endswith(eyes) for path in asked) == 1
    assert place.path(eyes).read_bytes() == made[eyes]


def test_a_cancel_leaves_nothing_of_what_a_model_sees_with(tmp_path: Path) -> None:
    eyes = "mmproj-made-up-31B-F16.gguf"
    made = {name: weights(SIZE) for name in (FILE, eyes)}
    place = Place(tmp_path, made)
    place.free = SPARE_DISK_BYTES + 2 * SIZE
    place.hub.cuts[eyes] = [300]

    async def test() -> None:
        seen_with = model_of(REPO, made, eyes).files[0]
        model = dataclasses.replace(model_of(REPO, made, FILE), projector=seen_with)
        place.downloads.begin(model)
        await place.until(lambda all_: all_[0].state == "waiting")
        assert f"{REPO}/{eyes}.part" in place.left()
        assert place.downloads.cancel(str(place.path()))

    place.served(test)
    assert place.left() == []


def test_a_note_that_is_none_is_passed_over(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.path().parent.mkdir(parents=True)
    good = dataclasses.asdict(model_of(REPO, place.files, FILE))
    wrong: list[object] = [[], {**good, "more": 1}, {**good, "repo": "x"}]
    wrong.append({**good, "files": []})
    wrong.append({**good, "files": [{"path": "../x.gguf", "size": 1, "sha256": None}]})
    texts = ["{", *map(json.dumps, wrong)]
    for number, text in enumerate(texts):
        place.path(f"{number}.gguf.json").write_text(text)

    async def test() -> None:
        assert place.downloads.all() == ()

    place.served(test)


def test_a_model_here_is_deleted_with_all_its_parts(tmp_path: Path) -> None:
    place = Place(tmp_path)
    names = [f"big-0000{n}-of-00002.gguf" for n in (1, 2)]
    place.path().parent.mkdir(parents=True)
    for name in (*names, FILE):
        place.path(name).write_bytes(b"made up")
    assert place.downloads.delete(str(place.path(names[0])))
    assert place.left() == ["maker", REPO, f"{REPO}/{FILE}"]
    assert place.downloads.delete(str(place.path()))
    assert place.left() == []
    assert place.folder.is_dir()
    assert not place.downloads.delete(str(place.path()))


def test_only_a_model_of_this_folder_is_deleted(tmp_path: Path) -> None:
    place = Place(tmp_path)
    place.path().parent.mkdir(parents=True)
    other = tmp_path / "other.gguf"
    note = place.path("notes.txt")
    for file in (other, note):
        file.write_bytes(b"made up")
    names = [str(other), f"{place.folder}/../other.gguf", str(note), "other.gguf"]
    assert [place.downloads.delete(name) for name in names] == [False] * 4
    assert other.exists() and note.exists()
