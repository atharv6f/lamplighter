"""The browser commands: pull, sites, sign-in through a pipe, sign-out and sweep."""

import dataclasses
import io
import json
import signal
import threading
import time
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.browser import BrowserSettings, Site
from lamplighter.adapters.browser.sign_ins import head_name, piece_name, read_sign_in
from lamplighter.app import main as main_module
from lamplighter.app.browser_cmd import (
    BrowserParts,
    browser_pull,
    browser_sign_in,
    browser_sign_out,
    browser_sites,
    browser_sweep,
)
from lamplighter.app.config import load_config
from lamplighter.app.main import main
from lamplighter.app.sign_in_window import Window, saved_state
from lamplighter.ports import Failure, JsonObject
from tests.child_env import given_env
from tests.config_kit import put_in_use
from tests.fake_docker import calls, fake_docker
from tests.fake_node import fake_node, pipe_folder, seen, signals
from tests.made_up_keychain import MadeUpKeychain
from tests.settings_text import BROWSER, with_browser, without_browser

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
MAIL_STATE: JsonObject = {
    "cookies": [
        {
            "name": "session",
            "value": "made-up-session-0123456789",
            "domain": "mail.example.com",
            "path": "/",
            "expires": -1,
            "httpOnly": True,
            "secure": True,
            "sameSite": "Lax",
        },
        {
            "name": "elsewhere",
            "value": "made-up-other-0123456789",
            "domain": "other.example",
            "path": "/",
            "expires": -1,
            "httpOnly": False,
            "secure": True,
            "sameSite": "Lax",
        },
    ],
    "origins": [
        {
            "origin": "https://mail.example.com",
            "localStorage": [{"name": "theme", "value": "made-up-dark-theme"}],
        }
    ],
}


def browser_of(folder: Path) -> BrowserSettings:
    path = folder / "settings" / "settings.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(with_browser())
    browser = load_config(path).browser
    assert browser is not None
    return browser


def site_named(browser: BrowserSettings, name: str) -> Site:
    return next(site for site in browser.sites if site.name == name)


def parts_for(
    folder: Path,
    keychain: MadeUpKeychain,
    write: str | None = None,
    docker_rules: list[tuple[list[str], int, str]] | None = None,
) -> BrowserParts:
    docker_home = folder / "docker"
    docker_home.mkdir(parents=True, exist_ok=True)
    docker = fake_docker(docker_home, docker_rules or [])
    cli = folder / "cli" / "cli.js"
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text("// made-up Playwright\n")
    node = fake_node(folder / "node", write)
    return BrowserParts(
        settings=browser_of(folder),
        secrets=keychain,
        pulling=docker,
        docker=docker,
        window=Window(str(node), cli, str(folder / "home"), 30.0),
        owner=1,
        token="made-up-token",
        out=io.StringIO(),
        errors=io.StringIO(),
    )


def out(parts: BrowserParts) -> str:
    assert isinstance(parts.out, io.StringIO)
    return parts.out.getvalue()


def errors(parts: BrowserParts) -> str:
    assert isinstance(parts.errors, io.StringIO)
    return parts.errors.getvalue()


def test_a_sign_in_reads_the_window_through_a_pipe_and_keeps_only_the_site(
    tmp_path: Path,
) -> None:
    keychain = MadeUpKeychain()
    parts = parts_for(tmp_path, keychain, write=json.dumps(MAIL_STATE))
    assert browser_sign_in("mail", parts) == 0
    assert out(parts) == (
        "A window opens on https://mail.example.com. Sign in there, then close"
        " the window.\n"
        "Saved your sign-in to mail: 1 cookies and 1 stored origins. A reader"
        " that names this site loads it.\n"
    )
    noted = seen(tmp_path / "node")
    words = cast(list[str], noted["words"])
    pipe = Path(words[5])
    assert words == [
        str(tmp_path / "cli" / "cli.js"),
        "open",
        "--browser",
        "chromium",
        "--save-storage",
        str(pipe),
        "https://mail.example.com",
    ]
    # Only the fixed environment, a pipe of your own in a folder of your
    # own with nothing beside it, and the folder is gone after.
    assert given_env(cast(dict[str, str], noted["env"])) == {
        "HOME": str(tmp_path / "home"),
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
    }
    assert noted["fifo"] is True
    assert (noted["folder_mode"], noted["pipe_mode"]) == (0o700, 0o600)
    assert noted["beside"] == ["state"]
    assert not pipe.parent.exists()
    kept = read_sign_in(keychain, site_named(parts.settings, "mail"))
    assert not isinstance(kept, Failure)
    assert "made-up-session-0123456789" in kept.state
    assert "made-up-other-0123456789" not in kept.state
    # No value reaches what the command prints.
    assert "made-up" not in out(parts) + errors(parts)


