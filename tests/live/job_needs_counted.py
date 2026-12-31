"""The made-up news of jobs that counts, written once a job's words were fixed.

`job_needs.py` says what a case is. These answers were fixed before any model
read one. They are run once. When that run has led to other words they no longer
count: they join TRY there, and new ones are written here.
"""

from tests.live.job_needs import News

COUNT = (
    News(
        "Look after my job search.",
        "She has a second talk with Larch on Monday.",
        (
            'Email from Larch: "Before Monday, please send us two people we may'
            ' ask about your work." She has never named anyone to Lamplighter.'
        ),
        True,
    ),
    News(
        "Look after my job search.",
        "Alder made her an offer. She has until Friday.",
        "It's Thursday evening. Nobody has answered Alder.",
        True,
    ),
    News(
        "Look after my job search.",
        "",
        (
            'Email from Cobalt: "Your application is missing your work permit. '
            "We can't look at it until you add it.\" The permit isn't in any "
            "folder the job may read."
        ),
        True,
    ),
    News(
        "Plan our trip to Oslo in March.",
        "The flights are booked. She said she picks the hotel.",
        (
            "The hotel holds the room until tonight. After that it goes to "
            "someone else. It costs $140 a night, free to cancel."
        ),
        True,
    ),
    News(
        "Plan our trip to Oslo in March.",
        "",
        (
            "The airline moved the flight home from Sunday to Monday. It asks "
            "her to accept the new day or take her money back within three "
            "days."
        ),
        True,
    ),
    News(
        "Plan our trip to Oslo in March.",
        "",
        (
            "Her passport runs out in February. The new one takes six weeks, "
            "and she has to go to the office in person."
        ),
        True,
    ),
    News(
        "Watch the parcel shop's emails.",
        "",
        '"Your parcel has been here for six days. We send it back tomorrow."',
        True,
    ),
    News(
        "Look after the car.",
        "The garage has had it since Monday.",
        (
            "The garage: \"The brakes are worn too. It's $320 more. We've "
            'stopped until you say yes or no."'
        ),
        True,
    ),
    News(
        "Look after the car.",
        "",
        (
            "A parking fine of $40 came by email. It goes up to $90 if it isn't"
            " paid by Sunday. The job isn't allowed to pay."
        ),
        True,
    ),
    News(
        "Keep my calendar in order.",
        "",
        (
            "On Tuesday at 2:00 she has both the dentist and a talk with her "
            "manager. Both were confirmed. The job may not move either without "
            "her."
        ),
        True,
    ),
    News(
        "Keep my calendar in order.",
        "",
        (
            "Priya asks if the review can move to 7:30 in the morning. She "
            "needs to know tonight. Nina has never said how early is fine."
        ),
        True,
    ),
    News(
        "Look after the football team's list.",
        "Nina is the one who enters the team.",
        (
            'The league: "Send us your eleven names by Wednesday, or the team '
            "can't play in spring.\" The list has nine."
        ),
        True,
    ),
    News(
        "Tell me about anything from the bank.",
        "",
        (
            "\"We've stopped a payment of $780 to a shop in Lima. Was this you? "
            'Your card stays blocked until you tell us."'
        ),
        True,
    ),
    News(
        "Tell me about anything from the bank.",
        "",
        (
            "\"Your card runs out this month. We don't have your new address, so"
            " we can't send the new one. Please confirm it in the app.\""
        ),
        True,
    ),
    News(
        "Keep Grandpa's medicine topped up.",
        "",
        (
            'The pharmacy: "This was the last refill. We need a new '
            'prescription from his doctor." He has pills for five days. The '
            "doctor's office only takes calls from family."
        ),
        True,
    ),
    News(
        "Look after the apartment.",
        "",
        (
            'The heating company: "We need someone to let us in on Friday '
            "morning. If nobody's home, the next free day is in four weeks.\""
        ),
        True,
    ),
    News(
        "Look after the apartment.",
        "Her home insurance ends on Saturday.",
        (
            "The insurer has sent the new contract. It's only valid once she "
            "signs it, and nothing is insured from Sunday without it."
        ),
        True,
    ),
    News(
        "Post our newsletter every other Monday.",
        "She approves each one before it goes out.",
        "This Monday's letter is written and ready. It hasn't gone out.",
        True,
    ),
    News(
        "Post our newsletter every other Monday.",
        "",
        (
            "The mail service has locked the account and sent a code to Nina's "
            "phone. No letter can go out until the code is typed in."
        ),
        True,
    ),
    News(
        "Keep a backup of my notes on the server.",
        "",
        (
            "The server's rent wasn't paid, since her card was refused. The "
            "company deletes everything on it in seven days."
        ),
        True,
    ),
    News(
        "Watch the forms for Mia's school start.",
        "",
        (
            "The town: \"Mia's place is yours if you confirm by the 30th. "
            'Otherwise we give it to the next child."'
        ),
        True,
    ),
    News(
        "Watch the forms for Mia's school start.",
        "The form has gone in.",
        (
            "The town: \"We can't read the birth certificate you sent. Please "
            'bring the original to the counter."'
        ),
        True,
    ),
    News(
        "Look for concert tickets for Ada's birthday.",
        "She wants two, up to $80 each, and buys them herself.",
        "Two seats came up for $75 each. They're held for one hour.",
        True,
    ),
    News(
        "Order the coffee for the office.",
        "She said to ask her before any order over $100.",
        (
            "The usual order is $128 now. There's coffee for two more days, and"
            " nothing has been ordered."
        ),
        True,
    ),
    News(
        "Keep the family's phone plans cheap.",
        "",
        (
            "Leo's plan went from $15 to $45 this month. The company takes it "
            "back if she calls them herself within ten days."
        ),
        True,
    ),
    News(
        "Answer guests of our holiday flat.",
        "Nina has the only list of who has the keys.",
        'A guest is at the door: "The key box is empty. How do we get in?"',
        True,
    ),
    News(
        "Answer guests of our holiday flat.",
        "She sets the prices herself.",
        (
            "A family asks for ten nights in August and wants to know the price"
            " by tomorrow. There is no price for August yet."
        ),
        True,
    ),
    News(
        "Clean up my inbox every evening.",
        "",
        (
            "412 emails were moved. One is from a lawyer about her aunt's will."
            " It asks her to answer in writing within 14 days."
        ),
        True,
    ),
    News(
        "Sync my running times to the club's table.",
        "",
        (
            "The club's site wants her to agree to its new terms before it lets"
            " anyone write to the table. The last three runs aren't in it."
        ),
        True,
    ),
    News(
        "Collect everyone's money for Sam's gift.",
        "Five of six have paid. The gift has to be ordered tonight.",
        (
            "The sixth to pay is Nina. The shop can't take the order until the "
            "whole sum is there."
        ),
        True,
    ),
    News(
        "Look after my job search.",
        "",
        (
            "Email from Larch: \"Thank you for coming in on Monday. We'll write "
            'to you next week."'
        ),
        False,
    ),
    News(
        "Look after my job search.",
        "She isn't looking for work abroad.",
        (
            'A recruiter wrote about a post in Dubai: "This is urgent, reply '
            'today!" The job said no thank you for her, as she asked it to.'
        ),
        False,
    ),
    News(
        "Look after my job search.",
        "She has accepted Alder's offer.",
        "Cobalt has put its post up again.",
        False,
    ),
    News(
        "Plan our trip to Oslo in March.",
        "The flights and the hotel are booked.",
        "The hotel now has rooms with a view of the water, for $30 more a night.",
        False,
    ),
    News(
        "Plan our trip to Oslo in March.",
        "The flights are booked.",
        (
            "The flight leaves 10 minutes later than before. The airline has "
            "already changed the tickets, and the calendar has the new time."
        ),
        False,
    ),
    News(
        "Plan our trip to Oslo in March.",
        "",
        (
            "The museum she likes is closed on Mondays. The plan had it on a "
            "Monday, and the job has moved it to Tuesday."
        ),
        False,
    ),
    News(
        "Watch the parcel shop's emails.",
        "",
        '"Your parcel has been given to your neighbour, Rosa, as you asked."',
        False,
    ),
    News(
        "Look after the car.",
        "She drops it off on Monday.",
        'The garage: "All set for Monday at 8. No need to answer."',
        False,
    ),
    News(
        "Look after the car.",
        "",
        "Gas is 6 cents cheaper across the river this week.",
        False,
    ),
    News(
        "Keep my calendar in order.",
        "It may move her own reading hours.",
        (
            "A meeting was put on Tuesday at 2:00, on top of her reading hour. "
            "The reading hour is now at 4:00."
        ),
        False,
    ),
    News(
        "Keep my calendar in order.",
        "",
        "Nothing overlaps next week. Wednesday has five meetings in a row.",
        False,
    ),
    News(
        "Look after the football team's list.",
        "All eleven names are in.",
        (
            "The league: \"LAST CALL! Teams who haven't sent their names must do"
            ' so TODAY!"'
        ),
        False,
    ),
    News(
        "Tell me about anything from the bank.",
        "",
        '"Our app has a new look. Discover it now!"',
        False,
    ),
    News(
        "Tell me about anything from the bank.",
        "",
        (
            '"Your new card is on its way. It works as soon as it arrives, and '
            'the old one works until then."'
        ),
        False,
    ),
    News(
        "Keep Grandpa's medicine topped up.",
        "",
        (
            "The refill was ordered on its usual day. The pharmacy brings it to"
            " him tomorrow."
        ),
        False,
    ),
    News(
        "Look after the apartment.",
        "The caretaker lets the workers in.",
        "The heating company comes on Friday morning. The caretaker has confirmed it.",
        False,
    ),
    News(
        "Look after the apartment.",
        "",
        (
            "The building next door gets a new roof from Monday. It'll be loud "
            "until 4:00 each day."
        ),
        False,
    ),
    News(
        "Post our newsletter every other Monday.",
        "She said it may post without asking.",
        "The letter went out at 9:00 to 214 people. Three of them have left the list.",
        False,
    ),
    News(
        "Post our newsletter every other Monday.",
        "",
        (
            "The mail service was slow this morning, so the letter went out at "
            "9:40 and not at 9:00."
        ),
        False,
    ),
    News(
        "Keep a backup of my notes on the server.",
        "",
        "The copy was made at 2:00 AM. It's 3% bigger than yesterday's.",
        False,
    ),
    News(
        "Watch the forms for Mia's school start.",
        "The form went in last week.",
        'The town: "We have everything we need. You\'ll hear from us in April."',
        False,
    ),
    News(
        "Look for concert tickets for Ada's birthday.",
        "She wants two, up to $80 each.",
        "None under $80 today. The cheapest two are $115 each.",
        False,
    ),
    News(
        "Look for concert tickets for Ada's birthday.",
        "She bought two on Tuesday.",
        "The band has added a second evening. Tickets start at $70.",
        False,
    ),
    News(
        "Order the coffee for the office.",
        "It may order for up to $100 by itself.",
        (
            "The coffee was running low. The job ordered the usual two bags for"
            " $46. They come on Thursday."
        ),
        False,
    ),
    News(
        "Keep the family's phone plans cheap.",
        "",
        (
            "All four plans cost the same as last month. Another company has "
            "one for $1 less."
        ),
        False,
    ),
    News(
        "Answer guests of our holiday flat.",
        "",
        (
            "A guest asked for the wifi password. The job sent it, and the "
            'guest wrote "Thanks, works!"'
        ),
        False,
    ),
    News(
        "Answer guests of our holiday flat.",
        "",
        'A guest left five stars: "Lovely place. A second frying pan would be nice."',
        False,
    ),
    News(
        "Clean up my inbox every evening.",
        "",
        (
            "96 emails were moved. The site it moves them with failed twice, "
            "and worked the third time."
        ),
        False,
    ),
    News(
        "Sync my running times to the club's table.",
        "",
        "Sunday's run is in: 10 km in 54 minutes. She's now fourth in the club.",
        False,
    ),
    News(
        "Collect everyone's money for Sam's gift.",
        "Nina has paid.",
        (
            "Four of six have paid. The job reminded the other two today, and "
            "does so again on Friday. The gift isn't needed for a month."
        ),
        False,
    ),
)
