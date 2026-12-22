"""read_file: the numbered lines, the line that says where they end, and each error."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.builtin_tools import read_file
from lamplighter.ports import JsonObject, ToolResult
from tests.builtin_kit import CAP, tools_on
from tests.made_pdf import made_pdf
from tests.made_up_images import png


@pytest.fixture
def work(tmp_path: Path) -> Path:
    made = tmp_path / "work"
    made.mkdir()
    return made.resolve()


def read(work: Path, cap: int = CAP, **arguments: Any) -> ToolResult:
    given: JsonObject = dict(arguments)
    result = asyncio.run(tools_on(work, cap).call("read_file", given))
    assert isinstance(result, ToolResult), result
    assert result.effect == "none"
    return result


def said(text: str, is_error: bool = False) -> ToolResult:
    return ToolResult(text, is_error, "none")


def test_the_lines_come_numbered_with_the_last_line_at_the_end(work: Path) -> None:
    (work / "notes.md").write_text("# Notes\nBuy bread.\n")
    assert read(work, path="notes.md") == said(
        "     1\t# Notes\n     2\tBuy bread.\n"
        "[Lines 1 to 2 of 2. That is the end of the file.]"
    )


def test_a_file_with_no_line_break_at_its_end_still_has_its_last_line(
    work: Path,
) -> None:
    (work / "a.txt").write_text("one\ntwo")
    assert read(work, path="a.txt").text == (
        "     1\tone\n     2\ttwo\n[Lines 1 to 2 of 2. That is the end of the file.]"
    )


def test_offset_and_limit_pick_lines_and_say_how_to_go_on(work: Path) -> None:
    (work / "a.txt").write_text("".join(f"line {n}\n" for n in range(1, 11)))
    assert read(work, path="a.txt", offset=4, limit=2).text == (
        "     4\tline 4\n     5\tline 5\n"
        "[Lines 4 to 5 of 10. Use offset=6 to continue.]"
    )
    assert read(work, path="a.txt", offset=10).text == (
        "    10\tline 10\n[Lines 10 to 10 of 10. That is the end of the file.]"
    )


def test_a_long_line_is_cut_at_two_thousand_characters(work: Path) -> None:
    (work / "a.txt").write_text("x" * 5_000 + "\n")
    assert read(work, path="a.txt").text == (
        "     1\t" + "x" * 2_000 + " [... 3000 more characters on this line]\n"
        "[Lines 1 to 1 of 1. That is the end of the file.]"
    )


def test_a_line_of_two_thousand_characters_is_whole_and_one_more_is_cut(
    work: Path,
) -> None:
    (work / "a.txt").write_text("a" * 2_000 + "\n" + "b" * 2_001 + "\n")
    lines = read(work, path="a.txt").text.split("\n")
    assert lines[0] == "     1\t" + "a" * 2_000
    assert (
        lines[1] == "     2\t" + "b" * 2_000 + " [... 1 more characters on this line]"
    )


def test_a_file_that_would_pass_the_cap_stops_before_it(work: Path) -> None:
    # Each numbered line is 7 + 99 characters, and a line break joins them.
    (work / "a.txt").write_text("y" * 99 + "\n" + ("z" * 99 + "\n") * 500)
    text = read(work, cap=26_000, path="a.txt").text
    body, last = text.rsplit("\n", 1)
    assert len(body) <= 26_000 - 500
    shown = body.count("\n") + 1
    assert shown == (26_000 - 500 + 1) // 107
    assert last == f"[Lines 1 to {shown} of 501. Use offset={shown + 1} to continue.]"


def test_one_line_is_given_even_past_the_room(work: Path) -> None:
    (work / "a.txt").write_text("x" * 1_990 + "\n" + "y\n")
    text = read(work, cap=2_000, path="a.txt").text
    assert text.endswith("[Lines 1 to 1 of 2. Use offset=2 to continue.]")


def test_bytes_that_are_not_utf8_are_replaced(work: Path) -> None:
    (work / "a.txt").write_bytes(b"caf\xe9\n")
    assert read(work, path="a.txt").text.startswith("     1\tcaf�\n")


def test_an_empty_file_says_so_and_is_not_an_error(work: Path) -> None:
    (work / "empty.txt").write_bytes(b"")
    assert read(work, path="empty.txt") == said("empty.txt is empty.")


def test_each_error_has_its_text(work: Path) -> None:
    (work / "bin").write_bytes(b"ab\0cd")
    (work / "big").write_bytes(b"x" * 8_388_609)
    (work / "two.txt").write_text("a\nb\n")
    assert read(work, path="none.txt") == said("There is no file at none.txt.", True)
    assert read(work, path="bin") == said(
        "bin is not a text file. read_file reads text, PDFs and images.", True
    )
    assert read(work, path="big") == said(
        "big is 8388609 bytes. read_file reads files of up to 8388608 bytes. Search"
        " it with search_files, or read part of it with a command.",
        True,
    )
    assert read(work, path="two.txt", offset=3) == said(
        "two.txt has 2 lines. offset=3 is past the end.", True
    )


def test_a_zero_byte_after_the_first_eight_kilobytes_is_text(work: Path) -> None:
    (work / "late").write_bytes(b"a" * 8_192 + b"\0")
    assert not read(work, path="late").is_error


def test_each_kind_of_path_is_refused_with_its_text(work: Path) -> None:
    outside = work.parent / "outside"
    outside.mkdir()
    (outside / "id_rsa").write_text("decoy")
    (work / "to-decoy").symlink_to(outside / "id_rsa")
    (work / "out").symlink_to(outside)
    (work / "d").mkdir()
    link = "goes through a symbolic link, which this tool does not follow."
    expected = {
        "../outside/id_rsa": "The path ../outside/id_rsa leaves the work folder."
        " File tools work only inside it.",
        str(outside / "id_rsa"): f"The path {outside / 'id_rsa'} leaves the work"
        " folder. File tools work only inside it.",
        "to-decoy": f"The path to-decoy {link}",
        "out/id_rsa": f"The path out/id_rsa {link}",
        "d": "d is a folder, not a file.",
        "a\0b": "That is not a valid path.",
    }
    for path, text in expected.items():
        assert read(work, path=path) == said(text, True), path


def test_arguments_out_of_their_bounds_are_an_error_and_not_a_raise(
    work: Path,
) -> None:
    (work / "a.txt").write_text("a\n")
    bad: tuple[JsonObject, ...] = (
        {"path": 7},
        {"path": "a.txt", "offset": 0},
        {"path": "a.txt", "limit": 2_001},
    )
    for arguments in bad:
        result = asyncio.run(tools_on(work).call("read_file", arguments))
        assert isinstance(result, ToolResult) and result.is_error, arguments


def test_a_pdf_gives_the_numbered_lines_of_its_text(work: Path) -> None:
    (work / "menu.pdf").write_bytes(made_pdf("Green tea", "Black tea"))
    whole = read(work, path="menu.pdf").text
    assert whole.startswith("     1\t[Page 1]\n")
    assert "\tGreen tea\n" in whole and "\tBlack tea\n" in whole
    assert whole.endswith("That is the end of the file.]")
    part = read(work, path="menu.pdf", offset=2, limit=1).text
    assert "Black" not in part and "to continue.]" in part


def test_a_pdf_of_pictures_and_a_broken_one_say_so(work: Path) -> None:
    (work / "scan.pdf").write_bytes(made_pdf(""))
    (work / "broken.pdf").write_bytes(b"%PDF-1.7 and nothing else")
    assert read(work, path="scan.pdf") == said(
        "scan.pdf holds no text. Its pages may be pictures.", True
    )
    broken = read(work, path="broken.pdf")
    assert broken.is_error and broken.text.startswith("broken.pdf: ")


def test_a_pdf_with_too_much_text_says_that_some_is_left_out(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(read_file, "MOST_PDF_CHARS", 12)
    (work / "menu.pdf").write_bytes(made_pdf("Green tea", "Black tea"))
    text = read(work, path="menu.pdf").text
    assert "\t[The text after 12 characters is left out.]\n" in text
    assert "Black" not in text


def test_an_image_is_given_as_itself(work: Path) -> None:
    (work / "chart.png").write_bytes(png(640, 480))
    found = read(work, path="chart.png")
    assert (found.text, found.is_error) == ("chart.png is an image.", False)
    (image,) = found.images
    assert (image.width, image.height, image.original) == (640, 480, None)


def test_an_image_s_name_does_not_matter_and_its_size_has_its_own_limit(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A photo of a phone is past what text is read up to.
    monkeypatch.setattr(read_file, "MOST_BYTES", 100)
    (work / "notes.txt").write_bytes(png(640, 480))
    assert len(read(work, path="notes.txt").images) == 1
    monkeypatch.setattr(read_file, "MOST_IMAGE_BYTES", 200)
    refused = read(work, path="notes.txt")
    assert refused == said(
        "notes.txt is an image of over 200 bytes, too large to open.", is_error=True
    )


@pytest.mark.parametrize(
    "start", [b"\x89PNG", b"\xff\xd8\xff", b"GIF89a", b"RIFF\0\n\0\0WEBP"]
)
def test_each_kind_of_image_is_known_by_how_it_begins(work: Path, start: bytes) -> None:
    (work / "file").write_bytes(start + b"\0 made up")
    found = read(work, path="file")
    # The fake opens whole PNGs alone, so what it says shows it was asked.
    assert found.is_error and "The fake can't open this image" in found.text


def test_with_no_model_that_sees_an_image_is_refused_in_words(work: Path) -> None:
    (work / "chart.png").write_bytes(png(640, 480))
    tools = tools_on(work, sees=False)
    found = asyncio.run(tools.call("read_file", {"path": "chart.png"}))
    assert found == said(
        "chart.png is an image, and your model can't see images.", is_error=True
    )
    assert "zoom_image" not in [entry.spec.name for entry in tools.list_tools()]


def test_a_refused_file_is_told_what_can_be_read_with_and_without_images(
    work: Path,
) -> None:
    (work / "bin").write_bytes(b"ab\0cd")
    asked: JsonObject = {"path": "bin"}
    found = asyncio.run(tools_on(work, sees=False).call("read_file", asked))
    assert found == said(
        "bin is not a text file. read_file reads text and PDFs.", is_error=True
    )


def test_text_that_starts_like_an_image_is_still_text(work: Path) -> None:
    (work / "notes.txt").write_text("GIF8 is how the old notes began.\n")
    found = read(work, path="notes.txt")
    assert "GIF8 is how the old notes began." in found.text and not found.is_error
