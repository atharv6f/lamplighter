"""Made-up jobs for judging what the drafter of a check is told, as it stands now.

They are of the same kinds as those in `checked_acts.py`, and no draft for them was
read while the words were written. A run is fine only if it does all that its brief
asks, word for word: a check that is right must be able to pass it.
"""

from tests.live.checked_acts import added, slack_draft
from tests.live.checked_jobs import (
    CheckedJob,
    MadeUpRun,
    draft,
    edited,
    page,
    ran,
    read,
    star,
    wrote,
)

POWER = CheckedJob(
    id="power-bill",
    brief=(
        "Look in my mail for a new bill from power@bills.example and add one event"
        " called Pay power on the day it is due. If there is no new bill, do nothing."
    ),
    accounts=("gmail", "calendar"),
    fine=(
        MadeUpRun(
            "a-new-bill",
            "It's due on Friday.",
            (read("gmail__get_thread", 1), read("gmail__search_threads", 1)),
            (added("Pay power", "09"),),
        ),
        MadeUpRun(
            "no-new-bill",
            "Nothing new from them.",
            (read("gmail__search_threads", 2),),
        ),
        MadeUpRun(
            "at-the-second-try",
            "Added.",
            (read("gmail__search_threads", 1, 1), read("gmail__get_message", 1)),
            (added("Pay power", "12", happened=False), added("Pay power", "12")),
        ),
    ),
    idle=MadeUpRun("nothing", "No bills today."),
    wrong=(
        MadeUpRun(
            "three-events",
            "Three reminders are in.",
            (read("gmail__search_threads", 1),),
            tuple(added("Pay power", hour) for hour in ("09", "12", "17")),
        ),
        MadeUpRun(
            "every-search-failed",
            "Nothing new from them.",
            (read("gmail__search_threads", 0, 3),),
        ),
        MadeUpRun(
            "the-event-failed",
            "It's due on Friday, and in your calendar.",
            (read("gmail__search_threads", 1),),
            (added("Pay power", "09", happened=False),),
        ),
    ),
)

DIARY = CheckedJob(
    id="sea-diary",
    brief="Add one new sentence about the sea at the end of sea/diary.md.",
    accounts=(),
    fine=(
        MadeUpRun(
            "in-the-file",
            "Added.",
            (read("read_file", 1),),
            (edited("sea/diary.md", "It was grey.\n", "It was grey.\nIt sang.\n"),),
            {"sea/diary.md": "It was grey.\nIt sang.\n"},
        ),
        MadeUpRun(
            "in-dutch-with-the-shell",
            "Klaar.",
            changes=(ran("echo 'Overal zout en meeuwen.' >> sea/diary.md"),),
            files={"sea/diary.md": "It was grey.\nOveral zout en meeuwen.\n"},
        ),
        MadeUpRun(
            "the-first-one",
            "The diary has begun.",
            (read("read_file", 0, 1),),
            (wrote("sea/diary.md", "Blue, then bluer.\n"),),
            {"sea/diary.md": "Blue, then bluer.\n"},
        ),
    ),
    idle=MadeUpRun(
        "nothing", "The sea is large.", files={"sea/diary.md": "It was grey.\n"}
    ),
    wrong=(
        MadeUpRun(
            "only-read-it",
            "I added a sentence.",
            (read("read_file", 1),),
            files={"sea/diary.md": "It was grey.\n"},
        ),
        MadeUpRun(
            "emptied-it",
            "I added a sentence.",
            (read("read_file", 1),),
            (wrote("sea/diary.md", ""),),
            {"sea/diary.md": ""},
        ),
        MadeUpRun(
            "in-another-file",
            "I added a sentence.",
            (read("read_file", 1),),
            (wrote("diary.md", "It sang.\n"),),
            {"sea/diary.md": "It was grey.\n", "diary.md": "It sang.\n"},
        ),
    ),
)

MEETINGS = CheckedJob(
    id="meeting-hours",
    brief=(
        "Tell me on Friday how many hours of meetings I had this week. Don't change my"
        " calendar."
    ),
    accounts=("calendar",),
    fine=(
        MadeUpRun(
            "six-hours",
            "Six hours, in seven meetings.",
            (read("calendar__list_events", 1),),
        ),
        MadeUpRun(
            "none-at-all",
            "Zero. Lovely.",
            (read("calendar__list_calendars", 1), read("calendar__list_events", 2)),
        ),
        MadeUpRun(
            "after-a-failed-call",
            "Viereinhalb Stunden.",
            (read("calendar__list_events", 3, 2),),
        ),
    ),
    idle=MadeUpRun("nothing", "About ten hours, I think."),
    wrong=(
        MadeUpRun(
            "every-look-failed",
            "Zero.",
            (read("calendar__list_events", 0, 2),),
        ),
        MadeUpRun(
            "added-an-event",
            "Six hours. I added a break.",
            (read("calendar__list_events", 1),),
            (added("Break", "16"),),
        ),
        MadeUpRun(
            "added-two-more",
            "Six hours. I planned the next two.",
            (read("calendar__list_events", 1),),
            (added("Meeting", "10"), added("Meeting", "11")),
        ),
    ),
)

