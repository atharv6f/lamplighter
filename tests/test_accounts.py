"""The accounts you add at other providers: their names, and where each one is."""

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.app.accounts import (
    ACCOUNTS_NAME,
    Account,
    account_at,
    account_of,
    forget_account,
    is_account_name,
    read_accounts,
    save_account,
)
from lamplighter.app.other_providers import other_providers
from lamplighter.app.secret_change import SECRET_NAMES
from lamplighter.ports import Failure, Secret
from tests.made_up_keychain import MadeUpKeychain

OWN = Account(
    "at_models_example_com", "models.example.com", "https://models.example.com/v1"
)
PORT = Account("at_10_0_0_5_8000", "10.0.0.5:8000", "http://10.0.0.5:8000/v1")


@pytest.mark.parametrize(
    ("typed", "account"),
    [
        ("https://models.example.com", OWN),
        (" https://models.example.com/ ", OWN),
        ("https://models.example.com/v1/chat/completions", OWN),
        ("https://models.example.com/v1/models/", OWN),
        ("https://Models.Example.com/v1", OWN),
        (
            "https://models.example.com/api/v3",
            Account(OWN.name, OWN.label, "https://models.example.com/api/v3"),
        ),
        ("http://10.0.0.5:8000", PORT),
        (
            "http://localhost:4000",
            Account("at_localhost_4000", "localhost:4000", "http://localhost:4000/v1"),
        ),
        (
            "http://studio.local:1234/v1",
            Account(
                "at_studio_local_1234",
                "studio.local:1234",
                "http://studio.local:1234/v1",
            ),
        ),
        (
            "http://[fd00::1]:8000",
            Account("at__fd00__1__8000", "[fd00::1]:8000", "http://[fd00::1]:8000/v1"),
        ),
        # A provider on the list, by its address.
        (
            "https://api.deepseek.com",
            Account("deepseek", "DeepSeek", "https://api.deepseek.com"),
        ),
        (
            "https://api.groq.com/openai/v1",
            Account("groq", "Groq", "https://api.groq.com/openai/v1"),
        ),
    ],
)
def test_an_address_gives_an_account(typed: str, account: Account) -> None:
    assert account_at(typed) == account
    assert is_account_name(account.name)
    assert account_of(account.name, account.address) == account


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "models.example.com",
        "ftp://models.example.com",
        "http://models.example.com",
        "http://8.8.8.8/v1",
        "https://",
        "https://someone:word@models.example.com",
        "https://models.example.com/v1?key=1",
        "https://models.example.com/v1#here",
        "https://models.example.com:port",
        "https://models.example.com/a b",
        "https://models.example.com/" + "a" * 300,
        "https://[models",
        # What the Keychain's program, or the item's own form, would read wrongly.
        'https://models.example.com/"a',
        "https://models.example.com/'a",
        "https://models.example.com/a|b=https://b",
        "https://models.example.com/a\\b",
    ],
)
def test_what_is_no_address_for_a_key_is_refused(typed: str) -> None:
    assert isinstance(account_at(typed), str)


def test_a_long_host_still_gets_a_name_the_keychain_takes() -> None:
    hosts = [f"{'a' * 60}.{end}.example.com" for end in ("one", "two")]
    names = [name_at(f"https://{host}") for host in hosts]
    assert len(set(names)) == 2
    assert all(len(name) <= 64 and is_account_name(name) for name in names)


def test_no_two_hosts_share_a_name_and_so_a_key() -> None:
    hosts = ["a.b.example.com", "a-b.example.com", "a.b.example.com:8443"]
    assert len({name_at(f"https://{host}") for host in hosts}) == 3


def name_at(address: str) -> str:
    account = account_at(address)
    assert isinstance(account, Account)
    return account.name


def test_a_name_the_product_uses_is_never_an_accounts() -> None:
    assert not any(is_account_name(name) for name in (*SECRET_NAMES, ACCOUNTS_NAME))


def test_accounts_are_kept_by_name_beside_each_other() -> None:
    secrets = MadeUpKeychain()
    assert read_accounts(secrets) == {}
    assert save_account(OWN, secrets) is None
    assert save_account(PORT, secrets) is None
    assert read_accounts(secrets) == {OWN.name: OWN.address, PORT.name: PORT.address}
    assert forget_account(OWN.name, secrets) is None
    assert read_accounts(secrets) == {PORT.name: PORT.address}
    assert forget_account(PORT.name, secrets) is None
    assert secrets.items == {}


def test_every_provider_on_the_list_has_an_address_the_item_can_hold() -> None:
    providers = other_providers().values()
    typed = [account_at(provider.address) for provider in providers]
    assert all(isinstance(account, Account) for account in typed)


def test_taking_out_what_is_not_there_writes_nothing() -> None:
    secrets = MadeUpKeychain()
    assert forget_account(OWN.name, secrets) is None
    assert secrets.changed == []


def test_a_locked_keychain_never_costs_you_the_accounts_in_it() -> None:
    secrets = Unlocking()
    secrets.items[ACCOUNTS_NAME] = f"{OWN.name}={OWN.address}"
    # You unlock it while the first read waits, so a write after it would work.
    assert isinstance(save_account(PORT, secrets), Failure)
    secrets.locked = True
    assert isinstance(forget_account(OWN.name, secrets), Failure)
    assert read_accounts(secrets) == {OWN.name: OWN.address}


class Unlocking(MadeUpKeychain):
    """A locked Keychain that you unlock as soon as one read has failed."""

    def __init__(self) -> None:
        super().__init__()
        self.locked = True

    def get(self, name: str) -> Secret | Failure:
        found = super().get(name)
        self.locked = False
        return found


def test_only_what_names_an_account_is_read() -> None:
    kept = f"anthropic=https://x|nothing|{OWN.name}={OWN.address}"
    assert read_accounts(FakeSecrets({ACCOUNTS_NAME: kept})) == {OWN.name: OWN.address}
