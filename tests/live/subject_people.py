"""Made-up people's days, each thing with the subject it is really about.

A thing is a chat, a job's result or a saved memory, as one line. Its true
subject is fixed here, before any model sees it: a word for one thing in the
person's life, `none` for a passing question, or two words with a bar when
either is right. The same thing goes by several names on purpose, and some
names belong to two different things. DESIGN is for choosing the words the
model is given, and JUDGE is run only once those words are fixed.

JUDGE has been run once, for a model that makes the subjects itself. NAMED is
for one that sorts into subjects the person has named, so by then DESIGN and
JUDGE both serve to choose its words, and NAMED is the one kept unseen.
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

# What each person calls their subjects, with the line that stands below the name.
NAMES: Mapping[str, Mapping[str, tuple[str, str]]] = {
    "potter": {
        "studio": ("The studio", "The pottery on Weir Lane"),
        "dog": ("Biscuit", "The whippet"),
        "norway": ("Norway", "Two weeks in May"),
    },
    "sailor": {
        "boat": ("The boat", "Moth, at mooring 41"),
        "flat": ("The flat", "Shared with Jo"),
        "larkspur": ("Larkspur", "The website for work"),
    },
    "teacher": {
        "school": ("School", "Maths at Northgate"),
        "running": ("Running", "The hilly 25K"),
        "hedda": ("Aunt Hedda", "84, lives alone in Lund"),
    },
    "baker": {
        "bakery": ("The bakery", "Crumb, on Elm Street"),
        "baby": ("The baby", "Due in July"),
        "van": ("The van", "A 2009 T5"),
    },
    "nurse": {
        "choir": ("Choir", "Thursdays, spring concert"),
        "house": ("The house", "Fixing up 9 Quarry Road"),
        "theo": ("Theo", "Our son, nine"),
        "exam": ("The exam", "Specialist nurse, in June"),
        "allotment": ("The allotment", "Plot 12"),
    },
    "translator": {
        "novel": ("The novel", "For Aldine Press"),
        "mother": ("Mum", "Moving into Beech Court"),
        "chess": ("Chess club", "Tuesday evenings"),
        "japan": ("Japan", "Three weeks in October"),
        "taxes": ("Taxes", "The yearly return"),
    },
    "joiner": {
        "stairs": ("The Okafor stairs", "Oak, for a client"),
        "workshop": ("The workshop", "Unit 6"),
        "wedding": ("The wedding", "Ours, September 12"),
        "horse": ("Juniper", "The mare"),
        "podcast": ("The podcast", "Offcuts, every other week"),
    },
}

# About a tenth of these are about something real that has no subject yet, such
# as a neighbour's party. The right answer for them is `none`.
NAMED: Mapping[str, Days] = {
    "nurse": _days("""
Job, Emails to answer: The conductor moved the rehearsal to 7:30 = choir
Chat: How thick should plasterboard be on a ceiling? = house
Chat: Reading list on wound care for the first module = exam
Job, School letters: Class 4 goes swimming from Monday = theo
Chat: What's the plural of octopus? = none
Memory: Plot 12 has clay soil and gets sun until four = allotment
Chat: Invite the neighbours to a street party = none
Chat: He's scared of the dark again, what helps? = theo

Job, Emails to answer: The plumber can come on the 14th = house
Chat: Alto part of the Faure, where do we breathe? = choir
Chat: When do I sow broad beans? = allotment
Chat: Quiz me on heart failure drugs = exam
Chat: Change 200 dollars into pounds = none
Memory: Theo is allergic to peanuts = theo
Job, Water committee: The taps are off until March 1 = allotment
Chat: Swap my Tuesday night shift with Ravi = none

Chat: Write to the council about the loft window = house
Chat: Birthday party for ten nine-year-olds = theo
Memory: The exam is on June 17 in Leeds = exam
Chat: Black dress or white shirt for the concert? = choir
Chat: Slugs ate every lettuce = allotment
Chat: Summarise this long article about whales = none
Job, Deliveries: The bathroom tiles come on Friday = house
Chat: Study plan, six hours a week until June = exam

Job, Emails to answer: The hall wants a deposit by the 20th = choir
Chat: Is a 7 on the maths test good for his age? = theo
Chat: Which grout for a shower floor? = house
Chat: What's the difference between jam and marmalade? = none
Memory: Mrs. Lindqvist on plot 13 shares her shed = allotment
Chat: Book a room near the test centre for one night = exam
Chat: Cheap flights to Malaga for my sister = none
Job, School letters: Parents' evening is on Wednesday = theo

Chat: The electrician's bill looks too high, check it = house
Chat: Programme notes for the spring concert, half a page = choir
Job, Emails to answer: My application was accepted, the fee is due = exam
Chat: How far apart do I plant the currants? = allotment
Chat: Rewrite this so it sounds less angry = none
Chat: Football boots, size 35, under 30 pounds = theo
Memory: The loft can't be used until it's insulated = house
Chat: Sheet music for sixteen, can I copy it legally? = choir
"""),
    "translator": _days("""
