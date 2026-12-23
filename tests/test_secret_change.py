"""`secrets put` and `secrets remove`: one secret in or out, none of it printed."""

import io
import json
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.app.accounts import ACCOUNTS_NAME, read_accounts
from lamplighter.app.main import main
from lamplighter.app.secret_change import MOST_BYTES, PUT_NAMES, change_secret
from lamplighter.ports import Failure, Secret, SecretStore
from tests.made_up_keychain import MadeUpKeychain

# Made-up values in each secret's form. None is a real key, token or URL.
KEY = "made-up-key-4b1e9c07d2a8f6e3"
TOKEN = "123456789:made-up-bot-token-AbCdEfGhIjKlMnOp"
PING = "https://hc-ping.com/made-up-ping-0a1b2c3d"
SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


class RefusingStore:
    """A Keychain that refuses every write, as a locked one does."""

    def __init__(self) -> None:
        self.inner = FakeSecrets({})

    def get(self, name: str) -> Secret | Failure:
        return self.inner.get(name)

    def put(self, name: str, value: Secret) -> None | Failure:
        return _locked()

    def remove(self, name: str) -> None | Failure:
        return _locked()


def _locked() -> Failure:
    return Failure(
        kind="needs_user",
        effect="none",
        message="The Keychain is locked.",
        source="SecretStore/made-up",
    )


def run(
    action: str, name: str, given: bytes, store: SecretStore
) -> tuple[int, dict[str, object], str]:
    """Run the command over `store`; give its exit code, its line and its words."""
    out, err = io.StringIO(), io.StringIO()
    code = change_secret(action, name, store, io.BytesIO(given), out, err)
    lines = out.getvalue().splitlines()
    assert len(lines) == 1, lines
    return code, json.loads(lines[0]), err.getvalue()


def revealed(store: FakeSecrets, name: str) -> str:
    found = store.get(name)
    assert isinstance(found, Secret), found
    return found.reveal()


def test_a_put_saves_the_value_and_prints_only_the_name() -> None:
    store = FakeSecrets({})
    code, line, words = run("put", "anthropic", KEY.encode(), store)
    assert (code, line, words) == (0, {"ok": True, "name": "anthropic"}, "")
    assert revealed(store, "anthropic") == KEY


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_the_line_break_a_pipe_adds_is_not_part_of_the_value(ending: str) -> None:
    store = FakeSecrets({})
    code, _, _ = run("put", "telegram", f"{TOKEN}{ending}".encode(), store)
    assert code == 0
    assert revealed(store, "telegram") == TOKEN


def test_a_put_takes_the_place_of_the_value_there() -> None:
    store = FakeSecrets({"heartbeat": "https://hc-ping.com/old-made-up-ping"})
    assert run("put", "heartbeat", PING.encode(), store)[0] == 0
    assert revealed(store, "heartbeat") == PING


def test_each_of_the_names_is_taken() -> None:
    providers = ("anthropic", "openai", "google", "openrouter")
    names = (*providers, "telegram", "heartbeat")
    assert names == PUT_NAMES
    values = dict.fromkeys(providers, KEY) | {"telegram": TOKEN, "heartbeat": PING}
    store = FakeSecrets({})
    for name in PUT_NAMES:
        assert run("put", name, values[name].encode(), store)[0] == 0
    assert sorted(store.saved) == sorted(PUT_NAMES)


def test_the_old_git_token_is_taken_out_and_never_put() -> None:
    store = FakeSecrets({"github_git": "made-up-old-token-1"})
    code, line, _ = run("put", "github_git", KEY.encode(), store)
    assert (code, line["reason"]) == (1, "bad_name")
    assert run("remove", "github_git", b"", store)[0] == 0
    assert store.saved == {}


@pytest.mark.parametrize("action", ["put", "remove"])
def test_the_sign_in_to_a_chatgpt_plan_is_not_changed_here(action: str) -> None:
    store = FakeSecrets({"chatgpt": "made-up-sign-in"})
    code, line, _ = run(action, "chatgpt", KEY.encode(), store)
    assert (code, line["reason"]) == (1, "bad_name")
    assert revealed(store, "chatgpt") == "made-up-sign-in"


