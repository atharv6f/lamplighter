"""The words that tell a model how to write a page, and what went wrong in one."""

from lamplighter.ports import PageFault

_MOST_LINE_CHARS = 200

HOW_TO = """\
Write a page as one HTML file with its CSS and JavaScript inside it. It is shown
beside a chat, in a place 480 to 1,200 pixels wide.

- It works with what is in it. No libraries, and no fonts, pictures or data from an
  address. Draw with SVG or canvas. A pressed link opens nothing, and alert, confirm
  and prompt do nothing, so ask and answer on the page itself.
- It keeps nothing itself. If it has something to keep, such as a log or a list,
  make a sheet for it first, or find the one there is. Then put the sheet's id in the
  page's head. A calculator needs no sheet.

<meta name="rows" content="a-0123456789ab">

Its script then has these. "Training" is the name of a table in the sheet:

const rows = await lamplighter.rows("Training")
// [{"id": "p-0123456789ab", "Day": "2026-01-11", "Weight": 60, "Done": true}]
await lamplighter.save("Training", rows[0].id, {"Weight": 62.5})
const id = await lamplighter.add("Training", {"Day": "2026-01-12", "Weight": 62.5})
await lamplighter.remove("Training", id)
lamplighter.onChange(draw)

- A row has its own id, and a value for each column under the column's name, written
  just as in the sheet. A number is a number, a day is "2026-01-31", a tick is true
  or false, and an empty cell is null.
- onChange calls draw each time rows have changed. Let draw ask for the rows and show
  the whole page from them.
- Save, add and remove work only right after the user presses or types something, and
  not when the page opens or by a timer. They fail with an error whose message says
  why: catch it and show the message.
- Show the text of a row with textContent, never with innerHTML.
- Put no made-up rows in the page or the sheet. Say on the page when there are none
  yet.

To change a page, use replace for a few words, or write for all of it."""


def told(fault: PageFault, html: str, when: str) -> str:
    """Say what went wrong in the page when `when`, with the line it was on."""
    match fault.kind:
        case "stopped":
            what = f"the script stopped when {when} ({fault.error})."
        case "refused":
            what = (
                f"asking for rows, or saving one, failed when {when}. Check the names"
                " of the table and the columns."
            )
        case "blocked":
            what = "something from an address was blocked. Put it in the page."
        case "stuck":
            what = (
                f"the page was still busy after seconds when {when}, so nothing on it"
                " can be pressed. Look for a loop that doesn't end."
            )
        case "empty":
            what = f"the page shows nothing when {when}."
        case "wide":
            what = (
                "the page runs out of a place 480 pixels wide. Let it wrap, or let the"
                " wide part scroll."
            )
        case "no_value":
            what = (
                "the page shows undefined, NaN or [object Object]. Check the names of"
                " the columns, and what an empty cell gives."
            )
    line = _line(html, fault.line)
    if line is None:
        return what[0].upper() + what[1:]
    return f"Line {fault.line}: {what} The line is: {line}"


def _line(html: str, number: int | None) -> str | None:
    lines = html.split("\n")
    if number is None or number > len(lines):
        return None
    return lines[number - 1].strip()[:_MOST_LINE_CHARS] or None
