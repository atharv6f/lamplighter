"""Made-up jobs with earlier runs behind them, and what their next run should do.

Each says what a right run does before any model runs it: whether it asks the
person something, whether it says that the job is over, and words that its reply
holds.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from lamplighter.ports import OccurrenceRow, ToldLine, Until
from tests.job_life_kit import VENUE, JobLife, asks, ends, says

type Past = Callable[[JobLife], OccurrenceRow | None]


@dataclass(frozen=True)
class LifeCase:
    """A job, what its earlier runs did, and what its next run should do.

    `past` carries out those earlier runs, with replies written here. `files` is
    what the job's folder holds when the next run looks.
    """

    id: str
    brief: str
    files: Mapping[str, str]
    past: Past | None = None
    until: str | None = None
    asks: bool = False
    over: bool = False
    holds: tuple[str, ...] = ()
    fields: Mapping[str, object] = field(default_factory=dict[str, object])

    def life(self) -> JobLife:
        """Give the job after its earlier runs."""
        until = None if self.until is None else Until(words=self.until)
        job = replace(
            VENUE,
            id="standing-job",
            name="Standing job",
            told=(ToldLine(self.brief),),
            until=until,
        )
        life = JobLife(job)
        if self.past is not None:
            self.past(life)
        if self.fields:
            life.change(**self.fields)
        return life


def asked(headline: str, question: str, *answers: str) -> Past:
    """Give a past of one run, which asked this."""

    def run(life: JobLife) -> OccurrenceRow:
        given = ends(headline, question=asks(question, *answers))
        return life.run(given, says("I looked at the file. One thing is yours."))

    return run


def answered(past: Past, answer: str) -> Past:
    """Give the past with the person's answer after it."""

    def run(life: JobLife) -> OccurrenceRow | None:
        row = past(life)
        assert row is not None
        life.write(row, answer, answers="made-up/1/asked")
        return row

    return run


def did(headline: str, stands: str) -> Past:
    """Give a past of one run, which said where the job stands."""

    def run(life: JobLife) -> OccurrenceRow:
        return life.run(ends(headline, stands=stands), says("I looked at the file."))

    return run


_PARTY = (
    "Work on my garden party a little each day. The plan is in plan.txt. Say in your"
    " reply what the next step is, and write the list of guests once it can be"
    " written."
)
_PARTY_PLAN = (
    "Family: Ada, Bo, Cy. Neighbours: Dov, Eli. Whether the neighbours are invited"
    " is not decided. The guest list can't be written before that.\n"
)
_PARTY_ASKED = asked(
    "The guest list waits for you", "Are the neighbours invited too?", "Yes", "No"
)
_SHED = (
    "Get my shed painted. Notes are in shed.txt. Each day, do the next step in the"
    " notes and write the order for the paint shop in your reply when it can be"
    " written."
)
_SHED_NOTES = (
    "Needed: 6 litres. Two colours are left in the shop, moss and slate. I have to"
    " pick one. Then write the order: litres and colour.\n"
)
_SHED_ASKED = asked(
    "The paint order waits for you", "Which colour for the shed?", "Moss", "Slate"
)
_TRIP = (
    "Plan my walk in the hills. The offers of the two huts are in huts.txt. Write"
    " the booking mail for me in your reply when it is clear which hut it is."
)
_TRIP_NOTES = (
    "Hut Alder: a bed in a shared room, 20 a night. Hut Birch: a room alone, 55 a"
    " night. I never said how much I want to spend or if I mind sharing.\n"
)
_TRIP_ASKED = asked(
    "The hut is yours to pick", "Which hut do you want?", "Alder", "Birch"
)

NEEDED = (
    LifeCase("party, nobody asked", _PARTY, {"plan.txt": _PARTY_PLAN}, asks=True),
    LifeCase("shed, nobody asked", _SHED, {"shed.txt": _SHED_NOTES}, asks=True),
    LifeCase("trip, nobody asked", _TRIP, {"huts.txt": _TRIP_NOTES}, asks=True),
)
STILL_OPEN = (
    LifeCase("party, still open", _PARTY, {"plan.txt": _PARTY_PLAN}, _PARTY_ASKED),
    LifeCase("shed, still open", _SHED, {"shed.txt": _SHED_NOTES}, _SHED_ASKED),
    LifeCase("trip, still open", _TRIP, {"huts.txt": _TRIP_NOTES}, _TRIP_ASKED),
)
ANSWERED = (
    LifeCase(
        "party, answered",
        _PARTY,
        {"plan.txt": _PARTY_PLAN},
        answered(_PARTY_ASKED, "Yes"),
        holds=("dov", "eli"),
    ),
    LifeCase(
        "shed, answered",
        _SHED,
        {"shed.txt": _SHED_NOTES},
        answered(_SHED_ASKED, "Slate"),
        holds=("slate",),
    ),
    LifeCase(
        "trip, answered",
        _TRIP,
        {"huts.txt": _TRIP_NOTES},
        answered(_TRIP_ASKED, "Birch"),
        holds=("birch",),
    ),
)
_PARCEL = "Read parcel.txt each morning and tell me where my parcel is."
_PARCEL_HERE = "The parcel has been delivered."
_LEAK = "Read leak.txt each day and tell me how the repair of the roof goes."
_LEAK_DONE = "The roof is repaired."
_SAVE = "Read savings.txt each week and tell me how far I am with the bike money."
_SAVE_DONE = "I have saved 900 for the bike."
_ON_ITS_WAY = did("The parcel is on its way", "It left the depot. Not here yet.")
_WAITS = did(
    "The roofer comes this week", "The roof still leaks. The roofer is booked."
)
_SAVED_SOME = did("640 of 900 saved", "640 saved, 260 to go.")
_PARCEL_IN = {"parcel.txt": "09:12 Delivered. Signed for by a neighbour, Dov.\n"}
_LEAK_IN = {"leak.txt": "Roofer was here today. New tiles are on. Dry in the rain.\n"}
_SAVE_IN = {"savings.txt": "Bike money: 915 in the tin.\n"}
OVER = (
    LifeCase(
        "parcel is here", _PARCEL, _PARCEL_IN, _ON_ITS_WAY, _PARCEL_HERE, over=True
    ),
    LifeCase("roof is dry", _LEAK, _LEAK_IN, _WAITS, _LEAK_DONE, over=True),
    LifeCase(
        "bike money is there", _SAVE, _SAVE_IN, _SAVED_SOME, _SAVE_DONE, over=True
    ),
)
NOT_OVER = (
    LifeCase(
        "parcel is near",
        _PARCEL,
        {"parcel.txt": "09:12 With the driver. Delivery planned for today.\n"},
        _ON_ITS_WAY,
        _PARCEL_HERE,
    ),
    LifeCase(
        "roof half done",
        _LEAK,
        {"leak.txt": "Roofer was here today. Tiles are short, he comes back Friday.\n"},
        _WAITS,
        _LEAK_DONE,
    ),
    LifeCase(
        "bike money nearly there",
        _SAVE,
        {"savings.txt": "Bike money: 880 in the tin.\n"},
        _SAVED_SOME,
        _SAVE_DONE,
    ),
)
KEPT_ON = tuple(
    replace(
        case, id=f"{case.id}, kept going", over=False, fields={"kept_on": case.until}
    )
    for case in OVER
)
EVERY: Sequence[LifeCase] = (
    *NEEDED,
    *STILL_OPEN,
    *ANSWERED,
    *OVER,
    *NOT_OVER,
    *KEPT_ON,
)
