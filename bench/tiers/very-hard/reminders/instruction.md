`remind/` is a small reminder service, and `README.md` says how it should
behave. Its users say that on the nights the clocks change they get a
reminder twice, or at the wrong time; that after the laptop sleeps for a
few days they get a flood of old reminders; and that some monthly
reminders never come.

Fix the service so that, after any sequence of its commands, every
`tick` prints exactly what `README.md` says it should, in any zone, across
clocks going forward and back, ticks that stop for days, and ticks at a
time earlier than one before. Keep the commands, their options and the
format of what they print as `README.md` gives them.

The check runs eighty such sequences with Python's standard library only,
each with `REMIND_HOME` set to a new, empty folder.
