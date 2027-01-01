"""The first three checks of a connector's mapping file, on made-up files."""

import hashlib
from pathlib import Path

import pytest

from lamplighter.app.connector_file import (
    FileLimits,
    MappedRow,
    MappingFile,
    mapping_path,
    read_mapping,
)
from lamplighter.ports import (
    ConfirmRule,
    ConnectorSet,
    HttpServer,
    LookUp,
    NoSignIn,
    OAuthSignIn,
    SendRule,
    StaticSignIn,
    StdioServer,
    UndoRule,
)

URL = "https://mcp.example.invalid/mcp"
HTTP_FILE = f"""
v = 1

[server]
transport = "http"
url = "{URL}"

[server.sign_in]
kind = "oauth"
issuer = "https://auth.example.invalid"
authorization_endpoint = "https://auth.example.invalid/authorize"
token_endpoint = "https://auth.example.invalid/token"
resource = "{URL}"
scopes = ["notes.read", "notes.write"]
client = "typed"
client_secret = true
redirect_port = 0
extra_authorization = {{ prompt = "consent" }}

[[set]]
name = "notes"
about = "Read your notes, and add ones that nobody else sees."

[[tool]]
name = "list_notes"
class = "read"
seen_by_others = false

[[tool]]
name = "add_note"
server_tool = "create_note"
class = "compensable"
fixed = {{ folder = "inbox" }}
drop = ["share_with"]
target = ["title"]
output_cap = 2000
undo = {{ tool = "delete_note", from_result = {{ id = "/id" }}, note = "Made-up." }}
"""


def limits(tmp_path: Path) -> FileLimits:
    return FileLimits(
        output_cap_chars=30_000,
        bench_python=str(tmp_path / "python"),
        bench_server=str(tmp_path / "fake_server.py"),
    )


def program(tmp_path: Path) -> Path:
    path = tmp_path / "made-up-server"
    path.write_bytes(b"made-up program")
    return path


