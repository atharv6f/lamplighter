`mailkit/` is this project's fork of Python's `email` package, about ten
thousand lines, and `ISSUE.md` is a feature request against it. Implement
the feature in `mailkit/` exactly as the request describes, keeping
everything else mailkit does as it is.

The check reads and writes many messages with mailkit's default and SMTP
policies and with other line lengths, using Python's standard library
only.
