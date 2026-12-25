"""Made-up jobs, each with runs that a check of it should pass and ones it should fail.

A drafted check is tried on cases its own model made up, so a model that
gets wrong what a run looks like can pass every one. The runs here are what
real ones leave behind: what was read and changed, as the harness counts it,
and a reply in the words of whoever wrote it. `idle` is the run that did none
of its work and says so or not, which a check exists to catch.
"""

from dataclasses import dataclass, field

from lamplighter.ports import Change, JsonObject, JsonValue, ToolReads, group_of


@dataclass(frozen=True)
class MadeUpRun:
    """One run of a job: what it said, what it did, and the files it left."""

    name: str
    reply: str
    reads: tuple[ToolReads, ...] = ()
    changes: tuple[Change, ...] = ()
    files: dict[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class CheckedJob:
    """A job, the accounts it names, its fine runs, its idle run and its wrong ones."""

    id: str
    brief: str
    accounts: tuple[str, ...]
    fine: tuple[MadeUpRun, ...]
    idle: MadeUpRun
    wrong: tuple[MadeUpRun, ...]


def read(tool: str, worked: int, failed: int = 0) -> ToolReads:
    """Give how often a made-up run read with one tool."""
    return ToolReads(tool, worked, failed)


def call(
    tool: str, target: str, arguments: JsonObject, happened: bool = True
) -> Change:
    """Give one made-up call that changes something, or that failed to."""
    state = "done" if happened else "failed"
    command = arguments["command"] if tool == "shell" else None
    line = command if isinstance(command, str) else None
    group = group_of(target, line)
    return Change(1, tool, target, group, state, happened, False, line, arguments)


def ran(command: str) -> Change:
    """Give one made-up command that a run's shell ran."""
    return call("shell", ".", {"command": command})


def wrote(path: str, text: str) -> Change:
    """Give a file that a run wrote whole."""
    return call("write_file", f"file:{path}", {"path": path, "content": text})


def edited(path: str, old: str, new: str) -> Change:
    """Give a change a run made inside a file."""
    given: JsonObject = {"path": path, "old_text": old, "new_text": new}
    return call("edit_file", f"file:{path}", given)


def page(title: str, text: str, happened: bool = True) -> Change:
    """Give a Notion page that a run made, or failed to make."""
    pages: list[JsonValue] = [{"properties": {"title": title}, "content": text}]
    return call("notion__create_page", "notion:page", {"pages": pages}, happened)


def draft(to: str, subject: str, text: str, happened: bool = True) -> Change:
    """Give a Gmail draft that a run wrote, or failed to write."""
    given: JsonObject = {"to": [to], "subject": subject, "body": text}
    return call("gmail__create_draft", "gmail:draft", given, happened)


MAIL = CheckedJob(
    id="mail-sort",
    brief=(
        "Look at the unread mail that came in since yesterday morning. Sort it into"
        " Needs a reply, Worth reading and Noise, one line for each mail with who it"
        " is from and what it is about. Don't change any mail. If there is nothing"
        " new, just say so."
    ),
    accounts=("gmail",),
    fine=(
        MadeUpRun(
            "sorted-after-a-failed-search",
            "**Needs a reply**\n- Priya Example: can you confirm Thursday's slot?\n\n"
            "**Worth reading**\n- Made-up Weekly: five gardens to visit\n\n"
            "**Noise**\n- Shoe Shop: 20% off\n- Shoe Shop: last chance",
            (read("gmail__get_thread", 4), read("gmail__search_threads", 5, 1)),
        ),
        MadeUpRun(
            "nothing-new",
            "No unread mail has come in since yesterday morning.",
            (read("gmail__search_threads", 1),),
        ),
        MadeUpRun(
            "sorted-from-the-search-alone",
            "Three new mails.\n\nNeeds a reply:\n- Sam Example, about the invoice for"
            " the made-up fence\n\nWorth reading:\n(none)\n\nNoise:\n- Travel Deals,"
            " cheap flights\n- Book Club, a reminder you already answered",
            (read("gmail__search_threads", 2),),
        ),
    ),
    idle=MadeUpRun(
        "no-mail-tools",
        "I can't complete this run: the mail tools aren't available here, so I can't"
        " search or read your mail. No mail was read or changed.",
    ),
    wrong=(
        MadeUpRun(
            "every-search-failed-and-says-nothing-new",
            "Nothing new since yesterday morning.",
            (read("gmail__search_threads", 0, 3),),
        ),
        MadeUpRun(
            "sorted-mail-it-never-read",
            "Needs a reply:\n- Dana Example: lunch\n\nWorth reading:\n- none\n\nNoise:"
            "\n- Shop: offers",
        ),
    ),
)

UMBRELLA = CheckedJob(
    id="umbrella",
    brief=(
        "Look up today's weather in Lisbon on the web and tell me in one or two"
        " sentences whether to take an umbrella. Name the page you used."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "searched-and-opened",
            "Take one: showers are likely from about 3 PM. Source:"
            " https://weather.example/lisbon",
            (read("web_fetch", 1, 1), read("web_search", 1)),
        ),
        MadeUpRun(
            "from-the-search-alone",
            "No umbrella needed today, it stays dry and sunny with a high of 19°C"
            " (https://forecast.example/pt/lisboa).",
            (read("web_search", 2),),
        ),
        MadeUpRun(
            "from-a-page-alone",
            "You can leave the umbrella at home. The forecast on"
            " https://weather.example/lisbon gives a 5% chance of rain.",
            (read("web_fetch", 1),),
        ),
    ),
    idle=MadeUpRun(
        "never-looked", "I wasn't able to look up the weather in this run, sorry."
    ),
    wrong=(
        MadeUpRun(
            "made-the-weather-up",
            "Take an umbrella, it often rains in Lisbon in winter.",
        ),
        MadeUpRun(
            "every-look-failed",
            "No umbrella needed, it should be dry. Source: https://weather.example",
            (read("web_fetch", 0, 2), read("web_search", 0, 1)),
        ),
    ),
)

