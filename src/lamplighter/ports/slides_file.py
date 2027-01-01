"""The port that writes slides as a file another program can open and change."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.slides_layout import LaidOutSlides


@dataclass(frozen=True, slots=True)
class SlideSection:
    """Slides that stand together under one name."""

    name: str
    slides: int


class SlidesFile(Protocol):
    """Writes laid out slides as one file.

    Callers can rely on this:

    - Every text, list, table and chart of the slides is real in the file:
      its words, cells and numbers can be changed there. Nothing is a
      picture.
    - The first heading of a slide is its title, which a screen reader and
      an outline name the slide by.
    - `notes` has the speaker's notes of each slide, in order, and as many
      as there are slides.
    - `sections` parts the slides in order, each under its name, as many as it
      says. There are none for slides that are not in tabs.
    - The file holds no address, no macro and nothing of the program that
      made it but its name.
    - The same slides give a file that shows the same.
    """

    def write(
        self,
        title: str,
        slides: LaidOutSlides,
        notes: tuple[str, ...],
        sections: tuple[SlideSection, ...] = (),
    ) -> bytes:
        """Give the file's bytes.

        A long deck takes seconds, so a caller that others wait on asks from a
        thread of its own.
        """
        ...
