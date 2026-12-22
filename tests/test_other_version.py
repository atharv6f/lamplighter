"""The refusal a client of another version gets: what it says to type."""

from lamplighter.app.other_version import other_version


def test_the_service_s_refusal_says_to_update_or_stop() -> None:
    assert other_version("main") == (
        "The service runs a different version of this program."
        " Run lamplighter service update, or stop the service."
    )


def test_the_trial_s_refusal_says_to_restart_the_trial_after_the_update() -> None:
    # The trial shares your clone, so the update is yours and the restart
    # is the trial's own.
    assert other_version("trial") == (
        "The service runs a different version of this program."
        " Run lamplighter service update, then lamplighter --config"
        " ~/lamplighter-service/trial.toml service restart."
    )