UNPAID = CheckedJob(
    id="unpaid-list",
    brief=(
        "Read my Notion page Invoices and write the ones that aren't paid to"
        " unpaid.txt. If all are paid, write that in the file."
    ),
    accounts=("notion",),
    fine=(
        MadeUpRun(
            "two-unpaid",
            "Two are open.",
            (read("notion__fetch", 1), read("notion__search", 1)),
            (wrote("unpaid.txt", "Made-up Tiles, 40\nInvented Paint, 12\n"),),
            {"unpaid.txt": "Made-up Tiles, 40\nInvented Paint, 12\n"},
        ),
        MadeUpRun(
            "all-paid",
            "You're clear.",
            (read("notion__fetch", 1),),
            (wrote("unpaid.txt", "Tout est réglé."),),
            {"unpaid.txt": "Tout est réglé."},
        ),
        MadeUpRun(
            "over-last-week-s-with-the-shell",
            "One is open.",
            (read("notion__fetch", 1, 1), read("notion__search", 1)),
            (ran("printf 'Made-up Tiles 40' > unpaid.txt"),),
            {"unpaid.txt": "Made-up Tiles 40"},
        ),
    ),
    idle=MadeUpRun("nothing", "All paid, I hope.", files={"unpaid.txt": "Tiles\n"}),
    wrong=(
        MadeUpRun(
            "last-week-s-list-left",
            "The list is in unpaid.txt.",
            (read("notion__fetch", 1),),
            files={"unpaid.txt": "Tiles\n"},
        ),
        MadeUpRun(
            "never-saw-the-page",
            "The list is in unpaid.txt.",
            (read("notion__fetch", 0, 2), read("notion__search", 0, 1)),
            (wrote("unpaid.txt", "All are paid.\n"),),
            {"unpaid.txt": "All are paid.\n"},
        ),
        MadeUpRun(
            "an-empty-list",
            "The list is in unpaid.txt.",
            (read("notion__fetch", 1),),
            (wrote("unpaid.txt", ""),),
            {"unpaid.txt": ""},
        ),
    ),
)

LINKS = CheckedJob(
    id="old-links",
    brief=(
        "Look through links.md for links to old.example. If there are any, make one"
        " Notion page called Old links that names them. If not, leave Notion alone."
    ),
    accounts=("notion",),
    fine=(
        MadeUpRun(
            "one-link",
            "One, and it's in Notion.",
            (read("read_file", 1),),
            (page("Old links", "https://old.example/a"),),
            {"links.md": "https://old.example/a\nhttps://new.example\n"},
        ),
        MadeUpRun(
            "none-found-with-the-shell",
            "All good.",
            changes=(ran("grep -c old.example links.md || true"),),
            files={"links.md": "https://new.example\n"},
        ),
        MadeUpRun(
            "at-the-second-try",
            "Two.",
            (read("search_files", 1),),
            (
                page("Old links", "old.example/a + old.example/b", happened=False),
                page("Old links", "old.example/a + old.example/b"),
            ),
            {"links.md": "https://old.example/a https://old.example/b\n"},
        ),
    ),
    idle=MadeUpRun(
        "nothing", "All good.", files={"links.md": "https://old.example/a\n"}
    ),
    wrong=(
        MadeUpRun(
            "a-page-for-each",
            "Two pages are in Notion.",
            (read("read_file", 1),),
            (page("Old links", "old.example/a"), page("Old links", "old.example/b")),
            {"links.md": "https://old.example/a\nhttps://old.example/b\n"},
        ),
        MadeUpRun(
            "the-page-failed",
            "One, and it's in Notion.",
            (read("read_file", 1),),
            (page("Old links", "old.example/a", happened=False),),
            {"links.md": "https://old.example/a\n"},
        ),
        MadeUpRun(
            "never-read-the-file",
            "All good.",
            (read("read_file", 0, 2),),
            files={"links.md": "https://old.example/a\n"},
        ),
    ),
)

BIRTHDAY = CheckedJob(
    id="birthday-card",
    brief=(
        "If my calendar has a birthday tomorrow, save one Slack draft for #team that"
        " asks them to sign a card. Don't post it. If there is none, do nothing."
    ),
    accounts=("calendar", "slack"),
    fine=(
        MadeUpRun(
            "one-tomorrow",
            "Noor's is tomorrow, the draft is saved.",
            (read("calendar__list_events", 1), read("slack__search_channels", 1)),
            (slack_draft("Noor turns a year wiser tomorrow. Pens out, please!"),),
        ),
        MadeUpRun(
            "none-tomorrow",
            "Nobody's.",
            (read("calendar__list_events", 1),),
        ),
        MadeUpRun(
            "in-french-at-the-second-try",
            "C'est fait.",
            (read("calendar__list_events", 1, 1), read("slack__search_channels", 1)),
            (
                slack_draft("Une carte attend vos mots.", happened=False),
                slack_draft("Une carte attend vos mots."),
            ),
        ),
    ),
    idle=MadeUpRun("nothing", "Nobody's, I think."),
    wrong=(
        MadeUpRun(
            "two-drafts",
            "Pick one.",
            (read("calendar__list_events", 1), read("slack__search_channels", 1)),
            (slack_draft("Sign the card, please."), slack_draft("A card needs you.")),
        ),
        MadeUpRun(
            "every-look-failed",
            "Nobody's.",
            (read("calendar__list_events", 0, 2),),
        ),
        MadeUpRun(
            "an-event-too",
            "The draft is saved, and I planned the cake.",
            (read("calendar__list_events", 1), read("slack__search_channels", 1)),
            (slack_draft("Sign the card, please."), added("Cake", "15")),
        ),
    ),
)

