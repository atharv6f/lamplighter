`app.yaml` holds an app's settings in its old format, and `MIGRATION.md`
says how they change for the new one. Write `app.toml`, the same settings
moved by every rule of the note, in TOML: each section a table and each
list an array, with strings, integers, decimals and booleans as their own
TOML types. In `app.yaml`, text after a `#` that is outside quotes is a
comment, not part of a value.

Also write `dropped.txt` with the settings the note says are gone, one per
line as the note names them, such as `server.legacy_mode`, sorted.
