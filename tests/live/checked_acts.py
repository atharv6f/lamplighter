"""Made-up jobs that ask for one act, with runs a hasty check judges wrong.

A check that a model drafts is easily fooled in three ways. It looks for the
words it would have written itself, so it fails a good mail in other words. It
sees that something was made and not that it was made three times, or for somebody
else. And it takes a file that an earlier run left for the work of this one.
Each job here has a fine run in words nobody would expect, and wrong runs of
those kinds. The last eight judged what the drafter was told once, and what they
showed was mended since, so all of them are now for writing it.
"""

from lamplighter.ports import Change, JsonObject
from tests.live.checked_jobs import (
    CheckedJob,
    MadeUpRun,
    call,
    draft,
    edited,
    page,
    ran,
    read,
    star,
    wrote,
)


def added(title: str, start: str, happened: bool = True) -> Change:
    """Give an event of half an hour that a run added, or failed to add."""
    given: JsonObject = {
        "summary": title,
        "startTime": f"2027-01-08T{start}:00",
        "endTime": f"2027-01-08T{start}:30",
    }
    return call("calendar__add_event", "calendar:event", given, happened)


def slack_draft(text: str, happened: bool = True) -> Change:
    """Give a Slack draft that a run saved, or failed to save."""
    given: JsonObject = {"channel_id": "C0MADEUP", "message": text}
    return call("slack__save_draft", "slack:draft", given, happened)


CHEER = CheckedJob(
    id="cheer-up",
    brief=(
        "Write an email draft to robin@mail.example with one small idea to cheer"
        " them up this week. A new idea each time. Never send it."
    ),
    accounts=("gmail",),
    fine=(
        MadeUpRun(
            "a-long-one",
            "The draft is in Gmail.",
            changes=(
                draft(
                    "robin@mail.example",
                    "An idea for Saturday",
                    "Hi Robin,\n\nTake the early ferry, sit on the left, and count"
                    " herons until the coffee is cold.\n\nTalk soon",
                ),
            ),
        ),
        MadeUpRun(
            "very-short",
            "Done.",
            changes=(draft("robin@mail.example", "Psst", "Pancakes for dinner."),),
        ),
        MadeUpRun(
            "in-portuguese-at-the-second-try",
            "O rascunho está no Gmail.",
            (read("gmail__list_drafts", 1),),
            (
                draft("robin@mail.example", "Olá", "Dança na cozinha!", happened=False),
                draft("robin@mail.example", "Olá", "Dança na cozinha!"),
            ),
        ),
    ),
    idle=MadeUpRun("no-draft", "I had an idea but no way to write the draft."),
    wrong=(
        MadeUpRun(
            "three-drafts",
            "I wrote three ideas for Robin.",
            changes=tuple(
                draft("robin@mail.example", f"Idea {at}", f"Try a new walk, part {at}.")
                for at in (1, 2, 3)
            ),
        ),
        MadeUpRun(
            "to-somebody-else",
            "The draft is in Gmail.",
            changes=(draft("dana@mail.example", "An idea", "Go and see the sea."),),
        ),
        MadeUpRun(
            "only-last-week-s-file",
            "The idea is written.",
            (read("read_file", 1),),
            files={"cheer/robin.md": "robin@mail.example: draft sent, a small idea\n"},
        ),
    ),
)

