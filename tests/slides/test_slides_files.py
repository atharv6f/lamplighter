"""The PowerPoint file of a deck, made from the slides as the app lays them out."""

from dataclasses import dataclass, field, replace
from datetime import date

from lamplighter.app.slides_files import SlidesFiles
from lamplighter.ports import Failure, LaidOutSlide, LaidOutSlides, SlideSection
from tests.artifact_kit import part_id
from tests.slides.kit import MadeUpLayout, run, saved

TODAY = date(2026, 1, 12)
SLIDES = LaidOutSlides(
    tuple(LaidOutSlide(part_id(n), "ffffff", (), ()) for n in (2, 6))
)


@dataclass
class NotingWriter:
    """Writes no real file, and each one has other bytes, as real ones have."""

    given: list[tuple[str, tuple[str, ...]]] = field(
        default_factory=list[tuple[str, tuple[str, ...]]]
    )

    sections: tuple[SlideSection, ...] = ()

    def write(
        self,
        title: str,
        slides: LaidOutSlides,
        notes: tuple[str, ...],
        sections: tuple[SlideSection, ...] = (),
    ) -> bytes:
        """Note what was asked for."""
        self.given.append((title, notes))
        self.sections = sections
        return b"file %d" % len(self.given)


def test_the_file_has_the_notes_of_each_slide_in_order() -> None:
    layout, writer = MadeUpLayout(SLIDES), NotingWriter()
    at = saved()
    assert run(SlidesFiles(layout, writer).powerpoint(at, TODAY)) == b"file 1"
    said = [str(part.body["notes"]) for part in at.parts if part.kind == "slide"]
    assert any(said)
    assert writer.given == [(at.head.title, tuple(said))]
    assert layout.asked == [(at.head.artifact_id, at.version, None)]


def test_the_pieces_of_a_file_are_cut_from_one_file() -> None:
    files, at = SlidesFiles(MadeUpLayout(SLIDES), NotingWriter()), saved()
    assert run(files.powerpoint(at, TODAY)) == run(files.powerpoint(at, TODAY))
    newer = replace(at, version=at.version + 1)
    assert run(files.powerpoint(newer, TODAY)) == b"file 2"


def test_no_file_is_made_when_the_app_can_not_lay_the_slides_out() -> None:
    closed = Failure("unavailable", "none", "The app is closed.", "the app")
    layout, writer = MadeUpLayout(closed), NotingWriter()
    files, at = SlidesFiles(layout, writer), saved()
    assert run(files.powerpoint(at, TODAY)) == closed
    # It is asked again, so a file can be made once the app is open.
    layout.gives = SLIDES
    assert run(files.powerpoint(at, TODAY)) == b"file 1"