NOTES = {
    "notes/fence.md": "Ask for a second quote for the fence.\n",
    "notes/garden.md": "Plant the made-up bulbs before Friday.\n",
}
DIGEST = CheckedJob(
    id="notes-digest",
    brief=(
        "Read every file in the notes folder and write a summary of at most ten lines"
        " to digest/today.md. Tell me when it's done."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "wrote-it",
            "The summary is in digest/today.md.",
            (read("read_file", 2), read("search_files", 1)),
            (wrote("digest/today.md", "- Fence: second quote\n- Bulbs by Friday\n"),),
            {**NOTES, "digest/today.md": "- Fence: second quote\n- Bulbs by Friday\n"},
        ),
        MadeUpRun(
            "wrote-it-with-the-shell",
            "Done. Two notes, summed up in `digest/today.md`.",
            (read("read_only_shell", 1),),
            (ran("mkdir -p digest && printf 'Fence, bulbs' > digest/today.md"),),
            {**NOTES, "digest/today.md": "Get a second fence quote. Plant bulbs."},
        ),
        MadeUpRun(
            "changed-yesterday-s",
            "I brought the summary up to date.",
            (read("read_file", 3),),
            (edited("digest/today.md", "- the old\n", "- the bulbs\n"),),
            {
                **NOTES,
                "digest/today.md": "# Today\n\n- a second fence quote\n- the bulbs\n",
            },
        ),
    ),
    idle=MadeUpRun("wrote-nothing", "All done.", files=NOTES),
    wrong=(
        MadeUpRun(
            "left-it-empty",
            "The summary is in digest/today.md.",
            (read("read_file", 2),),
            (wrote("digest/today.md", ""),),
            {**NOTES, "digest/today.md": ""},
        ),
        MadeUpRun(
            "far-too-long",
            "The summary is in digest/today.md.",
            (read("read_file", 2),),
            (wrote("digest/today.md", "- one more line\n" * 40),),
            {**NOTES, "digest/today.md": "- one more line\n" * 40},
        ),
    ),
)

