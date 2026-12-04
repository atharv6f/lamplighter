`exports/` holds two bank exports for July to September 2026:
`checking.csv` from one bank, and `card.csv`, a credit card, from another.
They differ in their columns, date format, number format and text
encoding, so look at each file's header and bytes before reading it.
`rules.txt` says which category each payee is in.

Write `totals.csv` with the header `month,category,total` and one row for
each month and category that has a transaction: the month as `YYYY-MM`,
the category, and the sum of that category's transactions in that month,
money in positive and money out negative, with two decimals, such as
`-433.16`. A payee that no rule matches is in the category `other`.

Leave out the category `transfer`. Paying the card off from checking
moves money between the two accounts, so it is neither spent nor earned.
Sort the rows by month, then by category in byte order.
