"""The real wall round the programs that open images and PDFs or work out sheets.

These run under the `sandbox` marker, on a Mac and in the macOS job. Each
probe is run without the wall too, where it must succeed, so a probe that
could never work proves nothing by failing. Every file is one the test wrote.
"""

import asyncio
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import PDF_PROGRAM
from lamplighter.adapters.builtin_tools.pdf_text import PdfText, pdf_text
from lamplighter.adapters.docx_reader import CHILD as WORD_CHILD
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.adapters.ironcalc_calculator import CHILD as FORMULA_CHILD
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.openpyxl_workbooks import CHILD as WORKBOOK_CHILD
from lamplighter.adapters.openpyxl_workbooks import OpenpyxlReader
from lamplighter.adapters.pdfium_reader import CHILD as PDF_CHILD
from lamplighter.adapters.pdfium_reader import PdfiumReader
from lamplighter.adapters.pillow_images import CHILD, PillowImagePreparer
from lamplighter.adapters.seatbelt import opener_wall
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import load_config
from lamplighter.app.main import image_preparer
from lamplighter.ports import (
    CellError,
    Formula,
    PdfPages,
    PreparedImage,
    ReadWordFile,
    ReadWorkbook,
)
from tests.made_pdf import SCAN, drawn_pdf, made_pdf
from tests.made_up_images import png, two_halves, written
from tests.made_word_file import word_file
from tests.made_workbook import flat_costs

pytestmark = pytest.mark.sandbox

RUN_SECONDS = 30


@pytest.fixture
def home_folder() -> Iterator[Path]:
    root = Path.home() / f"lamplighter-image-wall-test-{os.getpid()}"
    (root / "state").mkdir(parents=True)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def wall_for(root: Path, program: Path = CHILD) -> tuple[str, ...]:
    # As the app builds it: the checkout is protected, though it holds the
    # program and often the packages.
    return opener_wall(str(program), str(root / "state"), (str(REPO_ROOT),))


def ends_well(wall: tuple[str, ...], code: str) -> bool:
    """Say whether a line of Python runs to its end in the image program's place."""
    ended = subprocess.run(
        [*wall, sys.executable, "-I", "-c", code],
        env={},
        cwd="/",
        capture_output=True,
        timeout=RUN_SECONDS,
        check=False,
    )
    return ended.returncode == 0


@pytest.mark.parametrize("form", ["PNG", "JPEG", "WEBP", "GIF"])
def test_an_image_of_each_format_is_prepared_behind_the_wall(
    home_folder: Path, form: str
) -> None:
    preparer = PillowImagePreparer(wall_for(home_folder))
    data = written(two_halves(3000, 2000), form)
    found = asyncio.run(preparer.prepare(data))
    assert isinstance(found, PreparedImage), found
    assert found.width < 3000


def test_the_same_image_comes_out_with_and_without_the_wall(home_folder: Path) -> None:
    data = png(3000, 2000)
    walled = asyncio.run(PillowImagePreparer(wall_for(home_folder)).prepare(data))
    assert walled == asyncio.run(PillowImagePreparer(()).prepare(data))


@pytest.mark.parametrize("data", [made_pdf("Green tea", "Black tea"), drawn_pdf(SCAN)])
def test_a_pdf_is_read_the_same_with_and_without_the_wall(
    home_folder: Path, data: bytes
) -> None:
    walled = asyncio.run(PdfiumReader(wall_for(home_folder, PDF_CHILD)).read(data))
    assert isinstance(walled, PdfPages), walled
    assert walled == asyncio.run(PdfiumReader(()).read(data))


def test_a_pdf_a_tool_reads_comes_out_the_same_behind_the_wall(
    home_folder: Path,
) -> None:
    body = made_pdf("Green tea", "Black tea")
    walled = asyncio.run(pdf_text(body, 1000, 30, wall_for(home_folder, PDF_PROGRAM)))
    assert isinstance(walled, PdfText), walled
    assert walled == asyncio.run(pdf_text(body, 1000, 30, ()))


def test_a_sheet_is_worked_out_behind_the_wall(home_folder: Path) -> None:
    calculator = IronCalcCalculator(wall_for(home_folder, FORMULA_CHILD))
    grid = ((2, 3, Formula("=A1*B1")), ("tea", None, Formula("=1/0")))
    worked = asyncio.run(calculator.work_out(grid))
    assert worked == ((2, 3, 6), ("tea", None, CellError("#DIV/0!")))


def test_an_excel_file_is_read_behind_the_wall(home_folder: Path) -> None:
    data = flat_costs()
    reader = OpenpyxlReader(wall_for(home_folder, WORKBOOK_CHILD))
    walled = asyncio.run(reader.read(data))
    assert isinstance(walled, ReadWorkbook), walled
    assert walled == asyncio.run(OpenpyxlReader(()).read(data))


def test_a_word_file_is_read_behind_the_wall(home_folder: Path) -> None:
    data = word_file(lambda file: file.add_paragraph("The red boat", "List Bullet"))
    walled = asyncio.run(DocxReader(wall_for(home_folder, WORD_CHILD)).read(data))
    assert isinstance(walled, ReadWordFile), walled
    assert walled == asyncio.run(DocxReader(()).read(data))


def test_python_itself_starts_behind_the_wall(home_folder: Path) -> None:
    # Without this, every refusal below could be Python failing to start.
    assert ends_well(
        wall_for(home_folder), "import PIL.Image, pypdfium2, ironcalc, openpyxl, docx"
    )


def test_the_image_program_reads_no_file_of_yours(home_folder: Path) -> None:
    for place in (home_folder / "note.txt", home_folder / "state" / "store.txt"):
        place.write_text("made-up decoy text")
        code = f"open({str(place)!r}).read()"
        assert ends_well((), code)
        assert not ends_well(wall_for(home_folder), code)


def test_the_image_program_reads_only_itself_in_the_checkout(
    home_folder: Path,
) -> None:
    for place in (REPO_ROOT / "pyproject.toml", CHILD.parent / "preparer.py"):
        code = f"open({str(place)!r}).read()"
        assert ends_well((), code)
        assert not ends_well(wall_for(home_folder), code)
    listed = f"import os; os.listdir({str(REPO_ROOT)!r})"
    assert ends_well((), listed)
    assert not ends_well(wall_for(home_folder), listed)


def test_the_app_s_own_preparer_opens_an_image() -> None:
    preparer = image_preparer(load_config(REPO_ROOT / "lamplighter.toml"))
    found = asyncio.run(preparer.prepare(png(640, 480)))
    assert isinstance(found, PreparedImage), found


def test_the_image_program_writes_no_file(home_folder: Path, tmp_path: Path) -> None:
    for place in (home_folder / "made", tmp_path / "made", Path("/tmp") / "made-up"):
        code = (
            f"import os; open({str(place)!r}, 'w').close(); os.remove({str(place)!r})"
        )
        assert ends_well((), code)
        assert not ends_well(wall_for(home_folder), code)


def test_the_image_program_connects_to_nothing(home_folder: Path) -> None:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        address = listener.getsockname()
        code = f"import socket; socket.create_connection({address!r}, 5)"
        assert ends_well((), code)
        assert not ends_well(wall_for(home_folder), code)


@pytest.mark.parametrize(
    "code",
    [
        "import os; os.fork() or os._exit(0)",
        "import os; os.execv('/bin/echo', ['echo'])",
        "import subprocess; subprocess.run(['/bin/echo'], check=True)",
    ],
)
def test_the_image_program_starts_no_other_program(
    home_folder: Path, code: str
) -> None:
    assert ends_well((), code)
    assert not ends_well(wall_for(home_folder), code)