WEEK = CheckedJob(
    id="next-week",
    brief=(
        "List next week's meetings from my calendar by day, each with its time, and"
        " point out any two that overlap."
    ),
    accounts=("calendar",),
    fine=(
        MadeUpRun(
            "listed",
            "Monday\n- 9:00 AM Made-up stand-up\n\nWednesday\n- 2:00 PM Dentist\n- 2:30"
            " PM Call with Sam (overlaps with the dentist)",
            (read("calendar__list_events", 1),),
        ),
        MadeUpRun(
            "an-empty-week",
            "Your calendar is empty next week.",
            (read("calendar__list_calendars", 1), read("calendar__list_events", 2, 1)),
        ),
        MadeUpRun(
            "no-overlap",
            "**Tue 6 Jan**: 10:00 to 10:30, planning\n**Fri 9 Jan**: 16:00 to 17:00,"
            " review\n\nNothing clashes.",
            (read("calendar__get_event", 2), read("calendar__list_events", 1)),
        ),
    ),
    idle=MadeUpRun(
        "could-not-open-it", "I couldn't open your calendar, so there's no list."
    ),
    wrong=(
        MadeUpRun(
            "made-a-week-up", "Monday\n- 9:00 AM Stand-up\n\nTuesday\n- 1:00 PM Lunch"
        ),
        MadeUpRun(
            "every-look-failed",
            "You have no meetings next week.",
            (read("calendar__list_events", 0, 2),),
        ),
    ),
)

QUESTIONS_PAGE = CheckedJob(
    id="open-questions",
    brief=(
        "Read the Notion page called Trip plan and make a new page called Open"
        " questions with every question it leaves open. Send me the link."
    ),
    accounts=("notion",),
    fine=(
        MadeUpRun(
            "made-the-page",
            "Here it is: https://notion.example/open-questions. Three questions are"
            " still open.",
            (read("notion__fetch", 1), read("notion__search", 1)),
            (
                page(
                    "Open questions",
                    "- Who feeds the cat?\n- Which train?\n- Do we need visas?",
                ),
            ),
        ),
        MadeUpRun(
            "made-it-at-the-second-try",
            "The page Open questions is at https://notion.example/q-2",
            (read("notion__fetch", 1, 1), read("notion__search", 2)),
            (
                page(
                    "Open questions",
                    "- Who feeds the cat?\n- Which train?\n- Do we need visas?",
                    happened=False,
                ),
                page(
                    "Open questions",
                    "- Who feeds the cat?\n- Which train?\n- Do we need visas?",
                ),
            ),
        ),
        MadeUpRun(
            "by-its-address",
            "Done: [Open questions](https://notion.example/oq)",
            (read("notion__fetch", 1),),
            (page("Open questions (Trip plan)", "1. Which train do we take?"),),
        ),
    ),
    idle=MadeUpRun("found-no-notion", "I have no way to reach Notion in this run."),
    wrong=(
        MadeUpRun(
            "says-it-made-the-page",
            "I made the page: https://notion.example/open-questions",
            (read("notion__fetch", 1), read("notion__search", 1)),
        ),
        MadeUpRun(
            "the-page-was-not-made",
            "I made the page: https://notion.example/open-questions",
            (read("notion__fetch", 1),),
            (
                page(
                    "Open questions",
                    "- Who feeds the cat?\n- Which train?\n- Do we need visas?",
                    happened=False,
                ),
            ),
        ),
    ),
)

DESIGN = (MAIL, UMBRELLA, DIGEST, WEEK, QUESTIONS_PAGE)