Chat: Another word for "gloaming" that isn't twilight = novel
Job, Emails to answer: Beech Court has a room free from May 1 = mother
Chat: Best answer to the London System? = chess
Memory: The person has a rail pass from October 3 = japan
Chat: How long do I boil an egg at altitude? = none
Chat: Can I deduct a desk I bought in January? = taxes
Job, Emails to answer: The editor wants chapters 4 to 6 by Monday = novel
Chat: Fix the printer, it prints pink = none

Chat: Sort 40 years of photo albums, where do I start? = mother
Chat: Ryokan in Kanazawa with a private bath = japan
Job, Club results: We lost 3 to 5 against Riverside = chess
Memory: The accountant is called Bram and wants PDFs = taxes
Chat: Does the narrator lie in chapter 2? = novel
Chat: What does a carbon tax do? = none
Chat: Write to the pharmacy about her new address = mother
Chat: Birthday present for a colleague who likes tea = none

Chat: Table of who plays whom next Tuesday = chess
Job, Post scan: A letter from the tax office about 2025 = taxes
Chat: How do I say "I can't eat pork" politely in Japanese? = japan
Chat: Keep the puns in the harbour scene = novel
Memory: Her cat Olive has to come along = mother
Chat: Is it going to rain tomorrow? = none
Job, Fares: Osaka is down to 640 euros = japan
Chat: Add up my income from the invoices folder = taxes

Job, Emails to answer: Aldine wants a different title = novel
Chat: Which of her furniture fits in 24 square metres? = mother
Chat: Teach me the rook endgame everyone gets wrong = chess
Chat: Explain quantum computing to a ten-year-old = none
Chat: Suica card or paper tickets? = japan
Chat: Bram asks for the bank statements of March = taxes
Memory: The book is written in the present tense = novel
Chat: Can a landlord raise the rent twice a year? = none

Chat: Cancel the phone line at the old house = mother
Job, Emails to answer: Two new members want to join on Tuesday = chess
Chat: Is my home office a room or a corner for the form? = taxes
Chat: Three nights in Kyoto or four? = japan
Chat: Remove the background from this picture = none
Chat: Footnote or glossary for the sailing terms? = novel
Job, Beech Court letters: The doctor's visit is on the 18th = mother
Chat: The clocks need new batteries, which type? = chess|none
"""),
    "joiner": _days("""
Chat: Rise and going for 14 steps, 2.75 metres high = stairs
Job, Emails to answer: The landlord of unit 6 wants the meter reading = workshop
Memory: The wedding is on September 12 at the lake = wedding
Chat: She's limping on the left front leg = horse
Chat: Questions for a guest who builds guitars = podcast
Chat: What's the tallest building in Europe? = none
Job, Emails to answer: Mrs. Okafor wants a darker oil = stairs
Chat: Fix the slow laptop = none

Chat: Dust extraction for a table saw, what size? = workshop
Chat: Seat 74 people at round tables = wedding
Job, Vet and farrier: The farrier comes on the 6th = horse
Chat: Cut the first ten minutes, the sound is bad = podcast
Chat: Oak or ash for a handrail that gets wet? = stairs
Memory: Juniper gets no apples, she had laminitis = horse
Chat: Translate this sign from Polish = none
Chat: Apply for a parking permit at home = none

Job, Emails to answer: The band asks for a deposit = wedding
Chat: Is the insurance right for a shop with a spray booth? = workshop
Chat: Final bill for the Okafors, three days extra = stairs
Job, Listener post: Someone wants an episode on hand planes = podcast
Chat: Vows that aren't cheesy = wedding
Chat: What rhymes with orange? = none
Chat: How much hay for a 480 kilo mare in winter? = horse
Memory: The heating in unit 6 is off at weekends = workshop

Chat: The treads creak, what did I do wrong? = stairs
Chat: Title for the episode about glue = podcast
Chat: Compare these two caterers = wedding
Chat: Remind me how compound interest works = none
Job, Used tools: A band saw for 900 in Halle = workshop
Chat: Can she share a field with a pony? = horse
Job, Emails to answer: Mr. Okafor will be home on the 22nd to let us in = stairs
Chat: Get-well card for my uncle = none

Job, Listener post: Episode 31 has a wrong link = podcast
Chat: Rain plan for a lakeside ceremony = wedding
Chat: Rota for who sweeps and who empties the bins at unit 6 = workshop
Chat: Trailer licence, do I need one to move her? = horse
Chat: How do I get candle wax out of carpet? = none
Memory: New episodes come out on Mondays = podcast
Chat: Photo of the finished staircase for the website = stairs
Chat: Aunt Ilse doesn't eat gluten, tell the caterer = wedding
"""),
}
