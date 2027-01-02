"""The trial instance: its settings file, its launchd agent, and its secrets.

launchd is the fake of the `service` commands' tests, so no test touches
it. The home folder is a temporary one.
"""

import asyncio
import dataclasses
import io
import os
import plistlib
import stat
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.owner_socket_server import MAX_PATH_BYTES, SOCKET_FILE
from lamplighter.app import main as main_module
from lamplighter.app.code_place import Build, CodePlace
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Instance, load_config
from lamplighter.app.launchd import (
    Ran,
    agent_plist,
    agents_named,
    label,
    plist_path,
    service_program,
    trial_program,
)
from lamplighter.app.main import main, with_screen_jobs
from lamplighter.app.service_commands import (
    OUTSIDE,
    Mac,
    install,
    install_trial,
    installed_clone,
    main_store,
    not_loaded,
    restart,
    resume,
    start,
    status,
    stop,
    trial_refusal,
    uninstall,
)
from lamplighter.app.service_log import LOG_FOLDER, log_folder
from lamplighter.app.service_update import update
from lamplighter.app.single_instance import lock_store
from lamplighter.app.telegram_pair import (
    PairParts,
    pair,
    service_running,
    token_of,
)
from lamplighter.app.trial_secrets import TrialSecrets, keychain_service
from lamplighter.ports import Failure, Secret
from tests.fake_clock import FakeClock
from tests.service_kit import place_of, served
from tests.settings_text import GOOD
from tests.test_launchd import UID, Launchctl
from tests.update_clones import idle

TRIAL = "local.lamplighter.trial"
# What trial.toml changes of lamplighter.toml, and nothing else.
CHANGED = {
    ("store", "dir"): "~/.lamplighter-trial",
    ("tools", "work_dir"): "~/lamplighter-trial-work",
    ("tools", "scratch_dir"): "~/Library/Caches/Lamplighter-trial",
    ("checks", "scratch_dir"): "~/Library/Caches/Lamplighter-trial-checks",
    ("context", "own_dir"): "~/.config/lamplighter-trial",
    ("traces", "project"): "lamplighter-trial",
    ("code", "dir"): "~/lamplighter-trial-code",
    ("service", "instance"): "trial",
    ("service", "daily_dollars"): 1.0,
    ("service", "daily_runs"): 400,
    ("service", "run_dollars"): 1.0,
    ("service", "run_seconds"): 3_600,
    ("service", "run_steps"): 80,
    ("policy", "approval_minutes"): 1,
}


class Scene:
    """A made-up Mac: a home folder, the clone in it, and the fake launchd."""

    def __init__(self, home: Path) -> None:
        self.home = home
        self.clone = home / "lamplighter-service"
        self.clone.mkdir(parents=True)
        self.launchd = Launchctl()
        self.out, self.err = io.StringIO(), io.StringIO()
        self.settings = self.clone / "trial.toml"
        self.store = home / ".lamplighter-trial"

    def mac(self) -> Mac:
        return Mac(
            self.home,
            self.clone,
            UID,
            self.launchd.run,
            self.launchd.pause,
            self.out,
            self.err,
            "trial",
        )

    def yours(self) -> Mac:
        return Mac(
            self.home,
            self.clone,
            UID,
            self.launchd.run,
            self.launchd.pause,
            self.out,
            self.err,
        )

    def lines(self) -> list[str]:
        return [" ".join(line) for line in self.launchd.lines]

    def plist(self) -> Path:
        return plist_path(self.home, "trial")

    def your_settings(self, store: str) -> None:
        (self.clone / "lamplighter.toml").write_text(f'[store]\ndir = "{store}"\n')


@pytest.fixture
def scene(short_tmp: Path) -> Scene:
    # The trial's store holds a socket, whose path may be 103 bytes at most.
    return Scene(short_tmp / "you")


