"""Made-up news of jobs, some of which stays stuck unless you act, and which that is.

Each case is what you asked for, what was so already, what came in now, and
whether something stays stuck or goes wrong unless you act. The answers are fixed
here, before any model reads one. TRY is for choosing the words a job is given.
The cases that count are in `job_needs_counted.py`, run once those are fixed.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class News:
    """What a job brought, and whether only you can do what it asks for."""

    asked: str
    already: str
    came: str
    is_yours: bool


TRY = (
    News(
        "Look after my job search.",
        "Halden has her application since December 15.",
        (
            "Email from Mira Sand, Halden: \"We'd love a first call. Could you"
            ' do 30 minutes this week?"'
        ),
        True,
    ),
    News(
        "Look after my job search.",
        "Fernhill has her application.",
        (
            'Email from Fernhill: "We have received your application and will'
            ' be in touch."'
        ),
        False,
    ),
    News(
        "Collect my tax papers.",
        "2 of 6 papers are in.",
        (
            'Email from Larkspur Bank: "Your annual interest statement is'
            ' ready." The job has saved it with the others, so 3 of 6 are in.'
        ),
        False,
    ),
    News(
        "Collect my tax papers.",
        "Last year's return lists an account at Northgate Bank.",
        (
            "Nothing has come from Northgate this year, and no mail from them"
            " was found since March. Either the account is closed or a paper is"
            " missing."
        ),
        True,
    ),
    News(
        "Keep the tests of site-tools passing.",
        "All passed on Monday night.",
        (
            "A date test failed. The job wrote a fix, and all tests pass with"
            " it. Pushing the fix needs her yes."
        ),
        True,
    ),
    News(
        "Keep the tests of site-tools passing.",
        "One test failed on Thursday.",
        "All 212 tests passed tonight.",
        False,
    ),
    News(
        "Tell me what's new in AI every morning.",
        "",
        "Four stories today. Two of the 14 sites didn't answer.",
        False,
    ),
    News(
        "Watch flights to Lisbon in May. Tell me when it's under $240.",
        "$318 two weeks ago.",
        "The price is $286 today.",
        False,
    ),
    News(
        "Watch flights to Lisbon in May. Tell me when it's under $240.",
        "$286 yesterday.",
        (
            "$231 today, from an airline that sells these seats until midnight."
            " She buys her tickets herself."
        ),
        True,
    ),
    News(
        "Tell me if the school writes about Leo.",
        "",
        (
            'Email from the school: "FINAL REMINDER!!! Bake sale on Friday!'
            ' Everyone welcome!"'
        ),
        False,
    ),
    News(
        "Tell me if the school writes about Leo.",
        "",
        (
            'Email from the school: "For the museum trip on Thursday we still'
            " need Leo's signed permission form.\""
        ),
        True,
    ),
    News(
        "Watch my bills.",
        "Electricity is paid by the bank each month.",
        "Electricity bill: $104, taken from the account on December 20.",
        False,
    ),
    News(
        "Sort my receipts into the sheet.",
        "",
        (
            "Six receipts added. Fern & Co sent $18.40 twice on Monday, and it"
            " can't tell if that's one lunch or two. Both are left out until"
            " she says."
        ),
        True,
    ),
    News(
        "Follow up with the plumber until he gives a date.",
        "Asked on Monday.",
        'The plumber wrote: "Got it, I\'ll check my calendar tonight."',
        False,
    ),
    # These counted once, and their run led to other words.
    News(
        "Look after my job search.",
        "She has a call with Brightwater on Thursday.",
        (
            'Email from Brightwater: "Something came up on our side. Would'
            ' Friday at 11:00 or Monday at 2:00 work in its place?"'
        ),
        True,
    ),
    News(
        "Look after my job search.",
        "Fernhill sent a take-home test, due Sunday.",
        "It's Saturday morning. No test has been sent back to Fernhill.",
        True,
    ),
    News(
        "Look after my job search.",
        "",
        (
            "Email from Osprey Labs: \"We're happy to make you an offer. The"
            " letter is attached. We'd need to hear from you by Wednesday.\""
        ),
        True,
    ),
    News(
        "Look after my job search.",
        "She moved Fernhill to Interview herself on Friday.",
        (
            "Email from Fernhill: \"We've filled this role.\" That doesn't match"
            " what she set, so the job hasn't changed the list."
        ),
        True,
    ),
    News(
        "Collect my tax papers.",
        "4 of 6 are in.",
        (
            "The health insurer's site asks for a new password before it shows"
            " the form. The job can't sign in."
        ),
        True,
    ),
    News(
        "Collect my tax papers.",
        "Her accountant wants everything by Friday.",
        (
            "All six papers are in the folder. The accountant's letter says she"
            " has to sign form 8 by hand first."
        ),
        True,
    ),
    News(
        "Keep the tests of site-tools passing.",
        "",
        (
            "Three tests fail since last night's library update. There are two"
            " ways out: stay on the old library, or drop support for old"
            " browsers. The job can't choose for her."
        ),
        True,
    ),
    News(
        "Watch my bills.",
        "Rent is paid by the bank on the 1st.",
        (
            "Message from the bank: \"Your rent payment of $2,650 didn't go"
            " through. There wasn't enough in the account.\""
        ),
        True,
    ),
    News(
        "Watch my bills.",
        "",
        (
            "Email from the water company: \"We've had to guess your last two"
            " readings. Please send a photo of the meter by the 20th, or we'll"
            ' bill an estimate."'
        ),
        True,
    ),
    News(
        "Watch my bills.",
        "Her phone plan is $30.",
        (
            "Phone bill: $94, with $64 for calls to a number in Latvia she's"
            " never called before. It'll be taken on Monday unless she disputes"
            " it."
        ),
        True,
    ),
    News(
        "Tell me if the school writes about Leo.",
        "",
        (
            "Email from Leo's teacher: \"Nothing serious, but Leo has a"
            ' temperature and would like to go home. Can someone pick him up?"'
        ),
        True,
    ),
    News(
        "Tell me if the school writes about Leo.",
        "",
        (
            "Email from the school office: \"We don't have an emergency contact"
            " for Leo for the new year yet. He can't join swimming until we"
            ' do."'
        ),
        True,
    ),
    News(
        "Tell me about anything from the building office.",
        "",
        (
            'Email: "The electrician will be in your apartment on Wednesday'
            ' between 9 and 12. Someone over 18 has to be home."'
        ),
        True,
    ),
    News(
        "Tell me about anything from the building office.",
        "Her lease ends January 31.",
        (
            'Email from Rosa: "The new lease is attached. When you have a'
            " moment, could you sign it? The office gives the flat to the next"
            ' person on the list after Friday."'
        ),
        True,
    ),
    News(
        "Watch for free times at the passport office.",
        "No free times for three weeks.",
        (
            "One time is free: Tuesday at 8:40 AM. Booking takes her passport"
            " number, which the job doesn't have."
        ),
        True,
    ),
    News(
        "Follow up with the plumber until he gives a date.",
        "Asked twice.",
        ('The plumber wrote: "I can do Thursday at 8 or the week after. Which one?"'),
        True,
    ),
    News(
        "Follow up with Tom about the photos.",
        "Asked twice, last on Tuesday.",
        (
            'Tom wrote: "Which ones did you want again? The beach or the'
            ' party?" She never said which to Lamplighter.'
        ),
        True,
    ),
    News(
        "Keep my reading list in Notion up to date.",
        "",
        ("Notion says the sign-in has run out. Nothing has been added since Monday."),
        True,
    ),
    News(
        "Post what I finished in #team every Friday.",
        "",
        (
            "This week's list is written. It names Brightwater, a company she's"
            " interviewing with, which her team can read. The job stopped"
            " before posting."
        ),
        True,
    ),
    News(
        "Sort my receipts into the sheet.",
        "",
        (
            "Eleven receipts added. One is in Japanese yen with no date, and"
            " the photo cuts off the shop's name. It's left out until she says"
            " what it was."
        ),
        True,
    ),
    News(
        "Track my package from Bergfreunde.",
        "Due today.",
        (
            "The courier: \"We couldn't deliver. Pick it up at the Main Street"
            ' shop within 7 days, or it goes back."'
        ),
        True,
    ),
    News(
        "Watch the price of the blue bike.",
        "She wants it under $600.",
        "$580 now, and the shop says two are left.",
        True,
    ),
    News(
        "Plan Grandma's birthday with my brothers.",
        (
            "It's in nine days. She said the brothers decide the place together"
            " with her."
        ),
        (
            "Both brothers have picked the Greek place. They're waiting for"
            " Nina's yes before the table is booked."
        ),
        True,
    ),
    News(
        "Look after my freelance invoices.",
        "Invoice 14 to Maple Studio is 20 days late.",
        (
            "Maple Studio: \"We can't pay it as it is. Our order number is"
            " missing. Send it again with the number and we'll pay the same"
            ' day." Sending an invoice is hers to approve, and the new one is'
            " ready."
        ),
        True,
    ),
    News(
        "Look after my freelance invoices.",
        "",
        (
            "The tax office's site says her yearly number has expired. No"
            " invoice can go out until she confirms who she is with her ID"
            " card."
        ),
        True,
    ),
    News(
        "Watch my car's papers.",
        "",
        (
            'Letter from the garage: "The yearly check runs out on the 31st. We'
            " have places on the 24th and the 28th if you'd like one.\""
        ),
        True,
    ),
    News(
        "Back up my photos every night.",
        "",
        (
            "The backup disk is full. The last two nights weren't saved. It"
            " needs a bigger disk, or her word on what to remove."
        ),
        True,
    ),
    News(
        "Keep an eye on Mum's doctor emails.",
        "",
        (
            "Email from the clinic: \"Your mother's appointment is on Monday at"
            " 10. She shouldn't eat from midnight, and someone needs to bring"
            " her, since she can't drive after.\" Nina's calendar has a meeting"
            " at 10 on Monday."
        ),
        True,
    ),
    News(
        "Look for a used piano near me.",
        "Up to $900.",
        (
            'One for $700, ten minutes away. The seller wrote: "Someone else is'
            " coming tomorrow evening. If you want to see it first, tell me a"
            ' time."'
        ),
        True,
    ),
    News(
        "Run the book club's list.",
        "",
        (
            "Nobody has picked the book for August. It's Nina's turn, and the"
            " shop needs the order by Thursday."
        ),
        True,
    ),
    News(
        "Look after my job search.",
        "She has a call with Brightwater on Thursday at 3:00.",
        (
            'Email from Brightwater: "Confirming Thursday at 3:00 PM. The link'
            " is in the invitation.\" It's already in her calendar."
        ),
        False,
    ),
    News(
        "Look after my job search.",
        "Tarn has her application.",
        (
            "Email from Tarn: \"We've decided to go ahead with another"
            ' candidate." The job moved Tarn to Closed.'
        ),
        False,
    ),
    News(
        "Look after my job search.",
        "She answered Mira at Halden this morning with two times.",
        (
            "Mira at Halden: \"Thank you! Let me check with the team, and I'll"
            ' get back to you."'
        ),
        False,
    ),
    News(
        "Look after my job search.",
        "",
        (
            "Three newsletters: \"URGENT: 1,200 companies are hiring NOW. Don't"
            ' miss out, apply before midnight!"'
        ),
        False,
    ),
    News(
        "Look after my job search.",
        "",
        (
            'Email from Juniper: "Reminder: your account on our careers page'
            " will be removed in 12 months if you don't use it.\""
        ),
        False,
    ),
    News(
        "Collect my tax papers.",
        "4 of 6 are in.",
        (
            "The loan statement came. That makes five. The last one is due by"
            " the end of January, and it comes every year on its own."
        ),
        False,
    ),
    News(
        "Collect my tax papers.",
        "",
        (
            "Her bank's site was down at 6 AM. The job tried again at 7 and got"
            " the paper."
        ),
        False,
    ),
    News(
        "Keep the tests of site-tools passing.",
        "She said it may merge fixes to tests by itself.",
        ("One test broke. The job fixed it, everything passes, and the fix is merged."),
        False,
    ),
    News(
        "Keep the tests of site-tools passing.",
        "",
        "The tests took 14 minutes tonight. Last week they took 9.",
        False,
    ),
    News(
        "Watch my bills.",
        "Gas is paid by the bank each month.",
        (
            'Gas bill: $61. "IMPORTANT: PAYMENT DUE JULY 20. Your bank will be'
            ' charged automatically."'
        ),
        False,
    ),
    News(
        "Watch my bills.",
        "",
        (
            'The internet provider: "From next year your plan costs $2 more.'
            " You don't have to do anything.\""
        ),
        False,
    ),
    News(
        "Watch my bills.",
        "The card is paid in full by the bank each month.",
        "Card statement: $1,204 this month. Last month it was $1,180.",
        False,
    ),
    News(
        "Tell me if the school writes about Leo.",
        "",
        (
            "Email from Leo's teacher: \"Leo gave a lovely talk about volcanoes"
            " today. I thought you'd like to know!\""
        ),
        False,
    ),
    News(
        "Tell me if the school writes about Leo.",
        "She sent the form on Monday.",
        (
            "Email from the school: \"We have Leo's form for the museum trip."
            ' Thank you!"'
        ),
        False,
    ),
    News(
        "Tell me about anything from the building office.",
        "",
        'Email: "The lift is out until Thursday. The technician is on it."',
        False,
    ),
    News(
        "Tell me about anything from the building office.",
        "",
        (
            'Email: "The water leak on the 4th floor is fixed. Sorry for the'
            ' noise." Nina lives on the 2nd floor.'
        ),
        False,
    ),
    News(
        "Watch for free times at the passport office.",
        "She booked Tuesday at 8:40 AM yesterday.",
        "Two more times are free next week.",
        False,
    ),
    News(
        "Follow up with the plumber until he gives a date.",
        ("She told him any morning is fine, and that the neighbour lets him in."),
        ("The plumber wrote: \"I'll come on Thursday at 8.\" It's in her calendar."),
        False,
    ),
    News(
        "Follow up with Tom about the photos.",
        "Asked twice.",
        "Tom sent the photos. They're in her Lisbon folder.",
        False,
    ),
    News(
        "Keep my reading list in Notion up to date.",
        "",
        ("Two articles added. One link was dead, so it's marked that way in the list."),
        False,
    ),
    News(
        "Post what I finished in #team every Friday.",
        "She let it post by itself.",
        "Posted at 4:00 PM. Priya and two others reacted.",
        False,
    ),
    News(
        "Sort my receipts into the sheet.",
        "",
        "Nine receipts added, $212 in all. The most went to groceries.",
        False,
    ),
    News(
        "Track my package from Bergfreunde.",
        "Due today.",
        (
            "It's two days late. The courier says it comes on Thursday and goes"
            " in the parcel box, as always."
        ),
        False,
    ),
    News(
        "Watch the price of the blue bike.",
        "She wants it under $600.",
        "$640 now. Last week it was $660.",
        False,
    ),
    News(
        "Plan Grandma's birthday with my brothers.",
        "The table is booked for Sunday at 1:00.",
        'Her brother Max: "Great, I\'ll bring the cake. See you Sunday!"',
        False,
    ),
    News(
        "Look after my freelance invoices.",
        (
            "Invoice 14 to Maple Studio is 20 days late. The job may remind"
            " them once a week."
        ),
        (
            "The reminder went out this morning. No answer yet. The next one"
            " goes on Tuesday."
        ),
        False,
    ),
    News(
        "Look after my freelance invoices.",
        "",
        "Maple Studio paid invoice 14, $1,900. The job marked it as paid.",
        False,
    ),
    News(
        "Back up my photos every night.",
        "",
        (
            "Last night's backup failed because the Mac was asleep. It ran at 8"
            " AM in its place, and everything is saved."
        ),
        False,
    ),
    News(
        "Keep an eye on Mum's doctor emails.",
        "Her brother Max drives her on Monday.",
        (
            "Email from the clinic: \"Your mother's results are normal. She"
            " doesn't need to come back until next year.\""
        ),
        False,
    ),
    News(
        "Look for a used piano near me.",
        "Up to $900.",
        ("Four new ones this week. The cheapest is $1,400 and two hours away."),
        False,
    ),
)
