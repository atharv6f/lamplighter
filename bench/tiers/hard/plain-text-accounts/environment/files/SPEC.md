# accounts: a plain-text ledger

`python3 accounts.py COMMAND FILE [OPTIONS]` reads a journal file and
either checks it or prints balances. It uses Python's standard library
only.

## The journal

The file is UTF-8 text, read line by line. Lines are numbered from 1.

- On any line, a `;` and everything after it is a comment, and the
  spaces and tabs before it go with it. Spaces and tabs at the end of a
  line are ignored too. A line that is then empty or holds
  only spaces and tabs is ignored wherever it is, and does not end a
  transaction's postings.
- A **date** is a real calendar date written `YYYY-MM-DD`. An **amount** is a number and a currency
  with one space between, such as `-12.50 EUR`: the number is an optional
  `-`, one or more digits, and optionally `.` and one or two digits; the
  currency is three capital letters. An **account** is one or more names
  joined by `:`, such as `Assets:Bank:Checking`; a name is ASCII
  letters, digits and `-`, starting with a letter.

There are three kinds of entry.

**A transaction** starts with a line `DATE DESCRIPTION`, the description
being any text, possibly none. The lines right after it that start with a
space or a tab are its postings; such a line anywhere else is an error. A posting is the account, then, if it
has one, a gap and an amount. A gap starts with a tab or with two spaces,
and may go on with more spaces and tabs. At most one posting in
a transaction may leave out its amount, and only when every other posting
has the same currency; it then takes the amount that makes the
transaction balance. A transaction **balances** when, for each currency,
its postings add up to exactly zero. A transaction needs at least two
postings.

**A balance assertion** is a line `DATE balance ACCOUNT AMOUNT`. It holds
when, at the end of that date, the account and all the accounts under it
(those whose name starts with its name and a `:`) hold exactly that
amount in that currency, counting every transaction dated on or before
that date.

**A price** is a line `DATE price CUR AMOUNT`, such as
`2026-03-01 price USD 0.92 EUR`: one unit of the currency costs that
amount, from that date on.

Entries need not be in date order. A line that starts with a date and
the word `balance` or `price` but is not a valid assertion or price is an
error, not a transaction. Every other line is an error.

## `check FILE`

Prints `ok` and exits 0 when the journal has no error. Otherwise it
prints one line per error, as `line N: MESSAGE`, in order of `N`, and
exits 1. For an error in a transaction, `N` is the line of its date. The
messages are exactly:

- `cannot read this line`, for a line that is none of the above. A
  posting line that cannot be read is this error on its own line, and its
  transaction gets no other error and counts for nothing.

A transaction gets at most one of the next four errors, the first in
this list that applies:

- `needs two postings`
- `more than one posting without an amount`
- `cannot fill in an amount with more than one currency`
- `does not balance`, for a transaction that does not balance.

And for a balance assertion:

- `balance is X, not Y`, for an assertion that does not hold: `X` is what
  the account holds in that currency and `Y` what the line asserts, both
  as amounts written as below. A transaction with an error counts for
  nothing in any assertion.

## `balance FILE [--at DATE] [--in CUR]`

Runs only when `check` would find no error; otherwise it prints what
`check` prints and exits 1. It prints, for each account that has a
posting and each account above one (`Assets` and `Assets:Bank` above
`Assets:Bank:Checking`), and for each currency, the total of the account
and all the accounts under it, counting transactions dated on or before
`--at`, or all of them without it. A line is printed only when its total
is not zero. The lines are sorted by account name, then currency, both
in byte order, and each is:

    Assets:Bank:Checking  1234.50 EUR

the account, two spaces, and the amount. An amount is written with
exactly two decimals and a `-` when negative, and never as `-0.00`.

With `--in CUR`, each account's totals are converted into `CUR` and
added, and the line shows that one sum, if it is not zero. A total
already in `CUR` is kept as it is. A total in another currency `X` is
converted by the latest price line dated on or before `--at` (or the
latest of all, without it) that is either `price X N CUR`, by which the
total is multiplied by `N`, or `price CUR N X`, by which it is divided
by `N`. When both kinds are on that latest date, a `price X` line is
used, and of several lines of one kind on one date, the last in the
file. Work in decimal, not binary floating point. Each converted total
is rounded to two decimals, halves away from zero, before the totals are
added. If a currency has no such price, the command prints
`no price for X in CUR` for the first such currency in byte order, and
exits 1.

Any other use of the command prints this line on standard output and
exits 2:

    usage: accounts.py check FILE | balance FILE [--at DATE] [--in CUR]