def test_a_window_closed_with_no_sign_in_saves_nothing(tmp_path: Path) -> None:
    keychain = MadeUpKeychain()
    empty = json.dumps({"cookies": [], "origins": []})
    parts = parts_for(tmp_path, keychain, write=empty)
    assert browser_sign_in("mail", parts) == 1
    assert errors(parts) == (
        "Nothing was saved: no cookie or storage of mail was found. Sign in again.\n"
    )
    assert keychain.changed == []


def test_a_window_that_never_wrote_ends_the_read_at_once(tmp_path: Path) -> None:
    keychain = MadeUpKeychain()
    parts = parts_for(tmp_path, keychain, write=None)
    began = time.monotonic()
    assert browser_sign_in("mail", parts) == 1
    # The read ends when the window does, and is not waited out.
    assert time.monotonic() - began < 5
    assert errors(parts) == (
        "Nothing was saved: Playwright did not write a sign-in this harness can"
        " read. Sign in again.\n"
    )
    assert keychain.changed == []
    assert not pipe_folder(tmp_path / "node").exists()


def window_of(
    folder: Path, write: str | None, sleep: float = 0.0, code: int = 0
) -> Window:
    node = fake_node(folder / "node", write, sleep, code)
    cli = folder / "cli.js"
    cli.write_text("")
    return Window(str(node), cli, str(folder), 30.0)


def test_more_than_the_limit_is_refused(tmp_path: Path) -> None:
    window = window_of(tmp_path, "x" * 200_000)
    said = saved_state(window, "https://mail.example.com", 100)
    assert isinstance(said, Failure)
    assert said.message == "Nothing was saved: Playwright wrote more than 100 bytes."
    assert not pipe_folder(tmp_path / "node").exists()


def test_a_playwright_that_failed_is_said_with_its_exit(tmp_path: Path) -> None:
    said = saved_state(window_of(tmp_path, None, code=1), "https://a.example", 100)
    assert isinstance(said, Failure)
    assert said.message == (
        "Nothing was saved: Playwright ended with exit 1. Its message, if it gave"
        " one, is above."
    )
    assert not pipe_folder(tmp_path / "node").exists()


def test_a_window_left_open_past_its_time_is_asked_to_close(tmp_path: Path) -> None:
    window = dataclasses.replace(
        window_of(tmp_path, "{}", sleep=30.0), limit_seconds=1.0
    )
    began = time.monotonic()
    said = saved_state(window, "https://a.example", 100)
    assert time.monotonic() - began < 10
    assert isinstance(said, Failure)
    assert said.message == (
        "Nothing was saved: the window was open longer than a sign-in may take,"
        " so it was closed. Sign in again."
    )
    # Asked with SIGINT, on which Playwright closes its browser, not killed.
    assert signals(tmp_path / "node") == ["SIGINT"]
    assert not pipe_folder(tmp_path / "node").exists()


def test_a_ctrl_c_asks_the_window_to_close_and_keeps_nothing(tmp_path: Path) -> None:
    window = window_of(tmp_path, "{}", sleep=30.0)
    # A Ctrl-C at the terminal reaches this process as a SIGINT.
    pressed = threading.Timer(1.0, signal.raise_signal, (signal.SIGINT,))
    pressed.start()
    try:
        said = saved_state(window, "https://a.example", 100)
    finally:
        pressed.cancel()
    assert isinstance(said, Failure)
    assert said.message == "Nothing was saved: the sign-in was cancelled."
    assert signals(tmp_path / "node") == ["SIGINT"]
    assert not pipe_folder(tmp_path / "node").exists()


@pytest.mark.parametrize("missing", ["node", "cli"])
def test_a_missing_program_is_said_before_any_window(
    tmp_path: Path, missing: str
) -> None:
    parts = parts_for(tmp_path, MadeUpKeychain(), write="{}")
    window = parts.window
    if missing == "node":
        window = dataclasses.replace(window, node=str(tmp_path / "no-node"))
        said = f"Node is not at {tmp_path / 'no-node'}. Install it, for example"
    else:
        window = dataclasses.replace(window, cli=tmp_path / "a" / "b" / "c" / "cli.js")
        folder = tmp_path / "a"
        said = (
            f"The Playwright for signing in is not installed. Run npm ci in {folder},"
        )
    parts = dataclasses.replace(parts, window=window)
    assert browser_sign_in("mail", parts) == 1
    assert errors(parts).startswith(said)
    # Said before the line that a window opens, and no window is started.
    assert out(parts) == ""
    assert not (tmp_path / "node" / "seen.json").exists()