def test_a_name_that_is_not_a_secret_is_refused_and_nothing_saved() -> None:
    store = FakeSecrets({})
    code, line, words = run("put", "notion", KEY.encode(), store)
    assert (code, line["ok"], line["reason"]) == (1, False, "bad_name")
    assert line["message"] == (
        "That name is not one of the secrets: "
        "anthropic, openai, google, openrouter, telegram, heartbeat,"
        " or a provider's."
    )
    assert words == f"{line['message']}\n"
    assert store.saved == {}


@pytest.mark.parametrize(
    "given",
    [
        b"",
        b"\n",
        b"made-up key with a space",
        b"made-up\nkey-on-two-lines",
        b"made-up-\xff-not-text",
        b"k" * (MOST_BYTES + 1),
    ],
    ids=["empty", "a line break", "a space", "two lines", "not text", "too long"],
)
def test_a_value_that_cannot_be_a_secret_is_refused(given: bytes) -> None:
    store = FakeSecrets({})
    code, line, _ = run("put", "anthropic", given, store)
    assert (code, line["reason"]) == (1, "bad_value")
    assert store.saved == {}


def test_the_longest_value_is_taken() -> None:
    store = FakeSecrets({})
    assert run("put", "anthropic", b"k" * MOST_BYTES, store)[0] == 0


@pytest.mark.parametrize(
    ("name", "given"),
    [("telegram", "made-up-not-a-bot-token"), ("heartbeat", "https://example.com/x")],
)
def test_a_value_not_in_its_secrets_form_is_refused(name: str, given: str) -> None:
    store = FakeSecrets({})
    code, line, _ = run("put", name, given.encode(), store)
    assert (code, line["reason"]) == (1, "bad_value")
    assert (
        line["message"] == f"The value for {name} is not in the form that secret has."
    )


@pytest.mark.parametrize("given", [KEY, f"{KEY} and more", "made-up-\nsecond"])
def test_no_refusal_holds_any_part_of_the_value(given: str) -> None:
    store = FakeSecrets({})
    for name in ("anthropic", "telegram", "notion", given):
        _, line, words = run("put", name, given.encode(), store)
        for part in given.split():
            assert part not in json.dumps(line)
            assert part not in words


def test_a_keychain_that_refuses_a_put_is_said_so() -> None:
    code, line, words = run("put", "anthropic", KEY.encode(), RefusingStore())
    assert (code, line["reason"]) == (1, "keychain_refused")
    assert line["message"] == "The Keychain is locked."
    assert words == "The Keychain is locked.\n"


def test_a_remove_deletes_the_value() -> None:
    store = FakeSecrets({"anthropic": KEY, "telegram": TOKEN})
    code, line, _ = run("remove", "anthropic", b"", store)
    assert (code, line) == (0, {"ok": True, "name": "anthropic"})
    assert sorted(store.saved) == ["telegram"]


def test_a_remove_of_a_name_with_no_value_works() -> None:
    store = FakeSecrets({})
    assert run("remove", "heartbeat", b"", store)[:2] == (
        0,
        {"ok": True, "name": "heartbeat"},
    )


def test_a_remove_of_a_name_that_is_not_a_secret_is_refused() -> None:
    store = FakeSecrets({"anthropic": KEY})
    code, line, _ = run("remove", "anthropic_old", b"", store)
    assert (code, line["reason"]) == (1, "bad_name")
    assert sorted(store.saved) == ["anthropic"]


def test_a_keychain_that_refuses_a_remove_is_said_so() -> None:
    code, line, _ = run("remove", "anthropic", b"", RefusingStore())
    assert (code, line["reason"]) == (1, "keychain_refused")


# An account at another provider: its key, and where it goes.

DEEPSEEK = "https://api.deepseek.com"
OWN = "https://models.example.com/v1"