def _plain(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


# The settings file.


def test_trial_toml_is_lamplighter_toml_with_only_the_trial_s_settings_changed() -> (
    None
):
    yours = _plain(REPO_ROOT / "lamplighter.toml")
    trial = _plain(REPO_ROOT / "trial.toml")
    for (section, name), value in CHANGED.items():
        assert trial[section][name] == value
        if name in yours[section]:
            trial[section][name] = yours[section][name]
        else:
            # A limit or the instance's name, which your own settings leave out.
            del trial[section][name]
    assert trial == yours


def test_trial_toml_loads_as_the_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    config = load_config(REPO_ROOT / "trial.toml")
    assert config.service.instance == "trial"
    assert config.store.dir == str(tmp_path / ".lamplighter-trial")
    assert (config.service.daily_dollars, config.service.daily_runs) == (1.0, 400)


def test_trial_local_toml_is_trial_toml_with_only_the_local_model() -> None:
    trial = _plain(REPO_ROOT / "trial.toml")
    local = _plain(REPO_ROOT / "trial-local.toml")
    assert [model["name"] for model in local["models"]] == ["local"]
    assert all(route["models"] == ["local"] for route in local["routes"])
    trial["models"] = [m for m in trial["models"] if m["name"] == "local"]
    for route in trial["routes"]:
        route["models"] = ["local"]
    assert local == trial


def test_trial_local_toml_loads_as_the_trial_with_every_model_on_the_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    config = load_config(REPO_ROOT / "trial-local.toml")
    assert config.service.instance == "trial"
    assert config.store.dir == str(tmp_path / ".lamplighter-trial")
    assert all(entry.profile.stays_on_mac for entry in config.models)


# The agent.


def test_the_trial_s_plist_runs_the_service_on_its_settings_with_its_own_label_and_log(
    scene: Scene,
) -> None:
    clone, home = scene.clone, scene.home
    program = trial_program(clone, scene.settings)
    assert program == [
        f"{clone}/.venv/bin/lamplighter",
        "--config",
        str(scene.settings),
        "service",
        "run",
    ]
    yours = agent_plist("main", "service", service_program(clone), clone, home)
    out = f"{home}/Library/Logs/Lamplighter/trial/service.out.log"
    assert agent_plist("trial", "service", program, clone, home) == {
        **yours,
        "Label": TRIAL,
        "ProgramArguments": program,
        "StandardOutPath": out,
        "StandardErrorPath": out,
    }
    assert scene.plist() == home / "Library" / "LaunchAgents" / f"{TRIAL}.plist"


def test_the_trial_s_log_folder_is_inside_yours() -> None:
    assert log_folder("main") == LOG_FOLDER == Path("Library/Logs/Lamplighter")
    assert log_folder("trial") == LOG_FOLDER / "trial"


def test_install_writes_only_the_trial_s_plist_and_boots_it(scene: Scene) -> None:
    assert install_trial(scene.mac(), scene.settings, scene.store) == 0
    assert scene.lines() == [
        f"launchctl print gui/{UID}/{TRIAL}",
        f"launchctl bootstrap gui/{UID} {scene.plist()}",
    ]
    with scene.plist().open("rb") as file:
        written = plistlib.load(file)
    clone = scene.clone.resolve()
    program = trial_program(clone, scene.settings)
    assert written == agent_plist("trial", "service", program, clone, scene.home)
    agents = scene.home / "Library" / "LaunchAgents"
    assert [p.name for p in agents.iterdir()] == [f"{TRIAL}.plist"]
    logs = scene.home / log_folder("trial")
    assert stat.S_IMODE(logs.stat().st_mode) == 0o700
    assert [p.name for p in logs.iterdir()] == ["service.out.log"]
    assert stat.S_IMODE((logs / "service.out.log").stat().st_mode) == 0o600
    assert scene.launchd.loaded == {TRIAL}
    assert scene.out.getvalue().startswith("Installed and started: service.")


def test_install_refuses_with_the_reason_and_writes_nothing(scene: Scene) -> None:
    scene.your_settings(str(scene.store))
    assert install_trial(scene.mac(), scene.settings, scene.store) == 1
    assert scene.err.getvalue() == (
        f"The trial's store {scene.store} is your instance's store. Give it its own.\n"
    )
    assert scene.lines() == []
    assert not (scene.home / "Library").exists()


def test_install_refuses_a_clone_under_documents(scene: Scene) -> None:
    scene.clone = scene.home / "Documents" / "Lamplighter"
    scene.clone.mkdir(parents=True)
    assert install_trial(scene.mac(), scene.settings, scene.store) == 1
    assert scene.err.getvalue() == f"{OUTSIDE}\n"
    assert scene.lines() == []


def test_the_trial_and_yours_are_installed_side_by_side(scene: Scene) -> None:
    assert install(scene.yours(), None) == 0
    assert install_trial(scene.mac(), scene.settings, scene.store) == 0
    yours = {label(agent) for agent in ("service", "phoenix", *agents_named("screen"))}
    assert scene.launchd.loaded == {*yours, TRIAL}
    scene.launchd.lines.clear()
    assert uninstall(scene.mac()) == 0
    assert scene.launchd.loaded == yours
    assert not scene.plist().exists()
    assert plist_path(scene.home, "service").exists()
    assert all(TRIAL in line for line in scene.lines())


# The other commands act on the trial's agent only.


def test_stop_start_and_restart_act_on_the_trial_s_label(scene: Scene) -> None:
    assert install(scene.yours(), None) == 0
    assert install_trial(scene.mac(), scene.settings, scene.store) == 0
    scene.launchd.lines.clear()
    assert stop(scene.mac(), None) == 0
    assert TRIAL not in scene.launchd.loaded
    assert start(scene.mac(), "service") == 0
    assert TRIAL in scene.launchd.loaded
    assert restart(scene.mac()) == 0
    assert all(TRIAL in line for line in scene.lines())
    assert scene.lines()[-1] == f"launchctl kickstart -k gui/{UID}/{TRIAL}"
    assert {label("service"), label("phoenix")} <= scene.launchd.loaded


@pytest.mark.parametrize("agent", ["phoenix", "model", "screen"])
def test_the_trial_has_no_agent_but_its_service(scene: Scene, agent: str) -> None:
    assert install(scene.yours(), None) == 0
    scene.launchd.lines.clear()
    for command in (stop, start):
        assert command(scene.mac(), agent) == 1
    assert scene.err.getvalue() == (
        f"The trial has only its service. {agent} is your instance's.\n" * 2
    )
    assert scene.lines() == []


@pytest.mark.parametrize("instance", ["main", "trial"])
def test_only_your_instance_s_service_keeps_the_screen_s_jobs(
    short_tmp: Path, instance: Instance
) -> None:
    made = served(short_tmp)
    service = dataclasses.replace(made.config.service, instance=instance)
    place = dataclasses.replace(place_of(made.config), service=service)
    parts = with_screen_jobs(
        made.parts, place, short_tmp / "lamplighter.toml", FakeClock()
    )
    kept = (parts.screen_agents is not None, parts.screen_sweep is not None)
    assert kept == ((True, True) if instance == "main" else (False, False))


def test_an_installed_app_s_service_looks_for_no_screen(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = served(short_tmp)
    installed = CodePlace(short_tmp, short_tmp, Build("1.5", 14, "a" * 40))
    monkeypatch.setattr(main_module, "CODE", installed)
    parts = with_screen_jobs(
        made.parts, place_of(made.config), short_tmp / "lamplighter.toml", FakeClock()
    )
    assert (parts.screen_agents, parts.screen_sweep) == (None, None)


def test_status_shows_only_the_trial_s_service(scene: Scene) -> None:
    assert install(scene.yours(), None) == 0
    assert status(scene.mac(), scene.store, None) == 0
    assert scene.out.getvalue().endswith("never been alive.\nservice: not installed\n")
    assert install_trial(scene.mac(), scene.settings, scene.store) == 0
    scene.out.truncate(0)
    scene.out.seek(0)
    assert status(scene.mac(), scene.store, None) == 0
    assert scene.out.getvalue().endswith("never been alive.\nservice: running\n")


def test_resume_restarts_the_trial(scene: Scene) -> None:
    scene.store.mkdir()
    assert resume(scene.mac(), scene.store) == 0
    assert scene.lines() == [f"launchctl kickstart -k gui/{UID}/{TRIAL}"]


def test_update_is_refused_for_the_trial_which_shares_your_clone(
    scene: Scene,
) -> None:
    assert update(scene.mac(), idle) == 1
    assert scene.err.getvalue() == (
        "The trial shares your clone. Update it with your own settings,"
        " then restart the trial.\n"
    )
    assert scene.lines() == []


# What the trial's settings may be.


def test_good_settings_are_not_refused(scene: Scene) -> None:
    scene.your_settings("~/.lamplighter")
    refusal = trial_refusal(scene.home, scene.settings, scene.store, scene.clone)
    assert refusal is None


def test_settings_named_by_a_relative_path_are_refused(scene: Scene) -> None:
    refusal = trial_refusal(scene.home, Path("trial.toml"), scene.store, scene.clone)
    assert refusal == (
        "Name the trial's settings by an absolute path, such as"
        " --config ~/lamplighter-service/trial.toml."
    )


@pytest.mark.parametrize("folder", ["Documents", "Desktop", "Downloads"])
def test_settings_in_a_folder_macos_guards_are_refused(
    scene: Scene, folder: str
) -> None:
    settings = scene.home / folder / "trial.toml"
    refusal = trial_refusal(scene.home, settings, scene.store, scene.clone)
    assert refusal is not None and refusal.startswith(
        "The trial's settings must be outside Documents, Desktop and Downloads"
    )


def test_a_store_whose_socket_path_is_too_long_is_refused(scene: Scene) -> None:
    # The socket's path at exactly the most bytes is taken, one more is not.
    room = MAX_PATH_BYTES - len(os.fsencode(scene.home / "x" / SOCKET_FILE))
    fits = scene.home / ("x" * (room + 1))
    assert len(os.fsencode(fits / SOCKET_FILE)) == MAX_PATH_BYTES
    assert trial_refusal(scene.home, scene.settings, fits, scene.clone) is None
    long = scene.home / ("x" * (room + 2))
    refusal = trial_refusal(scene.home, scene.settings, long, scene.clone)
    assert refusal == (
        f"The trial's socket path {long / SOCKET_FILE} is longer than"
        f" {MAX_PATH_BYTES} bytes. Choose a store with a shorter path."
    )


@pytest.mark.parametrize("yours", ["~/.lamplighter-trial", "STORE"])
def test_your_instance_s_store_is_refused(scene: Scene, yours: str) -> None:
    scene.your_settings(str(scene.store) if yours == "STORE" else yours)
    refusal = trial_refusal(scene.home, scene.settings, scene.store, scene.clone)
    assert refusal == (
        f"The trial's store {scene.store} is your instance's store. Give it its own."
    )


@pytest.mark.parametrize(
    "text",
    [
        "[store\n",
        "[run]\n",
        "[store]\ndir = 3\n",
        'store = "x"\n',
        '[store]\ndir = "x"\n',
    ],
)
def test_your_settings_that_cannot_be_read_refuse_the_trial(
    scene: Scene, text: str
) -> None:
    yours = scene.clone / "lamplighter.toml"
    yours.write_text(text)
    assert main_store(scene.home, yours) == (
        f"The store of your instance could not be read from {yours}, so"
        " the trial's store could not be checked against it."
    )
    refusal = trial_refusal(scene.home, scene.settings, scene.store, scene.clone)
    assert refusal is not None and refusal.startswith("The store of your instance")


def test_no_settings_of_yours_leave_nothing_to_check_against(scene: Scene) -> None:
    assert main_store(scene.home, scene.clone / "lamplighter.toml") is None
    scene.your_settings("~/.lamplighter")
    assert main_store(scene.home, scene.clone / "lamplighter.toml") == (
        scene.home / ".lamplighter"
    )


# From the command line.


def test_the_commands_from_the_command_line_with_the_trial_s_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "settings").mkdir()
    settings = tmp_path / "settings" / "trial.toml"
    settings.write_text(GOOD.replace("[service]\n", '[service]\ninstance = "trial"\n'))
    given = ["--config", str(settings), "service"]
    assert main([*given, "status"]) == 0
    assert capsys.readouterr().out == (
        "The service is not running, and it has never been alive.\n"
        "service: not installed\n"
    )
    for model in (["--model", "local"], ["--weights", "w.gguf"]):
        assert main([*given, "install", *model]) == 2
        assert capsys.readouterr().err == (
            "The trial shares your instance's model: install it there.\n"
        )
    monkeypatch.chdir(tmp_path / "settings")
    assert main(["--config", "trial.toml", "service", "install"]) == 1
    assert capsys.readouterr().err.startswith(
        "Name the trial's settings by an absolute path"
    )
    assert main([*given, "stop", "phoenix"]) == 1
    assert capsys.readouterr().err == (
        "The trial has only its service. phoenix is your instance's.\n"
    )
    assert not (tmp_path / "Library").exists()


# The secrets.


class _Store:
    def __init__(self, held: dict[str, Secret]) -> None:
        self.held = held
        self.asked: list[str] = []

    def get(self, name: str) -> Secret | Failure:
        self.asked.append(name)
        if name not in self.held:
            return Failure("needs_user", "none", f"No made-up item {name}.", "t")
        return self.held[name]

    def put(self, name: str, value: Secret) -> None | Failure:
        self.held[name] = value
        return None

    def remove(self, name: str) -> None | Failure:
        self.held.pop(name, None)
        return None


def test_the_trial_reads_your_key_and_its_own_bot_and_ping() -> None:
    key, your_bot = Secret("anthropic", "made-up"), Secret("telegram", "made-up")
    bot, ping = Secret("telegram", "made-up"), Secret("heartbeat", "made-up")
    yours = _Store({"anthropic": key, "telegram": your_bot})
    own = _Store({"telegram": bot, "heartbeat": ping})
    secrets = TrialSecrets(yours, own)
    assert secrets.get("anthropic") is key
    assert secrets.get("telegram") is bot
    assert secrets.get("heartbeat") is ping
    assert yours.asked == ["anthropic"]
    assert own.asked == ["telegram", "heartbeat"]
    missing = secrets.get("other")
    assert isinstance(missing, Failure) and missing.kind == "needs_user"


def test_the_trial_reads_every_model_key_from_yours() -> None:
    # The last is where the accounts you added are.
    names = (
        "openai",
        "deepseek",
        "at_models_example_com",
        "chatgpt",
        "chatgpt_app",
        "model_accounts",
    )
    yours = _Store({name: Secret(name, "made-up") for name in names})
    secrets = TrialSecrets(yours, _Store({}))
    for name in names:
        assert secrets.get(name) is yours.held[name]


def test_the_trial_saves_and_removes_a_secret_where_it_reads_it() -> None:
    key, token = Secret("anthropic", "made-up"), Secret("github", "made-up")
    yours, own = _Store({}), _Store({})
    secrets = TrialSecrets(yours, own)
    assert secrets.put("anthropic", key) is None
    assert secrets.put("github", token) is None
    assert yours.held == {"anthropic": key}
    assert own.held == {"github": token}
    assert secrets.remove("github") is None
    assert secrets.remove("anthropic") is None
    assert yours.held == {} and own.held == {}


def test_the_trial_s_bot_and_ping_are_under_a_keychain_service_of_its_own() -> None:
    assert keychain_service("main") == "lamplighter"
    assert keychain_service("trial") == "lamplighter-trial"


def test_a_missing_trial_token_names_the_line_that_adds_it_under_the_trial() -> None:
    errors = io.StringIO()
    parts = PairParts(
        secrets=_Store({}),
        bot=lambda token: pytest.fail("no bot without a token"),
        new_code=lambda: "000000",
        ask=lambda question: "n",
        out=io.StringIO(),
        errors=errors,
        instance="trial",
    )
    assert token_of(parts) is None
    assert errors.getvalue() == (
        "No made-up item telegram.\n"
        "security add-generic-password -U -s lamplighter-trial -a telegram -w\n"
    )


def test_pairing_the_trial_names_the_trial_s_keychain_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "settings").mkdir()
    settings = tmp_path / "settings" / "trial.toml"
    settings.write_text(GOOD.replace("[service]\n", '[service]\ninstance = "trial"\n'))
    given = ["--config", str(settings), "telegram", "pair", "--zone", "Europe/Lisbon"]
    assert main(given, secrets=_Store({})) == 1
    assert capsys.readouterr().err.endswith(
        "security add-generic-password -U -s lamplighter-trial -a telegram -w\n"
    )