def test_only_a_signed_in_site_of_the_settings_is_signed_in_to(tmp_path: Path) -> None:
    parts = parts_for(tmp_path, MadeUpKeychain(), write="{}")
    assert browser_sign_in("bank", parts) == 1
    assert browser_sign_in("docs", parts) == 1
    assert errors(parts) == (
        "The settings have no site named bank.\n"
        "The site docs is not one a reader signs in to. Set signed_in = true for"
        " it in the settings first.\n"
    )
    assert not (tmp_path / "node" / "seen.json").exists()


def test_the_sites_say_which_has_a_sign_in(tmp_path: Path) -> None:
    keychain = MadeUpKeychain()
    parts = parts_for(tmp_path, keychain, write=json.dumps(MAIL_STATE))
    assert browser_sites(parts) == 0
    assert browser_sign_in("mail", dataclasses.replace(parts, out=io.StringIO())) == 0
    assert browser_sites(parts) == 0
    assert out(parts) == (
        "docs: https://docs.example.com. A reader of it signs in to nothing.\n"
        "mail: https://mail.example.com, https://login.example.com. No sign-in"
        " to it can be read: none is kept, or the Keychain is locked. Run"
        " lamplighter browser sign-in mail to keep one.\n"
        "docs: https://docs.example.com. A reader of it signs in to nothing.\n"
        "mail: https://mail.example.com, https://login.example.com. A sign-in is"
        " kept for it.\n"
    )


def test_a_sign_out_removes_every_item_and_says_what_it_could_not(
    tmp_path: Path,
) -> None:
    keychain = MadeUpKeychain()
    parts = parts_for(tmp_path, keychain, write=json.dumps(MAIL_STATE))
    browser_sign_in("mail", parts)
    mail = site_named(parts.settings, "mail")
    keychain.refuse = frozenset({head_name(mail)})
    assert browser_sign_out("mail", parts) == 1
    assert errors(parts).startswith(
        "The Keychain may still hold part of the sign-in to mail. Not deleted."
    )
    keychain.refuse = frozenset()
    assert browser_sign_out("mail", parts) == 0
    assert out(parts).endswith("Removed your sign-in to mail.\n")
    assert keychain.items == {}
    assert piece_name(mail, 63) in keychain.changed


def test_a_pull_fetches_both_images_by_digest_and_stops_at_a_failure(
    tmp_path: Path,
) -> None:
    parts = parts_for(tmp_path / "good", MadeUpKeychain())
    assert browser_pull(parts) == 0
    assert out(parts) == "Pulled the browser's image and the guard's.\n"
    assert calls(tmp_path / "good" / "docker") == [
        ["pull", "--quiet", parts.settings.image],
        ["pull", "--quiet", parts.settings.guard_image],
    ]
    failing = parts_for(
        tmp_path / "bad", MadeUpKeychain(), docker_rules=[(["pull"], 1, "")]
    )
    assert browser_pull(failing) == 1
    assert errors(failing) == (
        f"Docker could not pull {failing.settings.image}: made-up error\n"
    )
    assert calls(tmp_path / "bad" / "docker") == [
        ["pull", "--quiet", failing.settings.image]
    ]


def test_a_sweep_says_what_it_removed_and_what_stays(tmp_path: Path) -> None:
    # The row names this process's id with another token: a process of the
    # same id that has ended.
    rows = "lamp-b-0123456789ab\t1\tother-token\n"
    removed = parts_for(
        tmp_path / "removed", MadeUpKeychain(), docker_rules=[(["ps"], 0, rows)]
    )
    assert browser_sweep(removed) == 0
    assert out(removed) == "Removed what earlier browsers left: lamp-b-0123456789ab.\n"
    stays = parts_for(
        tmp_path / "stays",
        MadeUpKeychain(),
        docker_rules=[(["ps"], 0, rows), (["network", "ls"], 0, ""), (["rm"], 1, "")],
    )
    assert browser_sweep(stays) == 1
    assert errors(stays) == (
        "These could not be removed: lamp-b-0123456789ab. Run lamplighter browser"
        " sweep again.\n"
    )
    empty = parts_for(tmp_path / "empty", MadeUpKeychain())
    assert browser_sweep(empty) == 0
    assert out(empty) == "Earlier browsers left nothing.\n"


def settings_in(folder: Path, browser: str) -> Path:
    path = folder / "lamplighter.toml"
    store = f'dir = "{folder / "store"}"'
    path.write_text(
        without_browser(SETTINGS.read_text()).replace('dir = "~/.lamplighter"', store)
        + browser
    )
    put_in_use(path)
    return path


