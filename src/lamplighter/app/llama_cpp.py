"""Finds llama.cpp's server for model files, and downloads it the first time.

It is one fixed build, so a model file runs the same on every Mac, whatever
else is installed there. b13672 is the first this product uses that reads the
images of Muse Glimmer 1.5, which llama.cpp learned on 18 December 2026. The
archive is llama.cpp's own release, checked against its SHA-256.
"""

import asyncio
import hashlib
import io
import tarfile
import tempfile
from collections.abc import Callable
from pathlib import Path

import httpx

from lamplighter.ports import Failure

BUILD = "b13672"
URL = (
    "https://github.com/ggml-org/llama.cpp/releases/download/"
    f"{BUILD}/llama-{BUILD}-bin-macos-arm64.tar.gz"
)
SHA256 = "12d10f66f24bdf499e1debd83312d6fd920d5d0b6cedbcf37928215218fb4bae"
_FOLDER = f"llama.cpp-{BUILD}"
_PROGRAM = "llama-server"
_OK = 200


async def llama_server(
    http: Callable[[], httpx.AsyncClient], models: Path, sha256: str = SHA256
) -> Path | Failure:
    """Give the server's program in the folder `models`, downloaded if it is not there.

    `sha256` is the archive's, which a test gives its own of.
    """
    program = models / _FOLDER / "bin" / _PROGRAM
    if program.is_file():
        return program
    try:
        async with http() as client:
            answer = await client.get(URL)
    except httpx.HTTPError as error:
        return _failed(f"llama.cpp could not be downloaded: {error}.")
    if answer.status_code != _OK:
        return _failed(f"llama.cpp's download answered {answer.status_code}.")
    if hashlib.sha256(answer.content).hexdigest() != sha256:
        return _failed("llama.cpp's download does not have its SHA-256.")
    try:
        await asyncio.to_thread(_unpacked, answer.content, program)
    except OSError as error:
        return _failed(f"llama.cpp could not be kept: {error.strerror}.")
    return program


def _unpacked(archive: bytes, program: Path) -> None:
    """Unpack the archive so that the program is at its path, or nothing is there.

    The program's libraries lie beside it in the archive, so its whole
    folder is kept. A folder of this build that is there without the
    program is not touched, and is an error.
    """
    models = program.parents[2]
    models.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".llama.cpp-", dir=models) as fresh:
        held, whole = Path(fresh) / "archive", Path(fresh) / _FOLDER
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            tar.extractall(held, filter="data")
        [found] = held.rglob(_PROGRAM)
        whole.mkdir()
        found.parent.rename(whole / "bin")
        whole.rename(models / _FOLDER)


def _failed(message: str) -> Failure:
    return Failure(
        kind="unavailable", effect="none", message=message, source="llama.cpp"
    )
