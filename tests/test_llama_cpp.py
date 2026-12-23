"""Tests for finding llama.cpp's server, and downloading it the first time."""

import asyncio
import hashlib
import io
import tarfile
from pathlib import Path

import httpx
import pytest

from lamplighter.app.llama_cpp import BUILD, URL, llama_server
from lamplighter.ports import Failure

FILES = {"llama-server": b"made-up program", "libllama.dylib": b"made-up library"}


def archive(folder: str = f"llama-{BUILD}/") -> bytes:
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w:gz") as tar:
        for name, data in FILES.items():
            info = tarfile.TarInfo(folder + name)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
    return held.getvalue()


class Release:
    """llama.cpp's release, answering with a made-up archive."""

    def __init__(self, answer: httpx.Response | Exception) -> None:
        self.answer = answer
        self.asked: list[str] = []

    def client(self) -> httpx.AsyncClient:
        def give(request: httpx.Request) -> httpx.Response:
            self.asked.append(str(request.url))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

        return httpx.AsyncClient(transport=httpx.MockTransport(give))

    def get(self, models: Path, sha256: str | None = None) -> Path | Failure:
        made = hashlib.sha256(archive()).hexdigest() if sha256 is None else sha256
        return asyncio.run(llama_server(self.client, models, made))


@pytest.mark.parametrize("folder", [f"llama-{BUILD}/", "build/bin/", ""])
def test_it_is_downloaded_once_with_its_libraries_beside_it(
    tmp_path: Path, folder: str
) -> None:
    models = tmp_path / "models"
    made = archive(folder)
    release = Release(httpx.Response(200, content=made))
    sha256 = hashlib.sha256(made).hexdigest()
    program = release.get(models, sha256)
    assert program == models / f"llama.cpp-{BUILD}" / "bin" / "llama-server"
    assert isinstance(program, Path)
    assert {p.name: p.read_bytes() for p in program.parent.iterdir()} == FILES
    assert program.stat().st_mode & 0o100
    assert release.get(models, sha256) == program
    assert release.asked == [URL]
    # Nothing it was unpacked with is left.
    assert [p.name for p in models.iterdir()] == [f"llama.cpp-{BUILD}"]


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (httpx.ConnectError("made-up lost network"), "made-up lost network"),
        (httpx.Response(404), "404"),
        (httpx.Response(200, content=b"other"), "SHA-256"),
    ],
)
def test_a_download_that_goes_wrong_leaves_nothing(
    tmp_path: Path, answer: httpx.Response | Exception, says: str
) -> None:
    failed = Release(answer).get(tmp_path)
    assert isinstance(failed, Failure)
    assert (failed.kind, says in failed.message) == ("unavailable", True)
    assert list(tmp_path.iterdir()) == []


def test_a_folder_of_yours_in_the_way_is_left_alone(tmp_path: Path) -> None:
    yours = tmp_path / f"llama.cpp-{BUILD}" / "notes.txt"
    yours.parent.mkdir()
    yours.write_text("made up")
    failed = Release(httpx.Response(200, content=archive())).get(tmp_path)
    assert isinstance(failed, Failure)
    assert failed.message.startswith("llama.cpp could not be kept")
    assert list(tmp_path.rglob("*")) == [yours.parent, yours]
