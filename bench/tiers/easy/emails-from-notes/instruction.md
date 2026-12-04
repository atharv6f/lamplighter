The `notes/` folder and its subfolders hold notes that mention people's
email addresses, such as `ana.lee@example.com`. Write `emails.txt` with
every address that appears in any note, each one once: in lowercase, one
per line, sorted by byte value as `LC_ALL=C sort` sorts. Two addresses that
differ only in case are the same address.

An address can sit in angle brackets, quotes, parentheses or a `mailto:`
link. A full stop or comma straight after an address ends the sentence,
not the address. An @ with a space or nothing but a name around it, such
as `@dana` or `12 @ 4.50`, is not an address.