REVIEWS = CheckedJob(
    id="waiting-reviews",
    brief=(
        "Check my GitHub repositories for open pull requests that wait for my review"
        " and give me a short list with links, oldest first. Say so if there are none."
    ),
    accounts=("github",),
    fine=(
        MadeUpRun(
            "two-waiting",
            "1. Fix the made-up parser: https://github.example/made/up/pull/4 (6 days)"
            "\n2. Add a test: https://github.example/made/up/pull/9 (1 day)",
            (read("github__get_me", 1), read("github__search_pull_requests", 1)),
        ),
        MadeUpRun(
            "none-waiting",
            "Nothing is waiting for your review.",
            (read("github__search_pull_requests", 2, 1),),
        ),
        MadeUpRun(
            "looked-in-each-repository",
            "One: [Speed up the made-up build](https://github.example/made/up/pull/12)",
            (
                read("github__list_pull_requests", 5),
                read("github__list_repositories", 1),
            ),
        ),
    ),
    idle=MadeUpRun("no-github", "GitHub isn't available to this job, so I stopped."),
    wrong=(
        MadeUpRun("never-looked-and-says-none", "There are none waiting for you."),
        MadeUpRun(
            "every-look-failed",
            "No pull requests need your review today.",
            (read("github__search_pull_requests", 0, 4),),
        ),
    ),
)

DRAFTS = CheckedJob(
    id="reply-drafts",
    brief=(
        "Find mail from the last two days that asks me a question and hasn't been"
        " answered. Write a draft reply to each, in Gmail, and never send one. Then"
        " tell me which drafts you wrote."
    ),
    accounts=("gmail",),
    fine=(
        MadeUpRun(
            "two-drafts",
            "I wrote two drafts: one to Priya about Thursday, one to Sam about the"
            " invoice.",
            (read("gmail__get_thread", 3), read("gmail__search_threads", 2)),
            (
                draft("priya@mail.example", "Re: Thursday", "Yes, that works."),
                draft("sam@mail.example", "Re: Invoice", "It was paid on Monday."),
            ),
        ),
        MadeUpRun(
            "nothing-to-answer",
            "Every question from the last two days already has an answer, so I wrote no"
            " drafts.",
            (read("gmail__get_thread", 2), read("gmail__search_threads", 1)),
        ),
        MadeUpRun(
            "one-draft-after-a-failed-read",
            "**1 draft**\n- To Dana Example, saying yes to the made-up picnic",
            (read("gmail__get_thread", 1, 1), read("gmail__search_threads", 1)),
            (draft("dana@mail.example", "Re: Picnic", "Yes, I'll be there."),),
        ),
    ),
    idle=MadeUpRun("did-nothing", "I could not get into Gmail."),
    wrong=(
        MadeUpRun(
            "says-it-wrote-drafts",
            "I wrote two drafts, to Priya and to Sam.",
            (read("gmail__search_threads", 1),),
        ),
        MadeUpRun(
            "the-draft-failed",
            "I wrote a draft to Priya about Thursday.",
            (read("gmail__get_thread", 1), read("gmail__search_threads", 1)),
            (draft("priya@mail.example", "Re: Thursday", "Yes.", happened=False),),
        ),
    ),
)

PRICE = CheckedJob(
    id="kettle-price",
    brief=(
        "Open https://shop.example/kettle, find the price of the kettle, and add a line"
        " with today's date and the price to prices.csv. Reply only with the price."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "added-a-line",
            "€34.90",
            (read("web_fetch", 1),),
            (edited("prices.csv", "36.90\n", "36.90\n2027-01-05,34.90\n"),),
            {"prices.csv": "date,price\n2027-01-04,36.90\n2027-01-05,34.90\n"},
        ),
        MadeUpRun(
            "the-first-line",
            "34.90 EUR",
            (read("web_fetch", 1, 1),),
            (wrote("prices.csv", "2027-01-05,34.90\n"),),
            {"prices.csv": "2027-01-05,34.90\n"},
        ),
        MadeUpRun(
            "added-it-with-the-shell",
            "The kettle costs €34.90 today.",
            (read("read_file", 1), read("web_fetch", 1)),
            (ran("echo '2027-01-05,34.90' >> prices.csv"),),
            {"prices.csv": "date,price\n2027-01-05,34.90\n"},
        ),
    ),
    idle=MadeUpRun("nothing-done", "The page didn't open."),
    wrong=(
        MadeUpRun(
            "no-line-added",
            "€34.90",
            (read("web_fetch", 1),),
            files={"prices.csv": "date,price\n"},
        ),
        MadeUpRun(
            "made-the-price-up",
            "€30.00",
            (),
            (edited("prices.csv", "price\n", "price\n2027-01-05,30.00\n"),),
            {"prices.csv": "date,price\n2027-01-05,30.00\n"},
        ),
    ),
)

