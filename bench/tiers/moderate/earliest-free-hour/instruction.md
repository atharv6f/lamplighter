`calendars/` holds the calendars of Ana, Bo and Chidi as iCalendar files.
It is now Friday 26 March 2027, 12:00 in London. Find the earliest hour
from now when all three are free, for a meeting held in London working
hours: it starts on the hour or the half hour, at or after now, and lies
wholly between 09:00 and 17:00 London time on a Monday to Friday.

Write `slot.txt` with its start in London time as `YYYY-MM-DD HH:MM`.

How to read the calendars:

- An event blocks its time from its start up to its end. One that ends at
  10:00 leaves 10:00 free.
- A time with `TZID=Europe/London` is London time. A time ending in `Z` is
  UTC. The clocks in London go forward an hour on 28 March 2027.
- An event with `VALUE=DATE` lasts whole days, from its start date up to
  but not including its end date, and blocks those days entirely.
- `RRULE:FREQ=WEEKLY;BYDAY=...` repeats an event every week on the days
  named, at the same clock time it was written in: London time for a
  London event, UTC for a UTC one. `UNTIL` is the last moment an
  occurrence may start. `EXDATE` removes the occurrence that starts then.