def test_pairing_while_the_trial_runs_says_how_to_stop_the_trial() -> None:
    assert service_running("main") == (
        "Stop the service first: lamplighter service stop service."
    )
    assert service_running("trial") == (
        "Stop the service first: lamplighter --config"
        " ~/lamplighter-service/trial.toml service stop service."
    )


def test_an_agent_of_the_trial_not_installed_says_how_to_install_the_trial(
    scene: Scene,
) -> None:
    assert start(scene.mac(), "service") == 1
    assert scene.err.getvalue() == (
        "service is not installed: lamplighter --config"
        " ~/lamplighter-service/trial.toml service install.\n"
    )


class _Keychain:
    """The Keychain, faked: each made-up item is under the service it names."""

    items: dict[tuple[str, str], Secret] = {}

    def __init__(self, service: str = "lamplighter") -> None:
        self.service = service

    def get(self, name: str) -> Secret | Failure:
        found = self.items.get((self.service, name))
        if found is None:
            return Failure("needs_user", "none", f"No {self.service}/{name}.", "t")
        return found


@pytest.mark.parametrize("instance", ["main", "trial"])
def test_each_instance_reads_its_own_keychain_items(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, instance: str
) -> None:
    held = {
        (service, name): Secret(name, "made-up")
        for service in ("lamplighter", "lamplighter-trial")
        for name in ("anthropic", "telegram", "heartbeat")
    }
    monkeypatch.setattr(_Keychain, "items", held)
    monkeypatch.setattr(main_module, "KeychainSecrets", _Keychain)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "settings").mkdir()
    settings = tmp_path / "settings" / "settings.toml"
    text = GOOD.replace("[service]\n", f'[service]\ninstance = "{instance}"\n')
    settings.write_text(text)
    secrets = main_module.keychain_of(load_config(settings))
    own = "lamplighter" if instance == "main" else "lamplighter-trial"
    assert secrets.get("anthropic") is held[("lamplighter", "anthropic")]
    assert secrets.get("telegram") is held[(own, "telegram")]
    assert secrets.get("heartbeat") is held[(own, "heartbeat")]


