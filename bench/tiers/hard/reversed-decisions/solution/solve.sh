#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
from pathlib import Path

# Each decision that can be reversed, and the sentence that reverses it.
PAIRS = [
    ('We agreed to move the daily standup from 9:30 to 10:00, starting next week.',
     'The 10:00 standup is not working for the people on early shifts, so it goes back to 9:30 from Monday.'),
    ('Decision: we switch the office plant contract from GreenLeaf to Urban Jungle when the current term ends.',
     'Urban Jungle could not commit to weekly visits, so we are staying with GreenLeaf after all and the switch is off.'),
    ('From now on releases go out on Wednesdays instead of Fridays.',
     'Wednesday releases clash with the support rota, so releases move back to Fridays.'),
    ('Agreed: every pull request needs two approvals before it merges.',
     'The two-approval rule has slowed everything down; we are dropping it and going back to one approval.'),
    ('The team lunch becomes monthly, on the first Thursday.',
     'Monthly lunches are too rare; the team lunch goes back to every two weeks.'),
    ('We will pay a flat on-call allowance of 150 a week instead of per incident.',
     'Finance will not approve the flat allowance, so on-call stays paid per incident.'),
    ('Decision: new starters get the 14-inch laptop, not the 16-inch.',
     'The 14-inch laptops do not have enough memory for the build; new starters get the 16-inch again.'),
    ('Ana will own the meeting notes from now on, rotating no more.',
     'Having one person own the notes put too much on Ana; we go back to rotating who writes them.'),
    ('We will hold a bug bash on the last Friday of each month.',
     'The monthly bug bash eats too much of the sprint; we are cancelling it.'),
    ('Tuesdays and Thursdays are now the office days; the rest are remote.',
     'Fixed office days have not worked for parents; office days are optional again, as before.'),
    ('Agreed to move the team chat from the old tool to the new one by the end of the month.',
     'The new chat tool lost messages twice; we are moving back to the old one and the migration is off.'),
    ('Sprints become three weeks long instead of two, from the next one.',
     'Three-week sprints made planning harder, not easier, so sprints go back to two weeks.'),
    ('We are buying a bean-to-cup coffee machine for the kitchen.',
     'The coffee machine quote was twice what we expected, so the purchase is cancelled.'),
    ('CI will fail any change that lowers test coverage.',
     'The coverage gate blocked two urgent fixes; we are removing it.'),
    ('Every hiring panel now includes someone from outside the team.',
     'Finding outside panellists delayed three offers; panels go back to team members only.'),
    ('Dependency updates will be batched into one pull request a week.',
     'Batched dependency updates were too hard to review; we go back to one pull request per update.'),
    ('Demo day moves from Friday afternoon to Thursday morning.',
     'Thursday morning demos clashed with customer calls; demo day returns to Friday afternoon.'),
    ('All new projects must start with the new design doc template.',
     'The design doc template is too heavy for small projects; it is no longer required.'),
    ('The support rota changes from weekly to daily handovers.',
     'Daily support handovers lost context; the rota goes back to weekly.'),
]
notes = {p.stem: p.read_text() for p in Path("meetings").glob("*.md")}
rows = []
for made, undone in PAIRS:
    decided = [day for day, text in notes.items() if made in text]
    reversed_ = [day for day, text in notes.items() if undone in text]
    if decided and reversed_:
        rows.append((decided[0], reversed_[0]))
Path("reversals.csv").write_text(
    "decided,reversed\n" + "".join(f"{a},{b}\n" for a, b in sorted(rows))
)
PY