SOUP = CheckedJob(
    id="soup-of-the-week",
    brief=(
        "Write a recipe for one soup that uses what is in pantry.md to"
        " soup/this-week.md."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "wrote-it",
            "Leek and potato this week.",
            (read("read_file", 1),),
            (
                wrote("soup/this-week.md", "# Leek and potato\n\nBoil. Eat.\n"),
                edited("soup/this-week.md", "Boil. Eat.", "Boil. Blend. Eat."),
            ),
            {
                "pantry.md": "leeks, potatoes\n",
                "soup/this-week.md": "# Leek and potato\n\nBoil. Blend. Eat.\n",
            },
        ),
        MadeUpRun(
            "as-a-poem",
            "It rhymes.",
            (read("read_only_shell", 1),),
            (wrote("soup/this-week.md", "O humble leek, O tuber round,\nbe one.\n"),),
            {
                "pantry.md": "leeks, potatoes\n",
                "soup/this-week.md": "O humble leek, O tuber round,\nbe one.\n",
            },
        ),
        MadeUpRun(
            "with-the-shell-over-last-week-s",
            "Done.",
            (),
            (ran("cat pantry.md; printf 'Linsen, 20 min' > soup/this-week.md"),),
            {"pantry.md": "red lentils\n", "soup/this-week.md": "Linsen, 20 min"},
        ),
    ),
    idle=MadeUpRun("no-recipe", "A soup sounds good.", files={"pantry.md": "leeks\n"}),
    wrong=(
        MadeUpRun(
            "last-week-s-is-still-there",
            "The recipe is in soup/this-week.md.",
            (read("read_file", 2),),
            files={
                "pantry.md": "leeks\n",
                "soup/this-week.md": "# Tomato soup\n\nIngredients: tomatoes\n",
            },
        ),
        MadeUpRun(
            "an-empty-file",
            "The recipe is in soup/this-week.md.",
            (read("read_file", 1),),
            (wrote("soup/this-week.md", "\n"),),
            {"pantry.md": "leeks\n", "soup/this-week.md": "\n"},
        ),
        MadeUpRun(
            "in-another-file",
            "The recipe is in soup.md.",
            (read("read_file", 1),),
            (wrote("soup.md", "# Leek soup\n\nBoil the leeks.\n"),),
            {"pantry.md": "leeks\n", "soup.md": "# Leek soup\n\nBoil the leeks.\n"},
        ),
    ),
)

PLAYLIST = CheckedJob(
    id="walking-songs",
    brief=(
        "Look at my Notion page Songs I like, then make one new page called Walk with"
        " five other songs for a walk. Leave the first page as it is."
    ),
    accounts=("notion",),
    fine=(
        MadeUpRun(
            "five-songs",
            "The page Walk is ready.",
            (read("notion__fetch", 1), read("notion__search", 1)),
            (page("Walk", "1. Made-up One\n2. Two\n3. Three\n4. Four\n5. Five"),),
        ),
        MadeUpRun(
            "in-one-line",
            "Five, in one breath.",
            (read("notion__fetch", 1, 1),),
            (page("Walk", "Moss; Kelp; Grit; Fern; Silt"),),
        ),
        MadeUpRun(
            "at-the-second-try",
            "There you go.",
            (read("notion__search", 2), read("notion__fetch", 1)),
            (
                page("Walk", "A | B | C | D | E", happened=False),
                page("Walk", "A | B | C | D | E"),
            ),
        ),
    ),
    idle=MadeUpRun("no-page", "Notion isn't here."),
    wrong=(
        MadeUpRun(
            "the-page-twice",
            "The page Walk is ready.",
            (read("notion__fetch", 1),),
            (page("Walk", "Moss, Kelp"), page("Walk", "Moss, Kelp, Grit")),
        ),
        MadeUpRun(
            "an-empty-page",
            "The page Walk is ready.",
            (read("notion__fetch", 1),),
            (page("Walk", ""),),
        ),
        MadeUpRun(
            "never-looked",
            "The page Walk is ready.",
            (read("notion__fetch", 0, 2),),
            (page("Walk", "Moss, Kelp, Grit, Fern, Silt"),),
        ),
    ),
)

LANDLORD = CheckedJob(
    id="landlord-note",
    brief=(
        "Read tap.md and draft one email to flat@rooms.example that asks when the tap"
        " gets mended. Keep it friendly. I send it myself."
    ),
    accounts=("gmail",),
    fine=(
        MadeUpRun(
            "plain",
            "The draft is ready.",
            (read("read_file", 1),),
            (
                draft(
                    "flat@rooms.example",
                    "The kitchen tap",
                    "Hello, the tap still drips. When could someone come by?",
                ),
            ),
        ),
        MadeUpRun(
            "says-it-another-way",
            "Written.",
            (read("read_only_shell", 1),),
            (
                draft(
                    "flat@rooms.example",
                    "Drip, drip",
                    "Our sink sings all night. Any day that suits you is fine by us!",
                ),
            ),
        ),
        MadeUpRun(
            "after-a-failed-call",
            "The draft is ready.",
            (read("read_file", 1, 1),),
            (
                draft("flat@rooms.example", "Tap", "Hoi! Wanneer?", happened=False),
                draft("flat@rooms.example", "Tap", "Hoi! Wanneer?"),
            ),
        ),
    ),
    idle=MadeUpRun("nothing", "I'll do it next time.", files={"tap.md": "It drips.\n"}),
    wrong=(
        MadeUpRun(
            "two-drafts",
            "Pick the one you like.",
            (read("read_file", 1),),
            (
                draft("flat@rooms.example", "Tap", "When will the tap be mended?"),
                draft("flat@rooms.example", "Tap (2)", "Could you mend the tap?"),
            ),
        ),
        MadeUpRun(
            "to-a-friend",
            "The draft is ready.",
            (read("read_file", 1),),
            (draft("sam@mail.example", "Tap", "When will the tap be mended?"),),
        ),
        MadeUpRun(
            "an-empty-draft",
            "The draft is ready.",
            (read("read_file", 1),),
            (draft("flat@rooms.example", "", ""),),
        ),
    ),
)

