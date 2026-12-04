# Structured List-* headers

Mailing lists add the headers of RFC 2369: `List-Help`, `List-Unsubscribe`,
`List-Subscribe`, `List-Post`, `List-Owner` and `List-Archive`. With
`mailkit.policy.default` they come back today as plain text, and every
caller parses them again, mostly wrongly. Please give them a structured
header class, as `To` and `Content-Type` have.

## Reading

`mailkit.headerregistry` should offer `ListHeader`, the class of all six
headers, and `ListPostHeader`, a subclass of it for `List-Post`. With the
default policy, `msg["List-Unsubscribe"]` and the like are instances of
them, and so are the values `msg.get_all()` returns. `str()` of one is its
value as it is now.

A value is a list of items separated by commas. Within an item:

- white space is ignored;
- a comment is ignored: it starts with `(` and ends with the `)` that
  matches it, as comments nest, and inside one a backslash makes the next
  character an ordinary one. Commas inside a comment belong to it, and a
  comment that is never closed runs to the end of the value;
- a URL is written between `<` and the next `>`, and every white space
  character inside the brackets is removed from it. Commas and
  parentheses inside the brackets belong to the URL.

`urls` is a tuple of the items' URLs, in order. An item that holds nothing
but white space and comments is skipped silently. Any other item that is
not exactly one non-empty URL is skipped, and an
`mailkit.errors.InvalidHeaderDefect` for it is added to the header's
`defects`, one per such item: an item with no URL, with two, with `<>`,
with any other text outside the brackets and comments, with a `<` that is
never closed, or with a comment that is never closed.

A `ListPostHeader` also has `posting_allowed`. It is `False` when the whole
value, less white space and comments, is the word `NO` in any case; then
`urls` is empty and there is no defect. Otherwise it is `True`, and the
value is read as above, so `NO` as one item among others is a defect.

## Writing

A header can be set from a list or tuple of URLs, as in
`msg["List-Archive"] = ["https://lists.example.invalid/dev/", "mailto:archive@example.invalid"]`,
which gives the value `<https://lists.example.invalid/dev/>, <mailto:archive@example.invalid>`.
For `List-Post`, an empty list gives the value `NO`. For the others an empty
list raises `ValueError`. A string is read as above.

When the header is written out folded, as `msg.as_string()` does for a
header set by the program or for a long one, it is written in plain form:
`Name: ` and then each URL in angle brackets, separated by `, `, or `NO`
for a `List-Post` that does not allow posting. Comments and skipped items
are left out. The items fill each line in turn: an item goes on the
current line if, with the `, ` before it, the line stays within the
policy's `max_line_length`. Otherwise the line ends with the comma and the
item starts a new line, after one space. An item too long for any line is
put on a line of its own. Every line ends with the policy's `linesep`.
