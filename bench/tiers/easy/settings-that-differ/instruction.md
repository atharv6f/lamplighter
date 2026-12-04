`laptop.json` and `desktop.json` hold the settings of two machines that
behave differently. The files list their settings in another order and
write some values another way, such as `1.5` and `1.50`, or `é` and
`\u00e9`. Values that are the same once the JSON is read are the same.
Exactly one setting has a different value.

Write `difference.json`, a JSON object with three keys: `setting`, the
setting's path with a dot between its keys, such as `editor.font_size`;
`laptop`, its value in `laptop.json`; and `desktop`, its value in
`desktop.json`. Each value is written as a JSON value, not as a string of
its text.
