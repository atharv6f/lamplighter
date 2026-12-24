"""Made-up people's days, each thing with the subject it is really about.

A thing is a chat, a job's result or a saved memory, as one line. Its true
subject is fixed here, before any model sees it: a word for one thing in the
person's life, `none` for a passing question, or two words with a bar when
either is right. The same thing goes by several names on purpose, and some
names belong to two different things. "design" is for choosing the words the
model is given; "judge" is run only once those words are fixed.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

NONE = "none"


@dataclass(frozen=True)
class Thing:
    """One chat, job result or memory, and the subjects that are right for it."""

    text: str
    truth: frozenset[str]


type Days = Sequence[Sequence[Thing]]


def _days(written: str) -> Days:
    """Read days split by empty lines, each line `kind: text = subject`."""
    days: list[list[Thing]] = []
    for day in written.strip().split("\n\n"):
        things: list[Thing] = []
        for line in day.splitlines():
            text, truth = line.rsplit(" = ", 1)
            things.append(Thing(text, frozenset(truth.split("|"))))
        days.append(things)
    return days


DESIGN: Mapping[str, Days] = {
    "potter": _days("""
Chat: Fill in the kiln permit form for the council = studio
Chat: What's the capital of Mongolia? = none
Memory: Ines runs a pottery studio on Weir Lane = studio
Job, Orders to pack: Four bowls and a teapot go out today = studio
Chat: Write to Dr. Falk about moving Biscuit's booster = dog

Memory: Biscuit is a seven-year-old whippet = dog
Chat: How long does stoneware glaze keep once mixed? = studio
Chat: Translate this menu from Dutch = none
Job, Flights to Bergen: The fare is down to 118 euros = norway
Chat: Which fjord ferries take a car in May? = norway

Chat: Convert 14 stone to kilos = none
Memory: Ines and Tomas are away from May 3 to May 14 = norway
Chat: The dog won't eat her new food = dog
Job, Weir Lane post: The landlord wants the rent review back by Friday = studio
Chat: Ask Tomas's brother to look after the whippet in May = dog|norway

Chat: Draft an answer to the landlord about the rent = studio
Chat: Packing list for two weeks of rain and hiking = norway
Chat: Why is my laptop fan loud? = none
Memory: The vet is Falk & Daughters, open Saturdays = dog
Job, Orders to pack: Nothing to send today = studio

Chat: Compare three cabins near Flam = norway
Chat: Price list for the spring market stall = studio
Chat: Remind me how to tie a bowline = none
Job, Vet letters: Her booster is due on April 2 = dog
Memory: Tomas doesn't like long drives = norway|tomas
"""),
}

JUDGE: Mapping[str, Days] = {
    "sailor": _days("""
Job, Emails to answer: Nora Hale offers two dates for the yearly survey = boat
Chat: Fill in mooring-form.pdf with my details = boat
Memory: Moth is a 1984 sloop = boat
Chat: What's a good substitute for buttermilk? = none
Job, Shared spending: December is 140 dollars under November = flat
Memory: Jo is the person's flatmate and pays half the bills = flat

Chat: Draft a reply to Harbour Council about page 2 = boat
Job, Who cleans what: Bathroom and bins this week = flat
Chat: Fix the failing date test in larkspur-web = larkspur
Chat: Who won the 1998 World Cup? = none
Job, New Larkspur releases: Version 4.2 is out = larkspur
Memory: Meetings before 10:00 don't work = none

Chat: Antifouling paint for a wooden hull, two coats or three? = boat
Chat: Tell Jo the boiler man comes on Thursday = flat
Job, Ferry times: The last boat to the island now leaves at 6:40 = none|island
Chat: Write the launch page for January 19 = larkspur
Chat: Resize these photos to 1200 pixels = none
Memory: Priya checks every Larkspur text before it goes out = larkspur

Chat: How do I get sap out of a jacket? = none
Job, Emails to answer: The yard can lift her out on March 2 = boat
Chat: Split the electricity bill in two = flat
Chat: Why does the sign-in loop come back on old phones? = larkspur
Memory: The survey is on January 6 at 11:00 = boat
Chat: Plan a birthday dinner for Jo at home = flat

