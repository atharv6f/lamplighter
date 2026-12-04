The photo shop had an outage on the morning of 14 March 2027. Its four
services log to `/var/log/services/`: the gateway, orders, payments and
the database, each in its own format and some in their own time zone.
`skew.txt` says how far each host's clock was off when it was checked
the evening before, and `events.md` lists twelve events of the outage,
`E1` to `E12`.

Find each event in the logs and work out when it truly happened, in UTC,
correcting each host's clock by `skew.txt`. Write `timeline.txt` with the
twelve ids, one per line, earliest first.

Then write `cause.txt`. Its first line is the id of the event that
caused the outage: the one of the twelve that the failures follow from,
which the logs show by what each failure says. Its second line is the two
numbers in the logs that show why it failed, separated by one space: the
number of database connections that orders asked for, then the most
connections the database takes.
