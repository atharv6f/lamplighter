"""The words that tell a model how to write a page, and what went wrong in one."""

from lamplighter.ports import PageFault, PageFaultKind

_MOST_LINE_CHARS = 200

HOW_TO = """\
Write a page as one HTML file with its CSS and JavaScript inside it. It is shown
beside a chat, in a place 480 to 1,200 pixels wide.

- It works with what is in it. No libraries, and no fonts, pictures or data from an
  address. Draw with SVG or canvas. A pressed link opens nothing, and alert, confirm
  and prompt do nothing, so ask and answer on the page itself.
- It keeps nothing itself, and localStorage is empty each time. If it has something
  to keep, such as a log or a list, make a sheet for it first, or find the one there
  is. The rows it starts with go in the sheet too. Give the two different titles,
  such as "Run log" for the page and "Runs" for the sheet. Then put the sheet's id in
  the page's head. A calculator needs no sheet.

<meta name="rows" content="a-0123456789ab">

Its script then has these. "Training" is the name of a table in the sheet:

const rows = await lamplighter.rows("Training")
// [{"id": "p-0123456789ab", "Day": "2026-01-11", "Weight": 60, "Done": true}]
await lamplighter.save("Training", rows[0].id, {"Weight": 62.5})
const id = await lamplighter.add("Training", {"Day": "2026-01-12", "Weight": 62.5})
await lamplighter.remove("Training", id)
lamplighter.behind(best, "Training", [rows[0]])
const today = lamplighter.today // "2026-01-12"
lamplighter.onChange(draw)
draw()

- A row has its own id, and a value for each column under the column's name, written
  just as in the sheet. A number is a number, a day is "2026-01-31", a tick is true
  or false, and an empty cell is null.
- Take today from lamplighter.today, which is the user's own day, also without a sheet.
  new Date().toISOString() is a day ahead or behind for part of each day. A day is
  midnight in UTC once it is a Date, so count and show days in UTC alone:
  const day = new Date(lamplighter.today); day.setUTCDate(day.getUTCDate() - 6);
  day.toISOString().slice(0, 10)
  day.toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", day: "numeric"})
- Write a number with value.toLocaleString("en-US", {maximumFractionDigits: 2}), and
  don't cut zeros off its text: 10 would be 1. Round a time to whole seconds before
  you part it into minutes and seconds, or 7:59.6 is 7:60.
- A field for a number that can have a part needs step="any". Show a dash where a sum
  would divide by 0.
- onChange calls draw each time rows have changed, and not when the page opens, so
  call it once yourself. Let draw ask for the rows and show the whole page from them.
- behind shows the rows of a number when the user presses it. Call it in draw for
  each total, average or best you show, with the number's element and the rows it was
  made from.
- Save, add and remove work only right after the user presses or types something, and
  not when the page opens or by a timer. They fail with an error whose message says
  why: catch it and show the message.
- Keep every text at 12 pixels or more, also in a chart that shrinks with the page.
- Show the text of a row with textContent, never with innerHTML.
- To send or add something the page has whole, give it a button that calls
  lamplighter.act, with one of these:
  await lamplighter.act("gmail", {to: ["lee@halyard.example"], subject: "...",
    text: "..."})
  await lamplighter.act("calendar", {title: "...", start: "2026-01-12T09:30",
    end: "2026-01-12T10:00", where: "...", notes: "..."}) // or both as "2026-01-12"
  await lamplighter.act("notion", {title: "...", text: "..."})
  await lamplighter.act("slack", {channel: "C0123456789", text: "..."})
  The app shows the user all of it to change or refuse, and picks the account. act then
  gives true once it was done and false when it wasn't or nobody can tell. That can
  take minutes, so disable the button until then. Save right after a true if the sheet
  should say so. act fails with an error for a wrong form: catch it, show its message
  and enable the button again.
- For what has to be written or looked up first, give the page a button that calls
  lamplighter.ask("Plan my next week from this log."). That puts the words and a link to
  the page in the user's message box, for them to send to you.
- act and ask work without a sheet too, and only right after a press. One press does
  one of them, once.
- Put no made-up rows in the page or the sheet. Say on the page when there are none
  yet.

To change a page, use replace for a few words, or write for all of it."""


# What each fault says. `{when}` is what the page was being tried on.
_FAULTS: dict[PageFaultKind, str] = {
    "stopped": "the script stopped when {when} ({error}).",
    "refused": (
        "asking for rows, saving one, or act failed when {when}. Check the names of the"
        " table and the columns, or of act's form. ask and act work only after a press."
    ),
    "blocked": "something from an address was blocked. Put it in the page.",
    "stuck": (
        "the page was still busy after seconds when {when}, so nothing on it can be"
        " pressed. Look for a loop that doesn't end."
    ),
    "empty": "the page shows nothing when {when}.",
    "wide": (
        "the page runs out of a place 480 pixels wide. Let it wrap, or let the wide"
        " part scroll."
    ),
    "no_value": (
        "the page shows undefined, NaN or [object Object]. Check the names of the"
        " columns, and what an empty cell gives."
    ),
    "rows_not_asked": (
        "the page asked for no rows when {when}, so it shows none. onChange doesn't"
        " call its function then: call it once yourself."
    ),
    "saved_by_itself": (
        "the page tried to save a row when {when}, and nothing was saved. Put the rows"
        " it starts with in the sheet, and save only what the user presses or types."
    ),
}


def told(fault: PageFault, html: str, when: str) -> str:
    """Say what went wrong in the page when `when`, with the line it was on."""
    what = _FAULTS[fault.kind].format(when=when, error=fault.error)
    line = _line(html, fault.line)
    if line is None:
        return what[0].upper() + what[1:]
    return f"Line {fault.line}: {what} The line is: {line}"


def _line(html: str, number: int | None) -> str | None:
    lines = html.split("\n")
    if number is None or number > len(lines):
        return None
    return lines[number - 1].strip()[:_MOST_LINE_CHARS] or None