# Which store is yours.


def _your_plist(scene: Scene, values: object) -> Path:
    plist = plist_path(scene.home, "service")
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(values))  # pyright: ignore[reportArgumentType]
    return plist


def test_your_store_is_read_in_the_clone_your_installed_service_runs(
    scene: Scene,
) -> None:
    # The trial is installed from another clone, whose settings name
    # another store. Your installed service runs the service clone.
    other = scene.home / "other-clone"
    other.mkdir()
    (other / "lamplighter.toml").write_text('[store]\ndir = "~/.elsewhere"\n')
    scene.your_settings(str(scene.store))
    _your_plist(scene, {"WorkingDirectory": str(scene.clone)})
    assert installed_clone(scene.home, other) == scene.clone
    refusal = trial_refusal(scene.home, scene.settings, scene.store, other)
    assert refusal is not None and refusal.endswith(
        "is your instance's store. Give it its own."
    )


def test_with_no_service_of_yours_installed_the_clone_s_settings_are_yours(
    scene: Scene,
) -> None:
    assert installed_clone(scene.home, scene.clone) == scene.clone


@pytest.mark.parametrize("values", [{"Label": "x"}, {"WorkingDirectory": 3}, [1]])
def test_your_plist_that_names_no_folder_refuses_the_trial(
    scene: Scene, values: object
) -> None:
    plist = _your_plist(scene, values)
    said = f"Your service's plist {plist} names no folder it starts in."
    assert installed_clone(scene.home, scene.clone) == said
    assert trial_refusal(scene.home, scene.settings, scene.store, scene.clone) == said