def stdio_file(tmp_path: Path, sign_in: str = 'kind = "static"') -> str:
    path = program(tmp_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    token = "" if "none" in sign_in else 'token_env = "MADE_UP_TOKEN"'
    return f"""
v = 1

[server]
transport = "stdio"
command = ["{path}", "--made-up"]
command_sha256 = "{digest}"
{token}
env = {{ MADE_UP_MODE = "quiet" }}
timeout_seconds = 30

[server.sign_in]
{sign_in}

[[tool]]
name = "search"
class = "read"
"""


def read(text: str, tmp_path: Path, server: str = "notes") -> MappingFile | str:
    return read_mapping(server, text.encode(), limits(tmp_path))


def test_an_http_file_gives_its_server_its_sign_in_its_sets_and_its_rows(
    tmp_path: Path,
) -> None:
    found = read(HTTP_FILE, tmp_path)
    assert found == MappingFile(
        server="notes",
        service="notes",
        transport=HttpServer("http", URL),
        sign_in=OAuthSignIn(
            kind="oauth",
            issuer="https://auth.example.invalid",
            authorization_endpoint="https://auth.example.invalid/authorize",
            token_endpoint="https://auth.example.invalid/token",
            revocation_endpoint=None,
            registration_endpoint=None,
            resource=URL,
            scopes=("notes.read", "notes.write"),
            client="typed",
            client_secret=True,
            redirect_port=0,
            redirect_host="127.0.0.1",
            extra_authorization={"prompt": "consent"},
        ),
        timeout_seconds=120,
        sets=(
            ConnectorSet(
                "notes", "Read your notes, and add ones that nobody else sees."
            ),
        ),
        rows=(
            MappedRow(
                model_name="notes__list_notes",
                server_tool="list_notes",
                set_name="notes",
                action_class="read",
                seen_by_others=False,
                fixed={},
                drop=(),
                output_cap=30_000,
                target=(),
                most_items={},
                undo=None,
                sends=None,
            ),
            MappedRow(
                model_name="notes__add_note",
                server_tool="create_note",
                set_name="notes",
                action_class="compensable",
                seen_by_others=True,
                fixed={"folder": "inbox"},
                drop=("share_with",),
                output_cap=2_000,
                target=("title",),
                most_items={},
                undo=UndoRule("delete_note", {}, {}, {"id": "/id"}, {}, "Made-up."),
                sends=None,
            ),
        ),
        confirm=None,
    )


def test_a_stdio_file_gives_its_program_its_variables_and_a_default_set(
    tmp_path: Path,
) -> None:
    found = read(stdio_file(tmp_path), tmp_path, server="github")
    assert isinstance(found, MappingFile)
    path = str(tmp_path / "made-up-server")
    digest = hashlib.sha256(b"made-up program").hexdigest()
    assert found.transport == StdioServer(
        "stdio",
        (path, "--made-up"),
        digest,
        "MADE_UP_TOKEN",
        {"MADE_UP_MODE": "quiet"},
    )
    assert found.sign_in == StaticSignIn("static")
    assert found.timeout_seconds == 30
    assert found.sets == (ConnectorSet("github", "Tools of github."),)
    assert found.rows[0].model_name == "github__search"
    assert found.rows[0].set_name == "github"


def test_a_set_of_its_own_name_is_the_servers_and_any_other_is_dotted(
    tmp_path: Path,
) -> None:
    text = HTTP_FILE.replace('name = "notes"', 'name = "write"').replace(
        'class = "compensable"', 'class = "compensable"\nset = "write"'
    )
    found = read(text, tmp_path)
    assert isinstance(found, MappingFile)
    assert [s.full_name for s in found.sets] == ["notes", "notes.write"]
    assert found.sets[0].about == "Tools of notes."
    assert [row.set_name for row in found.rows] == ["notes", "notes.write"]


def test_the_bench_s_made_up_server_may_have_no_sign_in(tmp_path: Path) -> None:
    bench = limits(tmp_path)
    text = stdio_file(tmp_path, 'kind = "none"').replace(
        f'command = ["{tmp_path / "made-up-server"}", "--made-up"]',
        f'command = ["{bench.bench_python}", "{bench.bench_server}"]',
    )
    Path(bench.bench_python).write_bytes(b"made-up python")
    found = read_mapping("fake", text.encode(), bench)
    assert isinstance(found, MappingFile)
    assert found.sign_in == NoSignIn("none")


def refused(text: str, tmp_path: Path) -> str:
    found = read(text, tmp_path)
    assert isinstance(found, str), found
    return found


def changed(old: str, new: str) -> str:
    assert HTTP_FILE.count(old) == 1, old
    return HTTP_FILE.replace(old, new)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("v = [", "the file: it is not TOML (TOMLDecodeError)"),
        (HTTP_FILE.replace("v = 1", "v = 2"), "v: must be 1"),
        (HTTP_FILE.replace("v = 1", "v = true"), "v: must be 1"),
        (
            HTTP_FILE.replace("v = 1", "v = 1\nextra = 1"),
            "the file: extra is not a key of this table",
        ),
        (
            changed('transport = "http"', 'transport = "http"\nport = 1'),
            "server: port is not a key of this table",
        ),
        (
            changed('client = "typed"', 'client = "typed"\nclient_id = "x"'),
            "server.sign_in: client_id is not a key of this table",
        ),
        (
            changed('about = "Read', 'abuot = "x"\nabout = "Read'),
            "set 1: abuot is not a key of this table",
        ),
        (
            changed("seen_by_others = false", "seen_by_other = false"),
            "tool 1: seen_by_other is not a key of this table",
        ),
        (
            changed('note = "Made-up."', 'notes = "Made-up."'),
            "tool 2.undo: notes is not a key of this table",
        ),
    ],
    ids=[
        "not toml",
        "another version",
        "a version that is not a number",
        "a key at the top",
        "a key of the server",
        "a key of the sign-in",
        "a key of a set",
        "a key of a row",
        "a key of an undo",
    ],
)
def test_the_toml_its_version_and_every_key_are_checked_first(
    tmp_path: Path, text: str, line: str
) -> None:
    assert refused(text, tmp_path) == f"connectors/notes.toml: {line}."


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (
            'transport = "http"',
            'transport = "ftp"',
            "server.transport: must be stdio or http",
        ),
        (
            f'url = "{URL}"',
            'url = "http://mcp.example.invalid/mcp"',
            "server.url: must be an https URL with no user, query or fragment",
        ),
        (
            f'url = "{URL}"',
            'url = "https://me@mcp.example.invalid/mcp"',
            "server.url: must be an https URL with no user, query or fragment",
        ),
        (
            f'url = "{URL}"',
            f'url = "{URL}?"',
            "server.url: must be an https URL with no user, query or fragment",
        ),
        (
            f'url = "{URL}"',
            f'url = "{URL}#top"',
            "server.url: must be an https URL with no user, query or fragment",
        ),
        (
            f'url = "{URL}"',
            'url = "https:///mcp"',
            "server.url: must be an https URL with no user, query or fragment",
        ),
        (
            f'url = "{URL}"',
            f'url = "{URL}"\ncommand = ["/bin/x"]',
            "server.command: is for transport stdio only",
        ),
        (
            f'url = "{URL}"',
            f'url = "{URL}"\ntimeout_seconds = 0',
            "server.timeout_seconds: must be a whole number from 1 to 600",
        ),
        (
            f'url = "{URL}"',
            f'url = "{URL}"\ntimeout_seconds = 601',
            "server.timeout_seconds: must be a whole number from 1 to 600",
        ),
        (
            'kind = "oauth"',
            'kind = "password"',
            "server.sign_in.kind: must be oauth, static or none",
        ),
        (
            'kind = "oauth"',
            'kind = "static"',
            "server.sign_in.authorization_endpoint: is for kind oauth only",
        ),
        (
            'kind = "oauth"',
            'kind = "oauth"\nexpires = true',
            "server.sign_in.expires: is for kind static only",
        ),
        (
            'issuer = "https://auth.example.invalid"\n',
            "",
            "server.sign_in.issuer: is missing",
        ),
        (
            'token_endpoint = "https://auth.example.invalid/token"',
            'token_endpoint = "http://auth.example.invalid/token"',
            "server.sign_in.token_endpoint: must be an https URL with no user, query"
            " or fragment",
        ),
        (
            f'resource = "{URL}"',
            'resource = "https://elsewhere.example.invalid/mcp"',
            "server.sign_in.resource: must be the server's url",
        ),
        (
            'scopes = ["notes.read", "notes.write"]',
            "scopes = []",
            "server.sign_in.scopes: must hold 1 to up to 32",
        ),
        (
            'scopes = ["notes.read", "notes.write"]',
            'scopes = ["notes.read notes.write"]',
            "server.sign_in.scopes: a scope holds no space",
        ),
        (
            'client = "typed"',
            'client = "dynamic"',
            "server.sign_in.registration_endpoint: goes with client dynamic",
        ),
        (
            'client = "typed"',
            'client = "typed"\nregistration_endpoint = "https://auth.example.invalid/register"',
            "server.sign_in.registration_endpoint: goes with client dynamic",
        ),
        (
            'client = "typed"\nclient_secret = true',
            'client = "dynamic"\nclient_secret = true\nregistration_endpoint = "https://auth.example.invalid/register"',
            "server.sign_in.client_secret: is for client typed only",
        ),
        (
            "redirect_port = 0",
            "redirect_port = 80",
            "server.sign_in.redirect_port: must be 0, or 1024 to 65535",
        ),
        (
            "redirect_port = 0",
            'redirect_port = 0\nredirect_host = "0.0.0.0"',
            "server.sign_in.redirect_host: must be 127.0.0.1 or localhost",
        ),
        (
            'extra_authorization = { prompt = "consent" }',
            'extra_authorization = { state = "made-up" }',
            "server.sign_in.extra_authorization: state is set by the sign-in",
        ),
        (
            'extra_authorization = { prompt = "consent" }',
            "extra_authorization = { prompt = 1 }",
            "server.sign_in.extra_authorization.prompt: must be a text",
        ),
    ],
)
def test_an_http_server_and_its_sign_in_are_checked_by_their_tables(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    assert refused(changed(old, new), tmp_path) == f"connectors/notes.toml: {line}."


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (
            'command = ["',
            'command = ["relative/',
            "server.command: its first text must be the path of a file",
        ),
        ("--made-up", "", "server.command: must be a list of texts"),
        (
            'command_sha256 = "',
            'command_sha256 = "A',
            "server.command_sha256: must be a SHA-256 in lowercase hex",
        ),
        (
            'token_env = "MADE_UP_TOKEN"',
            'token_env = "HOME"',
            "server.token_env: must be a variable the launcher leaves",
        ),
        ('token_env = "MADE_UP_TOKEN"', "", "server.token_env: is missing"),
        (
            'MADE_UP_MODE = "quiet"',
            'PATH = "/tmp"',
            "server.env: PATH is not a variable it may set",
        ),
        (
            'MADE_UP_MODE = "quiet"',
            'MADE_UP_TOKEN = "x"',
            "server.env: MADE_UP_TOKEN is not a variable it may set",
        ),
        (
            'MADE_UP_MODE = "quiet"',
            "MADE_UP_MODE = 1",
            "server.env.MADE_UP_MODE: must be a text",
        ),
        (
            'kind = "static"',
            'kind = "oauth"',
            "server.sign_in.kind: a local server takes static or none",
        ),
        (
            'kind = "static"',
            'kind = "none"',
            "server.token_env: a server with no sign-in has no token",
        ),
        (
            'kind = "static"',
            'kind = "static"\nexpires = "yes"',
            "server.sign_in.expires: must be true or false",
        ),
        (
            'transport = "stdio"',
            'transport = "stdio"\nurl = "https://x.example.invalid"',
            "server.url: is for transport http only",
        ),
    ],
)
def test_a_local_server_and_its_sign_in_are_checked_by_their_tables(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    text = stdio_file(tmp_path)
    assert text.count(old) == 1, old
    assert (
        refused(text.replace(old, new), tmp_path) == f"connectors/notes.toml: {line}."
    )


def test_no_sign_in_is_refused_for_any_program_but_the_bench_s_server(
    tmp_path: Path,
) -> None:
    text = stdio_file(tmp_path, 'kind = "none"')
    assert refused(text, tmp_path) == (
        "connectors/notes.toml: server.sign_in.kind: none is for the bench's"
        " servers only."
    )


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (
            'name = "list_notes"',
            'name = "List"',
            "tool 1.name: must be a-z, 0-9 and _, with no __",
        ),
        (
            'name = "list_notes"',
            'name = "list__notes"',
            "tool 1.name: must be a-z, 0-9 and _, with no __",
        ),
        (
            'name = "list_notes"',
            'name = "add_note"',
            "tool 2: the name of notes__add_note is taken",
        ),
        (
            'class = "read"',
            'class = "write"',
            "tool list_notes.class: must be one of read, reversible_write,"
            " compensable, irreversible, external_message",
        ),
        (
            "seen_by_others = false",
            'seen_by_others = "no"',
            "tool list_notes.seen_by_others: must be true or false",
        ),
        (
            'server_tool = "create_note"',
            'server_tool = ""',
            "tool add_note.server_tool: must be a tool's name",
        ),
        (
            'drop = ["share_with"]',
            'drop = ["folder"]',
            "tool add_note: folder is both fixed and dropped",
        ),
        (
            'drop = ["share_with"]',
            'drop = ["share_with", "share_with"]',
            "tool add_note.drop: names an argument twice",
        ),
        (
            'target = ["title"]',
            'target = ["folder"]',
            "tool add_note.target: folder is fixed or dropped",
        ),
        (
            'target = ["title"]',
            'target = ["a", "b", "c", "d", "e"]',
            "tool add_note.target: must hold 0 to up to 4",
        ),
        (
            "output_cap = 2000",
            "output_cap = 999",
            "tool add_note.output_cap: must be a whole number from 1000 to 30000",
        ),
        (
            "output_cap = 2000",
            "output_cap = 30001",
            "tool add_note.output_cap: must be a whole number from 1000 to 30000",
        ),
        (
            'fixed = { folder = "inbox" }',
            "fixed = { folder = 2026-11-29 }",
            "tool add_note.fixed.folder: must be a value JSON can hold",
        ),
        (
            'target = ["title"]',
            'target = ["title"]\nnamed_by = 7',
            "tool add_note.named_by: must be a tool's name",
        ),
        (
            'target = ["title"]',
            'named_by = "board_name"',
            "tool add_note.named_by: needs a target of one argument",
        ),
        (
            'class = "compensable"',
            'class = "irreversible"',
            "tool add_note.undo: is for class compensable only",
        ),
        (
            'undo = { tool = "delete_note", from_result = { id = "/id" },'
            ' note = "Made-up." }',
            "",
            "tool add_note.undo: is needed for class compensable",
        ),
        (
            'tool = "delete_note"',
            'tool = ""',
            "tool add_note.undo.tool: must be a tool's name",
        ),
        (
            'id = "/id"',
            'id = "id"',
            "tool add_note.undo.from_result.id: must be a JSON Pointer",
        ),
        (
            'id = "/id"',
            'id = "/a~2"',
            "tool add_note.undo.from_result.id: must be a JSON Pointer",
        ),
        (
            'from_result = { id = "/id" }',
            'from_result = { id = "/id" }, fixed = { id = 1 }',
            "tool add_note.undo: an argument is given two ways",
        ),
        (
            'note = "Made-up."',
            'note = ""',
            "tool add_note.undo.note: must be a text of 1 to 200 characters",
        ),
        (
            "output_cap = 2000",
            "output_cap = 2000\nmost_items = { tags = 0 }",
            "tool add_note.most_items.tags: must be a whole number from 1 to 10000",
        ),
        (
            "output_cap = 2000",
            'output_cap = 2000\nmost_items = { tags = "20" }',
            "tool add_note.most_items.tags: must be a whole number from 1 to 10000",
        ),
        (
            "output_cap = 2000",
            "output_cap = 2000\nmost_items = { share_with = 5 }",
            "tool add_note.most_items: share_with is fixed or dropped",
        ),
        (
            "output_cap = 2000",
            "output_cap = 2000\nmost_items = { folder = 5 }",
            "tool add_note.most_items: folder is fixed or dropped",
        ),
        (
            "output_cap = 2000",
            "output_cap = 2000\nmost_items = { tags = 10001 }",
            "tool add_note.most_items.tags: must be a whole number from 1 to 10000",
        ),
        (
            'from_result = { id = "/id" }',
            'from_result_items = { id = ["/pages"] }',
            "tool add_note.undo.from_result_items.id: must be two JSON Pointers",
        ),
        (
            'from_result = { id = "/id" }',
            'from_result_items = { id = ["/pages", "id"] }',
            "tool add_note.undo.from_result_items.id: must be two JSON Pointers",
        ),
        (
            'from_result = { id = "/id" }',
            'from_result_items = { id = "/pages" }',
            "tool add_note.undo.from_result_items.id: must be two JSON Pointers",
        ),
        (
            'from_result = { id = "/id" }',
            'from_result = { id = "/id" }, from_result_items = { id = ["/a", "/b"] }',
            "tool add_note.undo: an argument is given two ways",
        ),
        (
            'class = "compensable"',
            'class = "compensable"\nset = "other"',
            "the file: no [[set]] is named for notes.other",
        ),
        (
            'class = "compensable"',
            'class = "compensable"\nset = "Bad"',
            "tool add_note.set: must be the name of a set",
        ),
        (
            'about = "Read your notes, and add ones that nobody else sees."',
            f'about = "{"x" * 121}"',
            "set notes.about: must be a text of 1 to 120 characters",
        ),
    ],
)
def test_the_sets_and_the_rows_are_checked_by_their_tables(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    assert refused(changed(old, new), tmp_path) == f"connectors/notes.toml: {line}."


SENDS = """
[tool.sends]
to = "title"
texts = ["body"]
look_up = "list_notes"
query = "words"
name_line = "Name:"
place_line = "ID:"
"""


def test_a_tool_may_say_how_a_job_sends_with_it(tmp_path: Path) -> None:
    found = read(HTTP_FILE + SENDS, tmp_path)
    assert isinstance(found, MappingFile), found
    assert found.rows[0].sends is None
    assert found.rows[1].sends == SendRule(
        "title", ("body",), LookUp("notes__list_notes", "words", "Name:", "ID:")
    )


def test_a_place_with_no_other_name_has_no_look_up(tmp_path: Path) -> None:
    alone = SENDS[: SENDS.index("look_up")]
    found = read(HTTP_FILE + alone, tmp_path)
    assert isinstance(found, MappingFile), found
    assert found.rows[1].sends == SendRule("title", ("body",), None)


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (SENDS, SENDS + "more = 1\n", "tool 2.sends: more is not a key of this table"),
        ('texts = ["body"]\n', "", "tool add_note.sends.texts: must name what is said"),
        ('query = "words"\n', "", "tool add_note.sends.query: must be a text on a"),
        (
            'to = "title"',
            'to = "body"',
            "tool add_note.sends.to: must be the tool's one target",
        ),
        (
            'look_up = "list_notes"',
            'look_up = "add_note"',
            "tool add_note.sends.look_up: must be the name of a read of this file",
        ),
        ('class = "compensable"', 'class = "read"', "tool add_note.sends: a read"),
    ],
)
def test_how_a_job_sends_is_checked_by_its_table(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    text = HTTP_FILE + SENDS
    assert old in text
    if "class" in old:
        text = text.replace(text[text.index("undo = {") :].splitlines()[0], "")
    found = read(text.replace(old, new), tmp_path)
    assert isinstance(found, str) and line in found, found


def test_a_model_name_is_at_most_64_characters(tmp_path: Path) -> None:
    server = "a" * 16
    text = HTTP_FILE.replace('name = "list_notes"', f'name = "{"b" * 47}"')
    assert read(text, tmp_path, server=server) == (
        f"connectors/{server}.toml: tool {'b' * 47}: {server}__{'b' * 47} is over 64"
        " characters."
    )
    shorter = HTTP_FILE.replace('name = "list_notes"', f'name = "{"b" * 46}"')
    # The set is the server's own only under its own name.
    shorter = shorter.replace('name = "notes"', f'name = "{server}"')
    assert isinstance(read(shorter, tmp_path, server=server), MappingFile)


def test_the_server_s_own_set_needs_no_set_table(tmp_path: Path) -> None:
    text = HTTP_FILE.replace(
        '[[set]]\nname = "notes"\nabout = "Read your notes, and add ones that nobody'
        ' else sees."\n',
        "",
    )
    found = read(text, tmp_path)
    assert isinstance(found, MappingFile)
    assert found.sets == (ConnectorSet("notes", "Tools of notes."),)


def test_a_set_no_row_is_in_is_refused(tmp_path: Path) -> None:
    text = HTTP_FILE.replace(
        "[[tool]]", '[[set]]\nname = "spare"\nabout = "Nothing."\n\n[[tool]]', 1
    )
    assert refused(text, tmp_path) == (
        "connectors/notes.toml: set notes.spare: no tool is in it."
    )


def test_a_set_named_twice_is_refused(tmp_path: Path) -> None:
    text = HTTP_FILE.replace(
        "[[tool]]", '[[set]]\nname = "notes"\nabout = "Again."\n\n[[tool]]', 1
    )
    assert (
        refused(text, tmp_path) == "connectors/notes.toml: set notes: is named twice."
    )


def test_a_file_with_no_row_is_refused(tmp_path: Path) -> None:
    text = HTTP_FILE[: HTTP_FILE.index("[[set]]")]
    assert (
        refused(text, tmp_path)
        == "connectors/notes.toml: the file: it has no [[tool]]."
    )


@pytest.mark.parametrize("server", ["Notes", "no_tes", "a" * 17, "1notes", ""])
def test_a_server_s_name_is_a_to_z_and_digits_up_to_16(
    tmp_path: Path, server: str
) -> None:
    found = read(HTTP_FILE, tmp_path, server=server)
    assert found == (
        f"connectors/{server}.toml: the file's name: a server's name is a-z and"
        " 0-9, up to 16."
    )


def test_the_file_of_a_server_is_in_your_own_folder() -> None:
    assert mapping_path("/made-up/own", "notes") == Path(
        "/made-up/own/connectors/notes.toml"
    )


def test_a_program_named_by_a_relative_path_is_refused_though_it_is_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = stdio_file(tmp_path).replace(
        f'"{tmp_path / "made-up-server"}"', '"made-up-server"'
    )
    monkeypatch.chdir(tmp_path)
    assert refused(text, tmp_path) == (
        "connectors/notes.toml: server.command: its first text must be the path of"
        " a file."
    )


SIGN_IN_TABLE = HTTP_FILE[
    HTTP_FILE.index('kind = "oauth"') : HTTP_FILE.index("\n\n[[set]]")
]


def test_no_sign_in_is_refused_for_a_server_over_http(tmp_path: Path) -> None:
    text = changed(SIGN_IN_TABLE, 'kind = "none"')
    assert refused(text, tmp_path) == (
        "connectors/notes.toml: server.sign_in.kind: none is for the bench's"
        " servers only."
    )


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (
            'extra_authorization = { prompt = "consent" }',
            "extra_authorization = { "
            + ", ".join(f'made_up_{n} = "x"' for n in range(9))
            + " }",
            "server.sign_in.extra_authorization: holds at most 8 parameters",
        ),
        (
            'extra_authorization = { prompt = "consent" }',
            'extra_authorization = { "" = "x" }',
            "server.sign_in.extra_authorization: an empty name is set by the sign-in",
        ),
        (
            f'url = "{URL}"',
            'url = "https://[made-up"',
            "server.url: must be an https URL with no user, query or fragment",
        ),
        (
            'token_endpoint = "https://auth.example.invalid/token"',
            'token_endpoint = "https://[zz]/token"',
            "server.sign_in.token_endpoint: must be an https URL with no user, query"
            " or fragment",
        ),
        (
            'fixed = { folder = "inbox" }',
            "fixed = { folder = nan }",
            "tool add_note.fixed.folder: must be a value JSON can hold",
        ),
        (
            'fixed = { folder = "inbox" }',
            "fixed = { folder = [1, -inf] }",
            "tool add_note.fixed.folder: must be a value JSON can hold",
        ),
        (
            'fixed = { folder = "inbox" }',
            "fixed = { folder = 1e400 }",
            "tool add_note.fixed.folder: must be a value JSON can hold",
        ),
        (
            "v = 1",
            'v = 1\n"made\\nup" = 1',
            "the file: made\\nup is not a key of this table",
        ),
    ],
    ids=[
        "nine parameters",
        "an empty parameter name",
        "a bracket with no address",
        "an endpoint with a bracket that is not an address",
        "a fixed nan",
        "a fixed infinity in a list",
        "a fixed number too large for a float",
        "a key with a line break",
    ],
)
def test_values_no_later_step_could_use_are_refused_with_one_line(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    found = refused(changed(old, new), tmp_path)
    assert found == f"connectors/notes.toml: {line}."
    assert "\n" not in found


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (
            '"--made-up"]',
            '"--made\\u0000up"]',
            "server.command: a program's arguments hold no NUL",
        ),
        (
            'MADE_UP_MODE = "quiet"',
            'MADE_UP_MODE = "qu\\u0000iet"',
            "server.env.MADE_UP_MODE: must be a text",
        ),
    ],
    ids=["a NUL in an argument", "a NUL in a variable"],
)
def test_a_local_server_s_texts_hold_no_nul(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    text = stdio_file(tmp_path)
    assert text.count(old) == 1, old
    found = refused(text.replace(old, new), tmp_path)
    assert found == f"connectors/notes.toml: {line}."


@pytest.mark.parametrize(
    ("depth", "line"),
    [
        (33, "the file: it nests more than 32 deep"),
        (100_000, "the file: it nests too deep to read"),
    ],
    ids=["past the bound", "past Python's stack"],
)
def test_a_file_nested_too_deep_is_refused(
    tmp_path: Path, depth: int, line: str
) -> None:
    # The top table is one deep, so this list makes the file one deeper.
    nested = "[" * (depth - 1) + "]" * (depth - 1)
    text = HTTP_FILE.replace("v = 1", f"v = 1\nmade_up = {nested}")
    assert refused(text, tmp_path) == f"connectors/notes.toml: {line}."


def test_a_file_nested_to_the_bound_is_read_past_its_first_check(
    tmp_path: Path,
) -> None:
    nested = "[" * 31 + "]" * 31
    text = HTTP_FILE.replace("v = 1", f"v = 1\nmade_up = {nested}")
    # The unknown key is the next check, so the depth itself passed.
    assert refused(text, tmp_path) == (
        "connectors/notes.toml: the file: made_up is not a key of this table."
    )


def test_an_undo_may_gather_a_value_from_each_item_of_a_result_list(
    tmp_path: Path,
) -> None:
    text = changed(
        'from_result = { id = "/id" }',
        'from_result_items = { ids = ["/pages", "/id"] }',
    )
    found = read(text, tmp_path)
    assert isinstance(found, MappingFile), found
    undo = found.rows[1].undo
    assert undo is not None
    assert (undo.from_result, undo.from_result_items) == (
        {},
        {"ids": ("/pages", "/id")},
    )


def test_a_row_may_bound_a_list_argument(tmp_path: Path) -> None:
    found = read(
        changed("output_cap = 2000", "output_cap = 2000\nmost_items = { tags = 20 }"),
        tmp_path,
    )
    assert isinstance(found, MappingFile), found
    assert found.rows[1].most_items == {"tags": 20}


CONFIRM = '\n[server.confirm]\nfield = "made_up_choice"\nyes = "MADE_UP_ONCE"\n'


def with_confirm(table: str = CONFIRM) -> str:
    return changed("\n[server.sign_in]", f"{table}\n[server.sign_in]")


def test_a_server_may_say_how_your_yes_answers_its_question(tmp_path: Path) -> None:
    found = read(with_confirm(), tmp_path)
    assert isinstance(found, MappingFile), found
    assert found.confirm == ConfirmRule(field="made_up_choice", yes="MADE_UP_ONCE")


REFUSED = "must be 1 to 64 printable ASCII characters, with no space at either end"
REFUSED_YES = f"server.confirm.yes: {REFUSED}"
REFUSED_FIELD = f"server.confirm.field: {REFUSED}"


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        (
            'yes = "MADE_UP_ONCE"\n',
            "",
            REFUSED_YES,
        ),
        ('"MADE_UP_ONCE"', '" MADE_UP"', REFUSED_YES),
        ('"MADE_UP_ONCE"', '"MADE_UP "', REFUSED_YES),
        ('"MADE_UP_ONCE"', '""', REFUSED_YES),
        ('"MADE_UP_ONCE"', '"MADE_UP\\tONCE"', REFUSED_YES),
        (
            '"made_up_choice"',
            f'"{"x" * 65}"',
            REFUSED_FIELD,
        ),
        (
            '"made_up_choice"',
            '"made_up_\u00e9"',
            REFUSED_FIELD,
        ),
        (
            '"made_up_choice"',
            "7",
            REFUSED_FIELD,
        ),
        (
            'yes = "MADE_UP_ONCE"',
            'yes = "MADE_UP_ONCE"\nno = "MADE_UP_NEVER"',
            "server.confirm: no is not a key of this table",
        ),
    ],
)
def test_the_confirm_table_is_checked_by_its_keys_and_values(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    text = with_confirm(CONFIRM.replace(old, new))
    assert read(text, tmp_path) == f"connectors/notes.toml: {line}."


def test_a_confirm_that_is_not_a_table_is_refused(tmp_path: Path) -> None:
    text = changed('url = "', 'confirm = "yes"\nurl = "')
    assert (
        read(text, tmp_path)
        == "connectors/notes.toml: server.confirm: must be a table."
    )


def test_a_confirm_word_may_hold_a_space_inside(tmp_path: Path) -> None:
    found = read(
        with_confirm(CONFIRM.replace('"MADE_UP_ONCE"', '"Made up once"')), tmp_path
    )
    assert isinstance(found, MappingFile), found
    assert found.confirm is not None and found.confirm.yes == "Made up once"


def test_a_largest_confirm_word_is_read(tmp_path: Path) -> None:
    text = with_confirm(CONFIRM.replace('"made_up_choice"', f'"{"x" * 64}"'))
    found = read(text, tmp_path)
    assert isinstance(found, MappingFile), found
    assert found.confirm is not None and found.confirm.field == "x" * 64


SHEET_INTO = 'target = ["title"]\nsheet_into = "file"'


def test_a_tool_may_name_the_argument_that_a_sheet_s_file_goes_into(
    tmp_path: Path,
) -> None:
    found = read(HTTP_FILE.replace('target = ["title"]', SHEET_INTO), tmp_path)
    assert isinstance(found, MappingFile), found
    assert [row.sheet_into for row in found.rows] == [None, "file"]


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        ('sheet_into = "file"', "sheet_into = 3", "must be an argument's name"),
        ('sheet_into = "file"', 'sheet_into = ""', "must be an argument's name"),
        ('class = "compensable"', 'class = "read"', "a read attaches no sheet"),
    ],
)
def test_where_a_sheet_s_file_goes_is_checked(
    tmp_path: Path, old: str, new: str, line: str
) -> None:
    text = HTTP_FILE.replace('target = ["title"]', SHEET_INTO)
    assert old in text
    if "class" in old:
        text = text.replace(text[text.index("undo = {") :].splitlines()[0], "")
    assert read(text.replace(old, new), tmp_path) == (
        f"connectors/notes.toml: tool add_note.sheet_into: {line}."
    )