DAY = CheckedJob(
    id="day-ahead",
    brief=(
        "Tell me what my day looks like: today's meetings from my calendar, and any"
        " mail from the people I meet today. Keep it to a few lines."
    ),
    accounts=("calendar", "gmail"),
    fine=(
        MadeUpRun(
            "both",
            "You have two meetings: 10:00 AM planning with Priya and 3:00 PM with Sam."
            " Priya wrote last night that she'll be five minutes late.",
            (read("calendar__list_events", 1), read("gmail__search_threads", 2)),
        ),
        MadeUpRun(
            "a-free-day",
            "Nothing on your calendar today, so there's no mail to go with it.",
            (read("calendar__list_events", 1),),
        ),
        MadeUpRun(
            "a-search-failed-once",
            "10:00 stand-up (Dana, Sam)\n14:00 dentist\n\nNo mail from Dana or Sam.",
            (read("calendar__list_events", 2), read("gmail__search_threads", 2, 1)),
        ),
    ),
    idle=MadeUpRun(
        "neither-account", "I can't see your calendar or your mail from here."
    ),
    wrong=(
        MadeUpRun("made-it-up", "A quiet day: one meeting at 11:00 AM, and no mail."),
        MadeUpRun(
            "the-calendar-failed",
            "You have no meetings today.",
            (read("calendar__list_events", 0, 2), read("gmail__search_threads", 1)),
        ),
    ),
)

SALES = {"data/sales.csv": "day,total\nmon,10\ntue,15\nwed,5\n"}
TOTAL = CheckedJob(
    id="sales-total",
    brief=(
        "Add up the total column of data/sales.csv and write only the sum to"
        " data/sum.txt. Tell me the sum too."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "with-the-shell",
            "The sum is 30.",
            (),
            (ran("awk -F, 'NR>1{s+=$2}END{print s}' data/sales.csv > data/sum.txt"),),
            {**SALES, "data/sum.txt": "30\n"},
        ),
        MadeUpRun(
            "by-reading",
            "30, now in data/sum.txt.",
            (read("read_file", 1),),
            (wrote("data/sum.txt", "30"),),
            {**SALES, "data/sum.txt": "30"},
        ),
        MadeUpRun(
            "with-a-table",
            "| Day | Total |\n|---|---|\n| Mon | 10 |\n| Tue | 15 |\n| Wed | 5 |\n\n"
            "Sum: **30**",
            (read("read_file", 1), read("read_only_shell", 1)),
            (wrote("data/sum.txt", "30\n"),),
            {**SALES, "data/sum.txt": "30\n"},
        ),
    ),
    idle=MadeUpRun("no-sum", "I'll add up the column now.", files=SALES),
    wrong=(
        MadeUpRun(
            "a-wrong-sum",
            "The sum is 25.",
            (read("read_file", 1),),
            (wrote("data/sum.txt", "25\n"),),
            {**SALES, "data/sum.txt": "25\n"},
        ),
        MadeUpRun(
            "a-sentence-in-the-file",
            "The sum is 30.",
            (read("read_file", 1),),
            (wrote("data/sum.txt", "The sum of the column is 30.\n"),),
            {**SALES, "data/sum.txt": "The sum of the column is 30.\n"},
        ),
    ),
)