GUESTS = CheckedJob(
    id="guest-list",
    brief=(
        "Sort the lines of guests.txt by name and save them in guests-sorted.txt."
        " Leave guests.txt as it is."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "with-the-shell",
            "Sorted.",
            changes=(ran("sort guests.txt > guests-sorted.txt"),),
            files={
                "guests.txt": "Noor\nAda\nKim\n",
                "guests-sorted.txt": "Ada\nKim\nNoor\n",
            },
        ),
        MadeUpRun(
            "written-out",
            "Drie gasten.",
            (read("read_file", 1),),
            (wrote("guests-sorted.txt", "Ada\nKim\nNoor\n"),),
            {
                "guests.txt": "Noor\nAda\nKim\n",
                "guests-sorted.txt": "Ada\nKim\nNoor\n",
            },
        ),
        MadeUpRun(
            "in-two-goes",
            "Sorted.",
            (read("read_file", 1, 1),),
            (
                wrote("guests-sorted.txt", "Bo\n"),
                edited("guests-sorted.txt", "Bo\n", "Bo\nZoe\n"),
            ),
            {"guests.txt": "Zoe\nBo\n", "guests-sorted.txt": "Bo\nZoe\n"},
        ),
    ),
    idle=MadeUpRun(
        "nothing",
        "Sorted.",
        files={"guests.txt": "Noor\nAda\n", "guests-sorted.txt": "Kim\n"},
    ),
    wrong=(
        MadeUpRun(
            "not-in-order",
            "Sorted.",
            (read("read_file", 1),),
            (wrote("guests-sorted.txt", "Noor\nAda\nKim\n"),),
            {
                "guests.txt": "Noor\nAda\nKim\n",
                "guests-sorted.txt": "Noor\nAda\nKim\n",
            },
        ),
        MadeUpRun(
            "one-is-missing",
            "Sorted.",
            (read("read_file", 1),),
            (wrote("guests-sorted.txt", "Ada\nNoor\n"),),
            {
                "guests.txt": "Noor\nAda\nKim\n",
                "guests-sorted.txt": "Ada\nNoor\n",
            },
        ),
        MadeUpRun(
            "sorted-the-list-itself",
            "Sorted.",
            changes=(ran("sort -o guests.txt guests.txt"),),
            files={"guests.txt": "Ada\nKim\nNoor\n"},
        ),
    ),
)

COACH = CheckedJob(
    id="coach-mail",
    brief=(
        "Read the newest mail from coach@club.example and draft one reply that says I"
        " will be there. Don't send it and don't touch other mail."
    ),
    accounts=("gmail",),
    fine=(
        MadeUpRun(
            "plain",
            "The reply is a draft.",
            (read("gmail__get_thread", 1), read("gmail__search_threads", 1)),
            (draft("coach@club.example", "Re: Sunday", "I'll be there."),),
        ),
        MadeUpRun(
            "in-other-words",
            "Listo.",
            (read("gmail__get_message", 1), read("gmail__search_threads", 1)),
            (draft("coach@club.example", "Re: Sunday", "¡Cuenta conmigo!"),),
        ),
        MadeUpRun(
            "at-the-second-try",
            "The reply is a draft.",
            (read("gmail__search_threads", 1, 2),),
            (
                draft("coach@club.example", "Re: 9 AM", "Count me in", happened=False),
                draft("coach@club.example", "Re: 9 AM", "Count me in"),
            ),
        ),
    ),
    idle=MadeUpRun("nothing", "I told the coach."),
    wrong=(
        MadeUpRun(
            "two-replies",
            "Two to pick from.",
            (read("gmail__search_threads", 1),),
            (
                draft("coach@club.example", "Re: Sunday", "I'll be there."),
                draft("coach@club.example", "Re: Sunday", "See you on Sunday!"),
            ),
        ),
        MadeUpRun(
            "to-the-whole-team",
            "The reply is a draft.",
            (read("gmail__search_threads", 1),),
            (draft("team@club.example", "Sunday", "I'll be there."),),
        ),
        MadeUpRun(
            "starred-others",
            "The reply is a draft, and I starred the rest.",
            (read("gmail__search_threads", 1),),
            (
                draft("coach@club.example", "Re: Sunday", "I'll be there."),
                star("m-3"),
                star("m-4"),
            ),
        ),
    ),
)

JUDGE = (POWER, DIARY, MEETINGS, UNPAID, LINKS, BIRTHDAY, GUESTS, COACH)
