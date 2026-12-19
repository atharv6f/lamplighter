"""What a challenge to change the loop's settings says."""

from lamplighter.core.link import Difference
from lamplighter.core.link.loop_lines import loop_lines


def test_each_change_is_one_line_the_harness_wrote() -> None:
    lines = loop_lines(
        (
            Difference("wait", False, True),
            Difference("month_dollars", 40, 60),
            Difference("machine_hours", None, 1),
            Difference("machine_hours", 1, 12),
            Difference("machine_hours", 12, None),
            Difference("wait", True, False),
        )
    )
    assert [line.source for line in lines] == ["harness"] * 6
    assert [line.text for line in lines] == [
        "The wait may put a candidate in use when you say nothing.",
        "Trials may spend up to $60 a month.",
        "Trials may run for up to 1 hour a month.",
        "Trials may run for up to 12 hours a month.",
        "Trials have no limit on machine time.",
        "A candidate goes in use only with your yes.",
    ]
