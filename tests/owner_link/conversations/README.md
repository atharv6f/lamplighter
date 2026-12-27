# Recorded conversations

Each `.jsonl` file holds one connection to the fake service's side of the owner link. The fake runs behind the service's own socket server. The app's tests replay these files to check their encoder and decoder against the real wire. `tests/owner_link/record.py` writes them, and a test checks that each file is still exactly what the fake answers today.

```
uv run python -m tests.owner_link.record
```

## Line format

There is one JSON object per line, in the order the lines crossed the socket:

```json
{"from": "client", "line": {"jsonrpc": "2.0", "id": 1, "method": "link.hello", "params": {}}}
{"from": "service", "line": {"jsonrpc": "2.0", "id": 1, "result": {}}}
```

(Illustration only: the real params and results are longer.)

| Key | Value |
|---|---|
| `from` | Who sent the line: `client` or `service` |
| `line` | The JSON-RPC 2.0 message, exactly as it crossed the socket, parsed |

- A `client` line is a request. It has an `id` and a `method`.
- A `service` line is the answer to a request, with the same `id` and either a `result` or an `error`.
- The service's own notifications from a watch will be `service` lines with a `method` and no `id`. That is why a line names its sender and is not read from its keys.
- A conversation that the service ends stops at the service's last line.

## Steps of the world

Some laws need the world to change in the middle of a conversation, for example when the phone's channel stops. Such a step will be a line of its own:

```json
{"from": "world", "step": "phone_stopped", "args": {"problem": "The channel refused the token."}}
```

(Illustration only: no recorded file has a world step yet.)

| Key | Value |
|---|---|
| `step` | The name of the world's method in `tests/owner_link/links.py`, `World` |
| `args` | Its arguments, by name |

A replay that plays the service's side applies the step to its world before the next line. A replay that only checks a decoder passes over it.
