These files hold one household's money: a checking account's monthly
exports in `checking/`, a savings account's download in `savings.ofx`, a
brokerage account in `brokerage/`, a credit card in `card.json`, a
mortgage in `mortgage.toml` and `mortgage_extra.csv`, and money lent to and
borrowed from friends in `iou.txt`. Work out the household's net worth at
the end of Sunday 29 November 2026, the "day", in US dollars.

Use the date each entry shows, as written, ignoring any time or time
zone after it. Count only entries dated on or before the day. Work in
exact decimals and round only where a rule below says so, to the cent
with halves rounded up.

- **Checking**: the balance in `checking/opening.txt` plus every
  transaction after it. Each monthly export runs a few days into the next
  month, so the same transaction can appear in two exports; its
  `Transaction ID` tells. Debits take money out and credits put it in.
- **Savings**: the download's ledger balance is for a later date than the
  day. Take back out every transaction posted after the day.
- **Brokerage**: shares held of each symbol, from `trades.csv` and the
  split in `splits.csv` (a ratio of 3:1 turns each share held before its
  date into three; trades dated before the split count shares as they
  were before it). Value each symbol at its last close in `prices.csv` on
  or before the day, times the shares held. For a symbol priced in euros,
  convert at the `eur_usd.csv` rate of that same closing date. Round each
  symbol's dollar value, then add them.
- **Credit card**: what is owed is the last statement's balance plus each
  `posted` entry dated after the statement's closing date. Pending entries
  do not count yet. Charges are positive; payments and refunds negative.
- **Mortgage**: the balance starts at the principal. On each payment day,
  from the first payment, the month's interest is the balance times the
  annual rate over 12, rounded, and the payment less that interest comes
  off the balance. Each extra payment comes straight off the balance on
  its date, after that day's regular payment if both fall on one day.
- **Friends**: money lent and not yet paid back is owed to the household;
  money borrowed and not yet paid back is owed by it. The friends total is
  what friends owe the household less what it owes them.

The net worth is checking plus savings plus brokerage plus the friends
total, less what is owed on the card and the mortgage.

Write `networth.json` in the working folder, one JSON object whose values
are strings of dollars with exactly two decimals and a leading `-` when
negative, such as `"-12.50"`, with these keys: `checking`, `savings`,
`brokerage`, `card` (what is owed), `mortgage` (what is owed), `friends`,
and `net_worth`.