def test_a_provider_on_the_list_gets_its_key_and_its_address() -> None:
    store = FakeSecrets({})
    code, line, _ = run("put", "deepseek", KEY.encode(), store)
    assert (code, line) == (0, {"ok": True, "name": "deepseek"})
    assert revealed(store, "deepseek") == KEY
    assert read_accounts(store) == {"deepseek": DEEPSEEK}


def test_an_account_at_an_address_is_named_after_its_host() -> None:
    store = FakeSecrets({})
    run("put", "deepseek", KEY.encode(), store)
    code, line, _ = run("put-at", "https://models.example.com", KEY.encode(), store)
    assert (code, line) == (0, {"ok": True, "name": "at_models_example_com"})
    assert read_accounts(store) == {
        "deepseek": DEEPSEEK,
        "at_models_example_com": OWN,
    }
    # Its key can be changed by its name from then on, and it stays where it is.
    assert run("put", "at_models_example_com", b"made-up-key-2", store)[0] == 0
    assert revealed(store, "at_models_example_com") == "made-up-key-2"
    assert read_accounts(store)["at_models_example_com"] == OWN


def test_an_account_at_an_address_may_have_no_key() -> None:
    store = FakeSecrets({})
    assert run("put-at", OWN, b"\n", store)[0] == 0
    assert revealed(store, "at_models_example_com") == "lamplighter-no-api-key"
    # Any other account must have one.
    assert run("put", "deepseek", b"\n", store)[1]["reason"] == "bad_value"


@pytest.mark.parametrize("key", [b"none", b"ollama", b"not-needed", b"1234"])
@pytest.mark.parametrize(("action", "name"), [("put", "deepseek"), ("put-at", OWN)])
def test_a_key_that_is_a_word_is_refused_and_nothing_saved(
    action: str, name: str, key: bytes
) -> None:
    # A saved value is scrubbed from every text, and a chat holds such words.
    store = FakeSecrets({})
    code, line, _ = run(action, name, key, store)
    assert (code, line["reason"]) == (1, "bad_value")
    assert store.saved == {}


@pytest.mark.parametrize("key", ["sk-1234", "a-long-key-of-letters"])
def test_the_key_of_your_own_server_may_be_short(key: str) -> None:
    store = FakeSecrets({})
    assert run("put-at", OWN, key.encode(), store)[0] == 0
    assert revealed(store, "at_models_example_com") == key


def test_an_address_that_will_not_do_is_refused_and_nothing_saved() -> None:
    store = FakeSecrets({})
    code, line, words = run("put-at", "http://models.example.com", b"key", store)
    assert (code, line["reason"]) == (1, "bad_address")
    assert words == f"{line['message']}\n"
    assert run("put", "at_models_example_com", b"key", store)[1]["reason"] == "bad_name"
    assert store.saved == {}


def test_a_key_is_not_saved_where_its_address_cannot_be() -> None:
    store = MadeUpKeychain(refuse=frozenset({ACCOUNTS_NAME}))
    assert (
        run("put", "deepseek", KEY.encode(), store)[1]["reason"] == "keychain_refused"
    )
    assert "deepseek" not in store.items


def test_an_account_taken_out_leaves_no_address() -> None:
    store = FakeSecrets({})
    run("put", "deepseek", KEY.encode(), store)
    run("put-at", OWN, KEY.encode(), store)
    assert run("remove", "deepseek", b"", store)[0] == 0
    assert read_accounts(store) == {"at_models_example_com": OWN}
    assert "deepseek" not in store.saved


def test_the_command_reads_the_value_from_standard_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    piped = io.TextIOWrapper(io.BytesIO(f"{KEY}\n".encode()))
    monkeypatch.setattr("sys.stdin", piped)
    store = FakeSecrets({})
    argv = ["--config", str(settings), "secrets", "put", "anthropic"]
    assert main(argv, secrets=store) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "name": "anthropic"}
    assert revealed(store, "anthropic") == KEY
    assert main([*argv[:3], "remove", "anthropic"], secrets=store) == 0
    assert store.saved == {}
