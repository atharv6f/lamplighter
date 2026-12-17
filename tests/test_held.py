"""A held value: what a part reads at each use, which a setting's change replaces."""

from lamplighter.core import Held


def test_a_put_is_what_every_later_get_gives() -> None:
    held = Held("Europe/Lisbon")
    assert held.get() == "Europe/Lisbon"
    held.put("Asia/Tokyo")
    assert held.get() == "Asia/Tokyo"
    assert held.get() == "Asia/Tokyo"