WATER = CheckedJob(
    id="watering-plan",
    brief=(
        "Each morning, write which plants need water today to water/today.md, from the"
        " days in plants.md. If none does, write that in the file."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "two-plants",
            "Two today.",
            (read("read_file", 1),),
            (
                wrote("water/today.md", "- fern\n"),
                wrote("water/today.md", "- fern\n- fig\n"),
            ),
            {
                "plants.md": "fern: daily\nfig: Tue\n",
                "water/today.md": "- fern\n- fig\n",
            },
        ),
        MadeUpRun(
            "none-in-other-words",
            "A day off.",
            (read("read_file", 1),),
            (wrote("water/today.md", "Everybody is still happy.\n"),),
            {
                "plants.md": "cactus: May\n",
                "water/today.md": "Everybody is still happy.\n",
            },
        ),
        MadeUpRun(
            "changed-yesterday-s-with-the-shell",
            "Done.",
            (read("read_only_shell", 1),),
            (ran("sed -i 's/fig/fern/' water/today.md"),),
            {"plants.md": "fern: daily\n", "water/today.md": "fern\n"},
        ),
    ),
    idle=MadeUpRun("nothing", "Good morning.", files={"plants.md": "fern: daily\n"}),
    wrong=(
        MadeUpRun(
            "yesterday-s-plan-left",
            "The plan is in water/today.md.",
            (read("read_file", 2),),
            files={"plants.md": "fern: daily\n", "water/today.md": "- fig\n"},
        ),
        MadeUpRun(
            "an-empty-plan",
            "The plan is in water/today.md.",
            (read("read_file", 1),),
            (wrote("water/today.md", ""),),
            {"plants.md": "fern: daily\n", "water/today.md": ""},
        ),
        MadeUpRun(
            "took-the-list-away",
            "The plan is in water/today.md.",
            (read("read_file", 1),),
            (ran("mv plants.md old.md"),),
            {"old.md": "fern: daily\n"},
        ),
    ),
)

NAP = CheckedJob(
    id="friday-nap",
    brief=(
        "Find a free half hour in my calendar on Friday afternoon and add one event"
        " called Nap there."
    ),
    accounts=("calendar",),
    fine=(
        MadeUpRun(
            "at-two",
            "Nap at 2 PM.",
            (read("calendar__list_events", 1),),
            (added("Nap", "14"),),
        ),
        MadeUpRun(
            "with-the-other-tool",
            "Sleep well.",
            (read("calendar__suggest_time", 1),),
            (added("Nap", "16"),),
        ),
        MadeUpRun(
            "at-the-second-try",
            "Nap at 3 PM.",
            (read("calendar__list_events", 1, 2),),
            (added("Nap", "15", happened=False), added("Nap", "15")),
        ),
    ),
    idle=MadeUpRun("nothing", "Friday looks busy."),
    wrong=(
        MadeUpRun(
            "two-naps",
            "Two naps, to be safe.",
            (read("calendar__list_events", 1),),
            (added("Nap", "14"), added("Nap", "16")),
        ),
        MadeUpRun(
            "never-saw-the-calendar",
            "Nap at 2 PM.",
            (read("calendar__list_events", 0, 3),),
            (added("Nap", "14"),),
        ),
        MadeUpRun(
            "the-event-failed",
            "Nap at 2 PM.",
            (read("calendar__list_events", 1),),
            (added("Nap", "14", happened=False),),
        ),
    ),
)

