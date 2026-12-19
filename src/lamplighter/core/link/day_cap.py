"""Whether the day's caps end at once the run a message from you would go to."""

from lamplighter.core.day_tally import DayCount


def cap_ends_its_run(
    used: DayCount, caps: tuple[int, int], starts_run: bool, on_this_mac: bool
) -> bool:
    """Say whether the run a message goes to would end at once at a daily cap.

    `used` is what today spent and started, `caps` the dollars cap in
    millionths of a dollar and the runs cap, `starts_run` whether the
    message starts a run rather than joining an open one, and
    `on_this_mac` whether the run uses only the model on this Mac. The
    lane ends any pass once today's spend reaches the dollars cap, but
    not a run kept on this Mac, which spends no dollars. It holds only a
    new run to the runs cap, and that run is counted once it starts, so
    it is one too many when today's started runs are already at the cap.
    """
    micro_dollars, runs = caps
    spent = not on_this_mac and used.micro_dollars >= micro_dollars
    return spent or (starts_run and used.runs >= runs)
