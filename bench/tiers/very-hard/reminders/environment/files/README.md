# remind

Reminders for one person, kept in `reminders.json` in the folder that
`REMIND_HOME` names.

    python3 -m remind zone Europe/London
    python3 -m remind add "Stretch" --at 10:00 --every day
    python3 -m remind add "Bins out" --at 19:00 --every week --on mon,thu
    python3 -m remind add "Pay rent" --at 09:00 --every month --day 31
    python3 -m remind add "Dentist" --at 14:30 --on-date 2026-11-02
    python3 -m remind rm 3
    python3 -m remind list
    python3 -m remind tick --now 2026-03-29T01:00:00Z

`add` prints the new reminder's id. Times are wall-clock times in the zone
set with `zone`, which is UTC until one is set.

## Ticks

The service runs `tick` about once a minute with the true time in UTC.
`tick` prints each reminder that came due after the last tick and at or
before the given time, one line each:

    2026-03-29 09:00 BST  #2 Pay rent

That is the local date and time it came due, the zone's abbreviation at
that moment, two spaces, `#` and the reminder's id, a space and its text.
Lines are in the order the reminders came due, and by id when two came
due at the same moment.

- The first tick only marks the time, and prints nothing.
- A tick at a time no later than the latest tick so far prints nothing,
  and the latest tick stays where it was. Clocks get set back; reminders
  must not come again because of it.
- When a reminder came due more than once since the last tick, because
  ticks stopped for a while, it is printed once, for the latest time it
  came due, with ` (N missed)` after the text, N being how many earlier
  times it came due since the last tick.

## When a reminder is due

- `--every day`: each day at its time.
- `--every week --on DAYS`: each of the days, written `mon` to `sun` and
  joined by commas, at its time.
- `--every month --day N`: day N of each month at its time, or the
  month's last day when it has fewer days than N.
- `--on-date DATE`: that date at its time, once.

When the clocks go forward past a reminder's time, so that the time does
not happen that day, it comes due as much later as the clocks went
forward: 01:30 on a night when 01:00 becomes 02:00 comes due at 02:30.
When the clocks go back and a time happens twice, the reminder comes due
the first time only.