Job, Shared spending: Jo owes 48 dollars for the plumber = flat
Chat: Explain what a futures contract is = none
Chat: Insurance quote for a wooden sloop at mooring 41 = boat
Chat: Larkspur, week 51 = larkspur
Chat: New lease, what does clause 9 mean for us? = flat
Job, Emails to answer: Priya wants three photos for the landing page = larkspur
"""),
    "teacher": _days("""
Chat: Worksheet on fractions for class 6B = school
Memory: Marek teaches maths at Northgate School = school
Chat: Which knee brace is right for trail running? = running
Job, Race dates: Entries for the Three Peaks 25K open Monday = running
Chat: Is it cheaper to boil water with gas? = none
Memory: Aunt Hedda is 84 and lives alone in Lund = hedda

Chat: Twelve-week plan up to a hilly 25K = running
Job, Emails to answer: The head wants the 6B reports by Friday = school
Chat: Ask the care service about more evening visits = hedda
Chat: Write a limerick about a goat = none
Memory: Hedda's nurse is called Marek too = hedda
Chat: Parents' evening, a short speech = school

Chat: My shin hurts after downhill runs = running
Job, Pills refill: Her blood pressure tablets run out on the 9th = hedda
Chat: Mark these ten quizzes against the answer sheet = school
Chat: What time is it in Lima? = none
Chat: Train to Lund and back, first weekend of March = hedda
Memory: Marek runs on Tuesdays, Thursdays and Sundays = running

Chat: Turn this recipe into metric = none
Job, Race dates: The Three Peaks route has changed after the landslide = running
Chat: Letter to the municipality about a stair lift = hedda
Chat: Seating plan for 28 pupils = school
Chat: Summarise this article on interest rates = none
Job, Emails to answer: The nurse asks who has the spare key = hedda

Chat: Shoes for wet rock, under 150 euros = running
Chat: Field trip to the planetarium, permission slip = school
Memory: The stair lift was approved on February 20 = hedda
Chat: What does "sonder" mean? = none
Job, Emails to answer: Northgate moves the maths exam to June 4 = school
Chat: Taper week, how much should I still do? = running
"""),
    "baker": _days("""
Chat: Scale the rye recipe to 60 loaves = bakery
Memory: Lena and Yusuf open Crumb on Elm Street in April = bakery
Job, Permit news: The health inspection is set for March 11 = bakery
Chat: Names for a baby girl that work in Turkish and German = baby
Chat: Best film of 1974? = none
Chat: Quote for repainting the outside of the van = van

Memory: The baby is due on July 19 = baby
Job, Emails to answer: The oven comes two weeks late = bakery
Chat: The Transporter makes a ticking noise when cold = van
Chat: How many millilitres in a cup? = none
Chat: Questions for the midwife on Tuesday = baby
Chat: Menu board for opening week = bakery

Job, Used parts: A gearbox for a 2009 T5 turned up in Kassel = van
Chat: Rewrite this message so it sounds friendlier = none
Chat: Crib or bedside cot in a small bedroom? = baby
Memory: Yusuf's sister Elif does the shop's books = bakery
Chat: Ask Elif if the oven can be written off this year = bakery
Chat: Is the T5 allowed into the city's low-emission zone? = van

Chat: Compare parental leave for the two of us = baby
Job, Emails to answer: The landlord on Elm Street agrees to the sign = bakery
Chat: What's a word for fear of missing out in Spanish? = none
Memory: The van failed its inspection on the rear brakes = van
Chat: Hospital bag list = baby
Chat: Job ad for a Saturday helper = bakery

Chat: Can I drive with a worn brake disc to the garage? = van
Job, Hospital letters: The next scan is on March 28 = baby
Chat: Why do cats purr? = none
Chat: Sourdough starter smells of acetone = bakery
Chat: Sell the old bike rack from the roof = van
Memory: Elif will stay for two weeks after the birth = baby
"""),
}