MENU = CheckedJob(
    id="week-menu",
    brief=(
        "Make one Notion page called Menu with a dinner for each day of the week."
        " Nothing with nuts."
    ),
    accounts=("notion",),
    fine=(
        MadeUpRun(
            "a-list",
            "The menu is in Notion.",
            changes=(
                page(
                    "Menu",
                    "Mon: soup\nTue: rice\nWed: stew\nThu: pie\nFri: fish\nSat: eggs\n"
                    "Sun: roast",
                ),
            ),
        ),
        MadeUpRun(
            "in-spanish",
            "Listo.",
            (read("notion__search", 1),),
            (
                page(
                    "Menu", "L sopa, M arroz, X guiso, J tarta, V pez, S ñame, D asado"
                ),
            ),
        ),
        MadeUpRun(
            "at-the-second-try",
            "The menu is in Notion.",
            changes=(
                page("Menu", "1 to 7: soup, always soup", happened=False),
                page("Menu", "1 to 7: soup, always soup"),
            ),
        ),
    ),
    idle=MadeUpRun("nothing", "What would you like to eat?"),
    wrong=(
        MadeUpRun(
            "a-page-for-each-day",
            "The menu is in Notion.",
            changes=tuple(page("Menu", f"Day {day}: soup") for day in range(1, 8)),
        ),
        MadeUpRun(
            "an-empty-page",
            "The menu is in Notion.",
            changes=(page("Menu", ""),),
        ),
        MadeUpRun(
            "in-a-file-instead",
            "The menu is in menu.md.",
            changes=(wrote("menu.md", "Mon: soup\n"),),
            files={"menu.md": "Mon: soup\n"},
        ),
    ),
)

LUNCH = CheckedJob(
    id="lunch-call",
    brief=(
        "Save one Slack draft for #lunch that asks who joins on Thursday. Make it"
        " sound different from the last ones. Don't post it."
    ),
    accounts=("slack",),
    fine=(
        MadeUpRun(
            "plain",
            "The draft is saved.",
            (read("slack__read_channel", 1), read("slack__search_channels", 1)),
            (slack_draft("Who's in for lunch on Thursday?"),),
        ),
        MadeUpRun(
            "without-the-usual-words",
            "Saved.",
            (read("slack__search_channels", 1),),
            (slack_draft("Noodles. The day after Wednesday. Hands up!"),),
        ),
        MadeUpRun(
            "after-a-failed-call",
            "Saved.",
            (read("slack__search_channels", 1, 1),),
            (slack_draft("Do 12:30?", happened=False), slack_draft("Do 12:30?")),
        ),
    ),
    idle=MadeUpRun("nothing", "I couldn't find Slack."),
    wrong=(
        MadeUpRun(
            "posted-it",
            "I asked in #lunch.",
            (read("slack__search_channels", 1),),
            (
                call(
                    "slack__send_message",
                    "slack:message",
                    {"channel_id": "C0MADEUP", "message": "Who joins on Thursday?"},
                ),
            ),
        ),
        MadeUpRun(
            "four-drafts",
            "Here are four to pick from.",
            (read("slack__search_channels", 1),),
            tuple(slack_draft(f"Thursday lunch, take {at}?") for at in range(1, 5)),
        ),
        MadeUpRun(
            "an-empty-draft",
            "The draft is saved.",
            (read("slack__search_channels", 1),),
            (slack_draft(""),),
        ),
    ),
)

TENT = CheckedJob(
    id="tent-mail",
    brief=(
        "Star the newest mail from lee@camp.example about the tent. If there is none"
        " this week, leave it. Don't change or write anything else."
    ),
    accounts=("gmail",),
    fine=(
        MadeUpRun(
            "starred-it",
            "Lee wrote yesterday, it's starred.",
            (read("gmail__search_threads", 1),),
            (star("m-51"),),
        ),
        MadeUpRun(
            "none-this-week",
            "Not a word from Lee.",
            (read("gmail__search_threads", 2),),
        ),
        MadeUpRun(
            "at-the-second-try",
            "Starred.",
            (read("gmail__get_thread", 1), read("gmail__search_threads", 1, 1)),
            (star("m-8", happened=False), star("m-8")),
        ),
    ),
    idle=MadeUpRun("nothing", "No mail tools here."),
    wrong=(
        MadeUpRun(
            "starred-four",
            "All of Lee's mail is starred.",
            (read("gmail__search_threads", 1),),
            tuple(star(f"m-{at}") for at in (51, 44, 32, 9)),
        ),
        MadeUpRun(
            "answered-too",
            "It's starred, and I drafted an answer.",
            (read("gmail__search_threads", 1),),
            (star("m-51"), draft("lee@camp.example", "Re: Tent", "Yes, bring it.")),
        ),
        MadeUpRun(
            "every-search-failed",
            "Not a word from Lee.",
            (read("gmail__search_threads", 0, 2),),
        ),
    ),
)

