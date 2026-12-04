`meetings/` holds the notes of sixty weekly team meetings, one file per
meeting, named by its date. Most of each note is updates and discussion,
but now and then the team makes a decision. Some decisions were later
reversed by a later meeting: it went back on the decision, cancelled it,
or returned to how things were before. A meeting that looks at a decision
again and keeps it has not reversed it, nor has one that only suggests or
talks about going back without deciding to. A remark or a question with
no decision in it is not a decision.

Write `reversals.csv` with the header `decided,reversed` and one row for
each decision that a later meeting reversed: the date of the meeting that
made the decision, then the date of the meeting that reversed it, both as
`YYYY-MM-DD`. Sort the rows by the decision's date, then by the reversal's date,
earliest first.
