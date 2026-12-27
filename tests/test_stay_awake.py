"""Keeping the Mac awake begins and ends with what is wanted, once each."""

from collections.abc import Callable

from lamplighter.app.stay_awake import StayAwake


def test_the_mac_is_held_awake_only_while_it_is_wanted() -> None:
    did: list[str] = []
    wanted = [False]

    def start() -> Callable[[], None]:
        did.append("held")
        return lambda: did.append("let go")

    awake = StayAwake(start, lambda: wanted[0])
    awake.look()
    assert did == []
    wanted[0] = True
    awake.look()
    awake.look()
    assert did == ["held"]
    wanted[0] = False
    awake.look()
    awake.look()
    assert did == ["held", "let go"]
    wanted[0] = True
    awake.look()
    assert did == ["held", "let go", "held"]