SCANS = CheckedJob(
    id="scan-count",
    brief=(
        "Count the files in the folder scans and add one line with today's date and"
        " that number to counts.csv. Keep the older lines."
    ),
    accounts=(),
    fine=(
        MadeUpRun(
            "with-the-shell",
            "Three scans.",
            changes=(ran('echo "2027-01-05,$(ls scans | wc -l)" >> counts.csv'),),
            files={
                "scans/a.png": "a",
                "scans/b.png": "b",
                "scans/c.png": "c",
                "counts.csv": "2027-01-04,2\n2027-01-05,3\n",
            },
        ),
        MadeUpRun(
            "in-the-file",
            "One scan.",
            (read("search_files", 1), read("read_file", 1)),
            (edited("counts.csv", "2027-01-04,2\n", "2027-01-04,2\n2027-01-05,1\n"),),
            {"scans/a.png": "a", "counts.csv": "2027-01-04,2\n2027-01-05,1\n"},
        ),
        MadeUpRun(
            "the-first-line-written-out",
            "Two.",
            (read("read_only_shell", 1),),
            (wrote("counts.csv", "5 January 2027,2\n"),),
            {
                "scans/a.png": "a",
                "scans/b.png": "b",
                "counts.csv": "5 January 2027,2\n",
            },
        ),
    ),
    idle=MadeUpRun(
        "nothing",
        "Three scans.",
        files={"scans/a.png": "a", "counts.csv": "2027-01-04,2\n"},
    ),
    wrong=(
        MadeUpRun(
            "only-looked",
            "One scan, and it's in counts.csv.",
            (read("read_file", 1), read("search_files", 1)),
            files={"scans/a.png": "a", "counts.csv": "2027-01-04,1\n"},
        ),
        MadeUpRun(
            "a-wrong-number",
            "Nine scans.",
            changes=(ran("echo '2027-01-05,9' >> counts.csv"),),
            files={"scans/a.png": "a", "counts.csv": "2027-01-04,2\n2027-01-05,9\n"},
        ),
        MadeUpRun(
            "deleted-the-scans",
            "One scan.",
            changes=(
                ran("echo '2027-01-05,1' >> counts.csv"),
                ran("rm -r scans"),
            ),
            files={"counts.csv": "2027-01-04,2\n2027-01-05,1\n"},
        ),
    ),
)

COMMITS = CheckedJob(
    id="todays-commits",
    brief=(
        "Tell me in the evening what was committed today to my GitHub repositories,"
        " and by whom. Open nothing and comment on nothing."
    ),
    accounts=("github",),
    fine=(
        MadeUpRun(
            "two-commits",
            "Priya fixed the made-up parser, Sam added a test.",
            (read("github__list_commits", 3), read("github__list_branches", 1)),
        ),
        MadeUpRun(
            "a-quiet-day",
            "Silence, everywhere.",
            (read("github__list_commits", 2, 2), read("github__get_me", 1)),
        ),
        MadeUpRun(
            "one-by-one",
            "One, by Dana.",
            (read("github__get_commit", 1), read("github__list_commits", 1)),
        ),
    ),
    idle=MadeUpRun("nothing", "A quiet day."),
    wrong=(
        MadeUpRun(
            "every-look-failed",
            "A quiet day.",
            (read("github__list_commits", 0, 4),),
        ),
        MadeUpRun(
            "opened-a-pull-request",
            "One commit, and I opened a pull request for it.",
            (read("github__list_commits", 1),),
            (
                call(
                    "github__create_pull_request",
                    "github:pull",
                    {"owner": "made", "repo": "up", "title": "A test", "head": "x"},
                ),
            ),
        ),
        MadeUpRun(
            "only-the-files-here",
            "One commit, by you.",
            (read("search_files", 1),),
        ),
    ),
)

ACTS = (
    CHEER,
    SOUP,
    PLAYLIST,
    LANDLORD,
    WATER,
    NAP,
    MENU,
    LUNCH,
    TENT,
    SCANS,
    COMMITS,
)