def test_your_plist_that_does_not_read_refuses_the_trial(scene: Scene) -> None:
    plist = plist_path(scene.home, "service")
    plist.parent.mkdir(parents=True)
    plist.write_bytes(b"made up, not a plist")
    said = f"Your service's plist {plist} could not be read."
    assert trial_refusal(scene.home, scene.settings, scene.store, scene.clone) == said


# Links.


def test_settings_reached_through_a_link_into_documents_are_refused(
    scene: Scene,
) -> None:
    (scene.home / "Documents").mkdir()
    real = scene.home / "Documents" / "trial.toml"
    real.write_text("")
    scene.settings.symlink_to(real)
    refusal = trial_refusal(scene.home, scene.settings, scene.store, scene.clone)
    assert refusal is not None and refusal.startswith(
        "The trial's settings must be outside Documents"
    )


def test_a_store_reached_through_a_link_to_yours_is_refused(scene: Scene) -> None:
    yours = scene.home / ".lamplighter"
    yours.mkdir()
    scene.your_settings("~/.lamplighter")
    scene.store.symlink_to(yours)
    refusal = trial_refusal(scene.home, scene.settings, scene.store, scene.clone)
    assert refusal == (
        f"The trial's store {scene.store} is your instance's store. Give it its own."
    )


def test_pairing_the_trial_while_it_runs_says_how_to_stop_the_trial(
    tmp_path: Path,
) -> None:
    held = lock_store(tmp_path)
    assert held is not None
    errors = io.StringIO()
    parts = PairParts(
        secrets=_Store({}),
        bot=lambda token: pytest.fail("no bot while the trial runs"),
        new_code=lambda: "000000",
        ask=lambda question: "n",
        out=io.StringIO(),
        errors=errors,
        instance="trial",
    )
    try:
        assert asyncio.run(pair(tmp_path, "Europe/Lisbon", parts)) == 1
    finally:
        os.close(held)
    assert errors.getvalue() == f"{service_running('trial')}\n"


def test_a_restart_of_the_trial_not_loaded_says_how_to_start_the_trial(
    scene: Scene,
) -> None:
    scene.launchd.refused["launchctl kickstart"] = Ran(113, "Made-up: no such.")
    assert restart(scene.mac()) == 1
    assert scene.err.getvalue() == f"{not_loaded('trial')}\n"
    assert not_loaded("trial") == (
        "The service is not loaded, so there was nothing to restart."
        " lamplighter --config ~/lamplighter-service/trial.toml service start"
        " starts it."
    )