def test_the_commands_need_a_browser_section(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_in(tmp_path, "")
    assert main(["--config", str(settings), "browser", "sites"], MadeUpKeychain()) == 1
    assert capsys.readouterr().err == "The settings have no [browser] section.\n"


def test_main_signs_in_with_the_checkouts_playwright_and_the_settings_node(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    node = fake_node(tmp_path / "node", json.dumps(MAIL_STATE))
    browser = BROWSER.replace('node = "/opt/made-up/bin/node"', f'node = "{node}"')
    settings = settings_in(tmp_path, browser)
    checkout = tmp_path / "checkout"
    cli = checkout / "browser" / "sign_in" / "node_modules" / "playwright" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("")
    code = dataclasses.replace(main_module.CODE, files=checkout)
    monkeypatch.setattr(main_module, "CODE", code)
    keychain = MadeUpKeychain()
    command = ["--config", str(settings), "browser", "sign-in", "mail"]
    assert main(command, keychain) == 0
    assert "Saved your sign-in to mail" in capsys.readouterr().out
    words = seen(tmp_path / "node")["words"]
    assert isinstance(words, list) and words[0] == str(cli)
    assert main(["--config", str(settings), "browser", "sites"], keychain) == 0
    assert "A sign-in is kept for it." in capsys.readouterr().out
    assert (
        main(["--config", str(settings), "browser", "sign-out", "mail"], keychain) == 0
    )
    assert keychain.items == {}


def test_a_site_is_named_by_its_first_origin_s_host_too(tmp_path: Path) -> None:
    keychain = MadeUpKeychain()
    parts = parts_for(tmp_path, keychain, write=json.dumps(MAIL_STATE))
    assert browser_sign_in("mail.example.com", parts) == 0
    assert "Saved your sign-in to mail:" in out(parts)
    assert parts.refusals == []


def test_each_failed_sign_in_says_its_reason_for_the_app(tmp_path: Path) -> None:
    empty = json.dumps({"cookies": [], "origins": []})
    parts = parts_for(tmp_path, MadeUpKeychain(), write=empty)
    assert browser_sign_in("bank", parts) == 1
    assert browser_sign_in("docs", parts) == 1
    assert browser_sign_in("mail", parts) == 1
    missing = dataclasses.replace(parts.window, node=str(tmp_path / "no-node"))
    assert browser_sign_in("mail", dataclasses.replace(parts, window=missing)) == 1
    assert [reason for reason, _ in parts.refusals] == [
        "no_such",
        "bad_request",
        "not_signed_in",
        "program_missing",
    ]
    assert [line + "\n" for _, line in parts.refusals[:3]] == errors(parts).splitlines(
        keepends=True
    )[:3]


def test_the_app_s_sign_in_prints_one_json_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    node = fake_node(tmp_path / "node", json.dumps(MAIL_STATE))
    browser = BROWSER.replace('node = "/opt/made-up/bin/node"', f'node = "{node}"')
    settings = settings_in(tmp_path, browser)
    checkout = tmp_path / "checkout"
    cli = checkout / "browser" / "sign_in" / "node_modules" / "playwright" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("")
    code = dataclasses.replace(main_module.CODE, files=checkout)
    monkeypatch.setattr(main_module, "CODE", code)
    command = ["--config", str(settings), "browser", "sign-in"]
    assert main([*command, "mail.example.com", "--json"], MadeUpKeychain()) == 0
    said = capsys.readouterr()
    assert said.out == '{"ok":true}\n'
    assert "Saved your sign-in to mail" in said.err
    assert main([*command, "bank", "--json"], MadeUpKeychain()) == 1
    said = capsys.readouterr()
    assert json.loads(said.out) == {
        "ok": False,
        "reason": "no_such",
        "message": "The settings have no site named bank.",
    }
    assert said.out.count("\n") == 1


def test_the_app_s_sign_in_with_no_browser_section_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_in(tmp_path, "")
    command = ["--config", str(settings), "browser", "sign-in", "mail", "--json"]
    assert main(command, MadeUpKeychain()) == 1
    assert json.loads(capsys.readouterr().out) == {
        "ok": False,
        "reason": "bad_request",
        "message": "The settings have no [browser] section.",
    }


def test_a_sign_in_the_keychain_did_not_keep_is_not_saved(tmp_path: Path) -> None:
    site = site_named(browser_of(tmp_path), "mail")
    keychain = MadeUpKeychain(refuse=frozenset({head_name(site)}))
    parts = parts_for(tmp_path, keychain, write=json.dumps(MAIL_STATE))
    assert browser_sign_in("mail", parts) == 1
    assert [reason for reason, _ in parts.refusals] == ["not_saved"]


def test_a_window_that_failed_is_not_signed_in(tmp_path: Path) -> None:
    parts = parts_for(tmp_path, MadeUpKeychain(), write="{}")
    failed = dataclasses.replace(parts, window=window_of(tmp_path, None, code=1))
    assert browser_sign_in("mail", failed) == 1
    assert [reason for reason, _ in failed.refusals] == ["not_signed_in"]
