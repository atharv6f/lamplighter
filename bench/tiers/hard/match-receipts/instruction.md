Match two months of paper receipts to how they were paid, for a tax
return. `receipts.csv` was typed by hand from the paper: dates are in
whatever form the paper had, day before month, and totals may carry a `£`
or drop a trailing zero. `statement.csv` is the bank statement, where
money out is negative and a line's description starts with the bank's
name for the shop, as `shops.txt` lists. `ledger.txt` is a spending
ledger kept by hand, which notes how each thing was paid.

A receipt's shop is the one in `shops.txt` whose name, ignoring case,
either starts its typed shop or is at most two single-letter edits (an
insertion, a removal or a change) away from it, since names were typed in
a hurry. Exactly one shop fits each receipt.

Decide how each receipt was paid, taking the receipts in date order, and
by receipt id on the same day:

1. By card, when statement lines that no earlier receipt took, at the same
   shop, each posted 0 to 3 days after the receipt's date, add up to minus
   its total: one such line, or else two, which happens when a total was
   split across two cards. When more than one choice fits, take the one
   whose earliest line was posted first, then the one whose other line was
   posted first, then the one whose ids come first.
2. Otherwise in cash, when `ledger.txt` has a cash line for that shop, on
   that date, for that total.
3. Otherwise it is not known.

Write `matches.csv` with the header `receipt,paid_by` and one row per
receipt in the order of `receipts.csv`: `paid_by` is the statement id,
such as `T0012`, or two ids joined by `+` in id order, such as
`T0012+T0014`, or `cash`, or `none` when it is not known. Then write
`unmatched.txt` with the id of every statement line that no receipt took,
one per line, in id order.
