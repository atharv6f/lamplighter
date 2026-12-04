`SPEC.md` describes `accounts`, a small command that checks a plain-text
journal of transactions and prints account balances, in several
currencies. Write it as `accounts.py`, a single Python file run as
`python3 accounts.py COMMAND FILE [OPTIONS]`, using Python's standard
library only.

Follow `SPEC.md` exactly, including its error messages, the order of its
output lines and how it writes amounts. The check runs `accounts.py` on
many journals, hand-made and made-up, with every command and option the
spec gives, and compares its output and exit code with what the spec
asks for.