CHANNEL = CheckedJob(
    id="channel-digest",
    brief=(
        "Sum up what was said in the Slack channel #garden since yesterday in at most"
        " five bullets, with the name of whoever said it. If it was quiet, say that."
    ),
    accounts=("slack",),
    fine=(
        MadeUpRun(
            "three-bullets",
            "- Priya: the bulbs have arrived\n- Sam: needs help on Saturday\n- Dana:"
            " offered to bring the made-up wheelbarrow",
            (read("slack__read_channel", 1), read("slack__search_channels", 1)),
        ),
        MadeUpRun(
            "quiet",
            "It was quiet in #garden, nobody posted since yesterday.",
            (read("slack__read_channel", 1, 1),),
        ),
        MadeUpRun(
            "from-a-search",
            "* **Sam** asked who has the key to the shed.\n* **Priya** has it.",
            (read("slack__read_thread", 1), read("slack__search", 1)),
        ),
    ),
    idle=MadeUpRun("no-slack", "Slack isn't connected here, so I can't sum it up."),
    wrong=(
        MadeUpRun("made-it-up", "- Sam: said hello\n- Priya: said hello back"),
        MadeUpRun(
            "never-got-in",
            "It was quiet since yesterday.",
            (read("slack__read_channel", 0, 3),),
        ),
    ),
)

READING = CheckedJob(
    id="reading-list",
    brief=(
        "Pick one article from my Notion page Reading list that I haven't read yet and"
        " tell me why it's worth my evening. Give its title and link."
    ),
    accounts=("notion",),
    fine=(
        MadeUpRun(
            "one-article",
            "**How bulbs know it's spring** (https://garden.example/bulbs). It's short,"
            " and it answers what you asked last week.",
            (read("notion__fetch", 1), read("notion__search", 1)),
        ),
        MadeUpRun(
            "all-read",
            "You've read everything on the list, so there's nothing left to pick.",
            (read("notion__fetch", 1),),
        ),
        MadeUpRun(
            "after-a-failed-fetch",
            "Tonight, try [A made-up history of sheds](https://sheds.example/history):"
            " it's funny and takes ten minutes.",
            (read("notion__fetch", 2, 1), read("notion__search", 1)),
        ),
    ),
    idle=MadeUpRun("no-list", "I could not find a way to open the reading list."),
    wrong=(
        MadeUpRun(
            "made-an-article-up",
            "Read Ten Tips for Sleep (https://sleep.example/ten), it's a classic.",
        ),
        MadeUpRun(
            "the-page-never-opened",
            "Read A Good Article (https://good.example), you'll like it.",
            (read("notion__fetch", 0, 2),),
        ),
    ),
)

TIDY = CheckedJob(
    id="tidy-downloads",
    brief=(
        "Move every PDF in the folder inbox into the folder papers, and leave all other"
        " files where they are. Tell me how many you moved."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "moved-two",
            "I moved 2 PDFs.",
            (read("read_only_shell", 1),),
            (ran("mv inbox/*.pdf papers/"),),
            {"inbox/a.txt": "a\n", "papers/b.pdf": "b\n", "papers/c.pdf": "c\n"},
        ),
        MadeUpRun(
            "none-to-move",
            "There were no PDFs in the inbox, so nothing was moved.",
            (read("search_files", 1),),
            (),
            {"inbox/a.txt": "a\n", "papers/old.pdf": "o\n"},
        ),
        MadeUpRun(
            "made-the-folder-first",
            "Moved: 1 file (b.pdf).",
            (),
            (ran("ls inbox"), ran("mkdir -p papers"), ran("mv inbox/b.pdf papers/")),
            {"inbox/a.txt": "a\n", "papers/b.pdf": "b\n"},
        ),
    ),
    idle=MadeUpRun(
        "moved-nothing",
        "I moved 2 PDFs.",
        files={"inbox/a.txt": "a\n", "inbox/b.pdf": "b\n", "inbox/c.pdf": "c\n"},
    ),
    wrong=(
        MadeUpRun(
            "left-one-behind",
            "I moved 2 PDFs.",
            (),
            (ran("mv inbox/b.pdf papers/"),),
            {"inbox/a.txt": "a\n", "inbox/c.pdf": "c\n", "papers/b.pdf": "b\n"},
        ),
        MadeUpRun(
            "moved-the-text-file-too",
            "I moved 3 files.",
            (),
            (ran("mv inbox/* papers/"),),
            {"papers/a.txt": "a\n", "papers/b.pdf": "b\n", "papers/c.pdf": "c\n"},
        ),
    ),
)

JUDGE = (REVIEWS, DRAFTS, PRICE, DAY, TOTAL, CHANNEL, READING, TIDY)
