"""Images on the model on this Mac, through the real loop and tools. Costs no money.

The default test run leaves them out. Start the server, then run them by hand:

    scripts/local_model.sh lamplighter.toml local WEIGHTS
    uv run pytest -m live_local -s tests/live/test_local_images.py

The image program runs behind the real wall, so they need macOS. Each image
is drawn here: a screen of made-up tickets, each with a code. One is read
whole, one is so large that its text can only be read with a closer look,
and one is opened by the model from the work folder.
"""

import random
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from tests.live.local_turn import Added, asked

pytestmark = pytest.mark.live_local

# With none of the letters and digits that look alike.
LETTERS = "ACDEFGHJKMNPQRTUVWXY34679"


def tickets(width: int, height: int, text: int, seed: int) -> tuple[bytes, list[str]]:
    """Draw ten tickets over the whole screen, and give the PNG and their codes."""
    rng = random.Random(seed)
    codes = ["".join(rng.choices(LETTERS, k=6)) for _ in range(10)]
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(text)
    for number, code in enumerate(codes, 1):
        across = rng.randint(0, width * 7 // 10)
        down = (number * 2 - 1) * height // 21
        draw.text((across, down), f"Ticket {number}: {code}", "black", font)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue(), codes


def test_a_screenshot_in_a_message_is_read(tmp_path: Path) -> None:
    image, codes = tickets(1288, 812, 18, 1)
    found = asked(tmp_path, "What is the code of ticket 4?", Added([image]))
    assert codes[3] in found.answer


def test_small_text_in_a_large_image_is_read_with_a_closer_look(
    tmp_path: Path,
) -> None:
    # Half as large once the image is shrunk, too small to read there.
    image, codes = tickets(5152, 2896, 15, 2)
    found = asked(tmp_path, "What is the code of ticket 7?", Added([image]))
    assert "zoom_image" in found.called
    assert codes[6] in found.answer


def test_an_image_in_the_work_folder_is_opened_and_read(tmp_path: Path) -> None:
    image, codes = tickets(1288, 812, 18, 3)
    ask = "Open tickets.png and tell me the code of ticket 2."
    found = asked(tmp_path, ask, Added(in_folder=[("tickets.png", image)]))
    assert "read_file" in found.called and found.images
    assert codes[1] in found.answer
